#!/usr/bin/env python3
"""Run a fixed AI-shopping query set through ChatGPT and Perplexity via treg.to, several times each.

Optional helper for /ai-shopping-visibility, next to ask_perplexity.py. The free path
(asking assistants by hand) needs no script. This one costs money per call, billed by
treg to your team's prepaid balance; run --dry-run first to see the calls and the
estimate.

Why it exists: ask_perplexity.py covers Perplexity only, and ChatGPT stays by hand. One
treg token reaches both:
  chatgpt     treg.ai-search.chatgpt.scrape   the ChatGPT answer with web search that a
                                              logged-out shopper sees, with its sources
  perplexity  perplexity.web.answer.fast      Perplexity's API answer with web search
Prices in references/ai-shopping-facts.md (treg section).

Each query runs --runs times per assistant (default 3), interleaved, so the variance check
is built in: the run-log row says yes (named in every run), sometimes (in some runs,
counts as half), no, or not-run (every call failed).

Reads TREG_TOKEN from the environment (or from a .env file in the current folder). The
token is never printed.

Output:
  <out>/treg-<date>.json            raw answers, sources and cost per call (saved after
                                    every call)
  <out>/<assistant>-<date>.csv      one row per query in the run-log format
                                    (references/query-set.md), mentions pre-filled for a
                                    person to check; compare_runs.py reads it as is
  A second run on the same day gets a -2 suffix instead of overwriting.

Usage:
  ask_treg.py query-set.csv --brand "Fernhill Coffee" --store-domain fernhill.example \
      --competitors "Ridgeback Roasters,Copper Kettle" --country US --out runs/
  ask_treg.py query-set.csv --dry-run              # the calls and the estimate, nothing sent
  ask_treg.py --parse treg-2026-12-05.json --brand ...  # re-read a saved run, no calls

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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ask_perplexity import domain, first_position, mentions, parse_response, read_queries  # noqa: E402

BASE = "https://treg.to/call/"
# endpoint, estimated USD per call (treg catalog, upper end), label in the run log
ASSISTANTS = {
    "chatgpt": ("treg.ai-search.chatgpt.scrape", 0.004, "ChatGPT (web answer via treg)"),
    "perplexity": ("perplexity.web.answer.fast", 0.012, "Perplexity API (via treg)"),
}
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")


def load_token() -> str:
    token = os.environ.get("TREG_TOKEN", "").strip()
    if token:
        return token
    env = Path(".env")
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("TREG_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def build_request(assistant: str, query: str, country: str, language: str) -> dict:
    if assistant == "chatgpt":
        return {"prompt": query, "country": country, "language": language}
    # max_output_tokens: 512 is the endpoint's maximum; max_steps must be 1
    return {"preset": "fast", "input": query, "max_steps": 1, "max_output_tokens": 512}


def call(token: str, assistant: str, body: dict, timeout: int = 180) -> tuple[dict, float | None]:
    endpoint, est, _ = ASSISTANTS[assistant]
    request = urllib.request.Request(BASE + endpoint, data=json.dumps(body).encode(), method="POST", headers={
        "X-Treg-Token": token, "Content-Type": "application/json",
        "User-Agent": "octocrew-ecom-skills/ai-shopping-visibility",
        # one provider per call, and never more than this per call
        "X-Treg-Route-Max-Cost": f"{max(0.02, est * 1.25):.3f}", "X-Treg-Route-Waterfall": "0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        charged = response.headers.get("X-Treg-Cost-Micro")
        raw = json.loads(response.read().decode("utf-8"))
    return raw, (int(charged) / 1e6 if charged and charged.isdigit() else None)


def parse_answer(assistant: str, raw: dict) -> dict:
    """Answer text (images stripped), sources and the model the answer reports."""
    if assistant == "perplexity":
        parsed = parse_response(raw)
        parsed["model"] = raw.get("model") or ""
    else:
        out = raw.get("output") or {}
        text = out.get("markdown") or out.get("answer") or ""
        sources = [{"url": s.get("url", ""), "title": s.get("title") or ""}
                   for s in out.get("sources") or [] if isinstance(s, dict) and s.get("url")]
        found = re.search(r'"model":\s*"([^"]+)"', json.dumps(raw.get("raw") or {}))
        parsed = {"answer": text, "sources": sources, "model": found.group(1) if found else ""}
    # image captions ("![Brand | tagline](...)") are not a mention
    parsed["answer"] = IMAGE.sub("", parsed["answer"]).strip()
    return parsed


def to_rows(records: list[dict], assistant: str, brand: str, competitors: list[str], store_domain: str) -> list[dict]:
    rows, by_query = [], {}
    for rec in records:
        if rec["assistant"] == assistant:
            by_query.setdefault(rec["id"], []).append(rec)
    for qid, runs in by_query.items():
        ok = [r for r in runs if not r["raw"].get("error") and r["parsed"]["answer"]]
        hits = [r for r in ok if brand and mentions(r["parsed"]["answer"], [brand])]
        if not ok:
            named = "not-run"
        elif len(hits) == len(ok):
            named = "yes"
        else:
            named = "sometimes" if hits else "no"
        positions = [first_position(r["parsed"]["answer"], brand) for r in hits]
        domains = [domain(s["url"]) for r in ok for s in r["parsed"]["sources"]]
        comp = sorted({c for r in ok for c in mentions(r["parsed"]["answer"], competitors)})
        models = sorted({r["parsed"].get("model") for r in ok if r["parsed"].get("model")})
        rows.append({
            "query_id": qid,
            "query": runs[0]["query"],
            "assistant": ASSISTANTS[assistant][2],
            "date": runs[0]["date"],
            "logged_out": "yes (scraped)" if assistant == "chatgpt" else "n/a (API)",
            "brand_named": named,
            "brand_position": next((p for p in positions if p), ""),
            "competitors_named": "; ".join(comp),
            "store_cited": "yes" if store_domain and store_domain in domains else "no",
            "cited_domains": "; ".join(dict.fromkeys(domains)),
            "wrong_facts": "",
            "notes": (f"named in {len(hits)} of {len(ok)} runs; model {', '.join(models) or 'not shown'}; "
                      f"{len(runs) - len(ok)} failed; auto-filled, check by hand"),
        })
    return rows


def output_paths(out: Path, stamp: str, assistants: list[str]) -> tuple[Path, dict]:
    out.mkdir(parents=True, exist_ok=True)
    suffix, n = "", 1
    while (out / f"treg-{stamp}{suffix}.json").exists() or any(
            (out / f"{a}-{stamp}{suffix}.csv").exists() for a in assistants):
        n += 1
        suffix = f"-{n}"
    return out / f"treg-{stamp}{suffix}.json", {a: out / f"{a}-{stamp}{suffix}.csv" for a in assistants}


def write_outputs(records: list[dict], args, json_path: Path, csv_paths: dict) -> None:
    json_path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    competitors = [c.strip() for c in (args.competitors or "").split(",") if c.strip()]
    print(f"Saved {json_path}")
    for assistant, path in csv_paths.items():
        rows = to_rows(records, assistant, args.brand or "", competitors, (args.store_domain or "").lower())
        if not rows:
            continue
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        count = {k: sum(r["brand_named"] == k for r in rows) for k in ("yes", "sometimes", "no", "not-run")}
        print(f"Saved {path}: {len(rows)} queries · yes {count['yes']} · sometimes {count['sometimes']} · "
              f"no {count['no']} · not-run {count['not-run']}")
    charged = sum(r.get("charged_usd") or 0 for r in records)
    print(f"Charged (treg headers): ${charged:.4f}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("queries", nargs="?", type=Path, help="query set CSV (id, query)")
    parser.add_argument("--brand", help="store or brand name to look for in answers")
    parser.add_argument("--store-domain", help="store domain, e.g. fernhill.example")
    parser.add_argument("--competitors", help="comma-separated competitor names")
    parser.add_argument("--assistants", default="chatgpt,perplexity", help="comma-separated: chatgpt, perplexity")
    parser.add_argument("--runs", type=int, default=3, help="runs per query per assistant")
    parser.add_argument("--country", default="US", help="ChatGPT's country, ISO code (Perplexity has none)")
    parser.add_argument("--language", default="en")
    parser.add_argument("--cap", type=float, default=1.00, help="refuse a plan whose estimate is over this, USD")
    parser.add_argument("--out", type=Path, default=Path("."), help="output folder")
    parser.add_argument("--pause", type=float, default=1.0, help="seconds between calls")
    parser.add_argument("--max", type=int, default=30, help="refuse sets larger than this")
    parser.add_argument("--dry-run", action="store_true", help="print the plan and the estimate, call nothing")
    parser.add_argument("--parse", type=Path, help="re-read a saved treg-*.json")
    args = parser.parse_args()
    stamp = dt.date.today().isoformat()
    assistants = [a.strip() for a in args.assistants.split(",") if a.strip()]
    unknown = [a for a in assistants if a not in ASSISTANTS]
    if unknown:
        parser.error(f"unknown assistant(s): {', '.join(unknown)}; use {', '.join(ASSISTANTS)}")

    if args.parse:
        records = json.loads(args.parse.read_text(encoding="utf-8"))
        for rec in records:
            rec["parsed"] = parse_answer(rec["assistant"], rec.get("raw", {}))
        used = sorted({r["assistant"] for r in records})
        write_outputs(records, args, *output_paths(args.out, stamp + "-reparsed", used))
        return 0

    if not args.queries:
        parser.error("give a query set CSV, or --parse a saved run")
    queries = read_queries(args.queries)
    if len(queries) > args.max:
        sys.exit(f"{len(queries)} queries is over --max {args.max}. Trim the set or raise --max.")
    plan = [(run, row, a) for run in range(1, args.runs + 1) for row in queries for a in assistants]
    estimate = sum(ASSISTANTS[a][1] for _, _, a in plan)
    print(f"{len(plan)} calls ({len(queries)} queries x {args.runs} runs x {', '.join(assistants)}), "
          f"estimate up to ${estimate:.2f} (real charges are usually lower), cap ${args.cap:.2f}")
    if args.dry_run:
        return 0
    if estimate > args.cap + 1e-9:
        sys.exit("Estimate is over --cap. Fewer runs or queries, or raise --cap after telling the owner.")

    token = load_token()
    if not token:
        sys.exit("TREG_TOKEN is not set. Use the free path (ask by hand) or add the token to .env.")

    json_path, csv_paths = output_paths(args.out, stamp, assistants)
    records = []
    for number, (run, row, assistant) in enumerate(plan, start=1):
        body = build_request(assistant, row["query"], args.country, args.language)
        charged = None
        try:
            raw, charged = call(token, assistant, body)
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:300]
            print(f"[{row['id']} {assistant} run {run}] HTTP {error.code}: {detail}", file=sys.stderr)
            raw = {"error": f"HTTP {error.code}", "detail": detail}
            if error.code in (401, 402, 403):
                records.append({"id": row["id"], "query": row["query"], "assistant": assistant, "run": run,
                                "date": stamp, "request": body, "raw": raw, "charged_usd": None,
                                "parsed": {"answer": "", "sources": [], "model": ""}})
                write_outputs(records, args, json_path, csv_paths)
                sys.exit("Token or balance problem: stopped. Check the treg balance before rerunning.")
        except (urllib.error.URLError, OSError, ValueError) as error:
            print(f"[{row['id']} {assistant} run {run}] request failed: {error}", file=sys.stderr)
            raw = {"error": str(error)}
        records.append({"id": row["id"], "query": row["query"], "assistant": assistant, "run": run,
                        "date": stamp, "request": body, "raw": raw, "charged_usd": charged,
                        "parsed": parse_answer(assistant, raw) if not raw.get("error")
                        else {"answer": "", "sources": [], "model": ""}})
        json_path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"{number}/{len(plan)} {row['id']} {assistant} run {run} done")
        time.sleep(args.pause)

    write_outputs(records, args, json_path, csv_paths)
    return 0


if __name__ == "__main__":
    sys.exit(main())
