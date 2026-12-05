#!/usr/bin/env python3
"""Run a fixed AI-shopping query set through the Perplexity API and save the answers.

Optional helper for /ai-shopping-visibility. The free path (asking assistants by hand)
needs no script. This one costs money per call: check the price on Perplexity's site.

Reads PERPLEXITY_API_KEY from the environment (or from a .env file in the current
folder). The key is never printed.

Input: the query set CSV with at least the columns `id` and `query`
(other columns are kept as they are).

Output:
  <out>/perplexity-<date>.json   raw answers, sources and cost per query (saved
                                 after every call)
  <out>/perplexity-<date>.csv    one row per query in the run-log format, with
                                 brand and competitor mentions pre-filled
                                 (a person checks them before they count);
                                 failed calls are marked not-run
  A second run on the same day gets a -2 suffix instead of overwriting.

Usage:
  ask_perplexity.py query-set.csv --brand "Fernhill Coffee" \
      --competitors "Ridgeback Roasters,Copper Kettle" --out runs/
  ask_perplexity.py query-set.csv --dry-run          # show what would be sent
  ask_perplexity.py --parse saved.json --brand ...   # re-read a saved run, no calls

The API answer is not the same as the answer a shopper sees in the Perplexity app:
the app adds shopping cards, location and personalisation. Treat it as one more
sample, labelled "Perplexity API", never as the app.

Endpoint, request shape and response shape: references/ai-shopping-facts.md.
Python standard library only.
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_ENDPOINT = "https://api.perplexity.ai/v1/agent"
DEFAULT_EFFORT = "low"


def load_key() -> str:
    key = os.environ.get("PERPLEXITY_API_KEY", "").strip()
    if key:
        return key
    env = Path(".env")
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("PERPLEXITY_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def read_queries(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows or "id" not in rows[0] or "query" not in rows[0]:
        sys.exit(f"{path}: needs a header row with at least 'id' and 'query'")
    ids = [r["id"] for r in rows]
    if len(ids) != len(set(ids)):
        sys.exit(f"{path}: query ids must be unique")
    return rows


def build_request(query: str, effort: str, model: str | None, instructions: str | None) -> dict:
    # No system instructions by default: telling the model to name brands would
    # inflate the very rate we are measuring.
    body = {"input": query, "tools": [{"type": "web_search"}], "stream": False}
    if instructions:
        body["instructions"] = instructions
    if model:
        body["model"] = model
    else:
        body["effort"] = effort
    return body


def call(endpoint: str, key: str, body: dict, timeout: int = 120) -> dict:
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def parse_response(raw: dict) -> dict:
    """Pull answer text, cited URLs and cost out of a response.

    Reads the Agent API shape (output[] items of type message / search_results) and,
    as a fallback, the older chat-completions shape (choices, citations,
    search_results), so a saved run from either still parses.
    """
    texts, sources, seen = [], [], set()

    def add_source(url: str, title: str = "", date: str = "") -> None:
        if url and url not in seen:
            seen.add(url)
            sources.append({"url": url, "title": title or "", "date": date or ""})

    for item in raw.get("output", []) or []:
        kind = item.get("type")
        if kind == "message":
            for part in item.get("content", []) or []:
                if part.get("type") in ("output_text", "text") and part.get("text"):
                    texts.append(part["text"])
                for note in part.get("annotations", []) or []:
                    if note.get("url"):
                        add_source(note["url"], note.get("title", ""))
        elif kind == "search_results":
            for result in item.get("results", []) or []:
                add_source(result.get("url", ""), result.get("title", ""), result.get("date", ""))

    for choice in raw.get("choices", []) or []:
        content = (choice.get("message") or {}).get("content")
        if content:
            texts.append(content)
    for url in raw.get("citations", []) or []:
        if isinstance(url, str):
            add_source(url)
    for result in raw.get("search_results", []) or []:
        add_source(result.get("url", ""), result.get("title", ""), result.get("date", ""))

    cost = ((raw.get("usage") or {}).get("cost") or {}).get("total_cost")
    return {"answer": "\n\n".join(texts).strip(), "sources": sources, "cost_usd": cost}


def domain(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def mentions(text: str, names: list[str]) -> list[str]:
    found = []
    for name in names:
        if name and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.IGNORECASE):
            found.append(name)
    return found


def first_position(text: str, name: str) -> int | None:
    """Rough rank: which numbered or bulleted item first mentions the name."""
    items = [l for l in text.splitlines() if re.match(r"^\s*(\d+[.)]|[-*•])\s+", l)]
    for index, line in enumerate(items, start=1):
        if re.search(re.escape(name), line, re.IGNORECASE):
            return index
    return None


def to_rows(records: list[dict], brand: str, competitors: list[str], store_domain: str) -> list[dict]:
    rows = []
    for rec in records:
        parsed = rec["parsed"]
        text = parsed["answer"]
        domains = [domain(s["url"]) for s in parsed["sources"]]
        failed = bool(rec.get("raw", {}).get("error")) or not text  # the Agent API sends "error": null on success
        brand_hit = bool(mentions(text, [brand])) if brand else False
        position = first_position(text, brand) if brand_hit else None
        named = "not-run" if failed else ("yes" if brand_hit else "no")
        rows.append({
            "query_id": rec["id"],
            "query": rec["query"],
            "assistant": "Perplexity API",
            "date": rec["date"],
            "logged_out": "n/a (API)",
            "brand_named": named,
            "brand_position": position or "",
            "competitors_named": "; ".join(mentions(text, competitors)),
            "store_cited": "yes" if store_domain and store_domain in domains else "no",
            "cited_domains": "; ".join(dict.fromkeys(domains)),
            "wrong_facts": "",
            "notes": "call failed" if failed else "auto-filled, check by hand",
        })
    return rows


def output_paths(out: Path, stamp: str) -> tuple[Path, Path]:
    """perplexity-<date>.json/.csv; a second run on the same day gets -2, -3..."""
    out.mkdir(parents=True, exist_ok=True)
    base, n = f"perplexity-{stamp}", 1
    while (out / f"{base}.json").exists() or (out / f"{base}.csv").exists():
        n += 1
        base = f"perplexity-{stamp}-{n}"
    return out / f"{base}.json", out / f"{base}.csv"


def save_json(records: list[dict], json_path: Path) -> None:
    json_path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")


def write_outputs(records: list[dict], args, json_path: Path, csv_path: Path) -> None:
    save_json(records, json_path)
    competitors = [c.strip() for c in (args.competitors or "").split(",") if c.strip()]
    rows = to_rows(records, args.brand or "", competitors, (args.store_domain or "").lower())
    if rows:
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    named = sum(r["brand_named"] == "yes" for r in rows)
    cost = sum(r["parsed"]["cost_usd"] or 0 for r in records)
    print(f"Saved {json_path} and {csv_path}")
    print(f"{len(rows)} queries · brand named in {named} · reported cost ${cost:.4f}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("queries", nargs="?", type=Path, help="query set CSV (id, query)")
    parser.add_argument("--brand", help="store or brand name to look for in answers")
    parser.add_argument("--store-domain", help="store domain, e.g. fernhill.example")
    parser.add_argument("--competitors", help="comma-separated competitor names")
    parser.add_argument("--out", type=Path, default=Path("."), help="output folder")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument("--effort", default=DEFAULT_EFFORT, help="Agent API effort preset")
    parser.add_argument("--model", help="explicit provider/model id instead of --effort")
    parser.add_argument("--instructions", help="optional system instructions (default: none)")
    parser.add_argument("--pause", type=float, default=1.0, help="seconds between calls")
    parser.add_argument("--max", type=int, default=30, help="refuse sets larger than this")
    parser.add_argument("--dry-run", action="store_true", help="print requests, call nothing")
    parser.add_argument("--parse", type=Path, help="re-read a saved perplexity-*.json")
    args = parser.parse_args()
    stamp = dt.date.today().isoformat()

    if args.parse:
        records = json.loads(args.parse.read_text(encoding="utf-8"))
        for rec in records:
            rec["parsed"] = parse_response(rec.get("raw", {}))
        write_outputs(records, args, *output_paths(args.out, stamp + "-reparsed"))
        return 0

    if not args.queries:
        parser.error("give a query set CSV, or --parse a saved run")
    queries = read_queries(args.queries)
    if len(queries) > args.max:
        sys.exit(f"{len(queries)} queries is over --max {args.max}. Trim the set or raise --max.")

    if args.dry_run:
        for row in queries:
            print(json.dumps({"id": row["id"], "request": build_request(row["query"], args.effort, args.model, args.instructions)}))
        print(f"{len(queries)} requests to {args.endpoint} (dry run, nothing sent)")
        return 0

    key = load_key()
    if not key:
        sys.exit("PERPLEXITY_API_KEY is not set. Use the free path (ask by hand) or add the key to .env.")

    json_path, csv_path = output_paths(args.out, stamp)
    records = []
    for number, row in enumerate(queries, start=1):
        body = build_request(row["query"], args.effort, args.model, args.instructions)
        try:
            raw = call(args.endpoint, key, body)
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:300]
            print(f"[{row['id']}] HTTP {error.code}: {detail}", file=sys.stderr)
            raw = {"error": f"HTTP {error.code}", "detail": detail}
        except (urllib.error.URLError, OSError, ValueError) as error:
            # connection reset, timeout, or a reply that isn't JSON
            print(f"[{row['id']}] request failed: {error}", file=sys.stderr)
            raw = {"error": str(error)}
        records.append({"id": row["id"], "query": row["query"], "date": stamp,
                        "request": body, "raw": raw, "parsed": parse_response(raw)})
        save_json(records, json_path)  # keep paid answers even if a later call crashes
        print(f"{number}/{len(queries)} {row['id']} done")
        time.sleep(args.pause)

    write_outputs(records, args, json_path, csv_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
