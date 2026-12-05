#!/usr/bin/env python3
"""Compare two AI-shopping visibility runs: what the store gained, lost and held.

For MONITOR mode of /ai-shopping-visibility. Both sides are run logs in the same CSV
format (one row per query and assistant):

  query_id, query, assistant, date, logged_out, brand_named, brand_position,
  competitors_named, store_cited, cited_domains, wrong_facts, notes

brand_named takes one of:
  yes          named as an option
  sometimes    named in some runs but not all (variance check); counts as half
  no           not named
  no-overview  Google showed no AI Overview for this query
  not-run      the assistant couldn't be run (or the API call failed)
The last two are left out of the comparison, never counted as lost.

Several run files from the same day (one per assistant) can be passed per side.

Usage:
  compare_runs.py --before runs/*-2026-11-26.csv --after runs/*-2026-12-24.csv
  compare_runs.py --before ... --after ... --json

The script refuses to compare when query ids or query texts differ between the two
sides: a monitor run reruns the exact baseline set. Fix the run, don't widen the set.
Python standard library only.
"""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

SCORES = {"yes": 1.0, "y": 1.0, "true": 1.0, "1": 1.0, "sometimes": 0.5,
          "no": 0.0, "n": 0.0, "false": 0.0, "0": 0.0}
SKIP = {"no-overview", "not-run", "n/a", ""}


def load(paths: list[Path]) -> dict[tuple[str, str], dict]:
    rows = {}
    for path in paths:
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                key = (row.get("query_id", "").strip(), row.get("assistant", "").strip())
                if key[0] and key[1]:
                    rows[key] = row
    return rows


def score(row: dict) -> float | None:
    value = row.get("brand_named", "").strip().lower()
    if value in SKIP:
        return None
    if value not in SCORES:
        sys.exit(f"Unknown brand_named value '{value}' for {row.get('query_id')}; "
                 "use yes / sometimes / no / no-overview / not-run")
    return SCORES[value]


def split(value: str) -> set[str]:
    return {v.strip().lower() for v in (value or "").split(";") if v.strip()}


def texts(rows: dict) -> dict[str, str]:
    out = {}
    for (qid, _), row in rows.items():
        out.setdefault(qid, " ".join(row.get("query", "").split()).lower())
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--before", nargs="+", type=Path, required=True)
    parser.add_argument("--after", nargs="+", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    before, after = load(args.before), load(args.after)
    old_q, new_q = texts(before), texts(after)
    if set(old_q) != set(new_q):
        print("Query sets differ. A monitor run must reuse the baseline set exactly.")
        if set(old_q) - set(new_q):
            print(f"  missing from the new run: {', '.join(sorted(set(old_q) - set(new_q)))}")
        if set(new_q) - set(old_q):
            print(f"  not in the baseline: {', '.join(sorted(set(new_q) - set(old_q)))}")
        return 1
    reworded = sorted(q for q in old_q if old_q[q] and new_q[q] and old_q[q] != new_q[q])
    if reworded:
        print("Query text changed for: " + ", ".join(reworded))
        print("A reworded query is a different query. Rerun with the baseline wording.")
        return 1

    status = {"gained": [], "lost": [], "held": [], "absent": [], "partial": [], "not compared": []}
    competitor_shift = Counter()
    domains_before, domains_after = Counter(), Counter()
    total_before = total_after = 0.0
    for key in sorted(set(before) | set(after)):
        old, new = before.get(key), after.get(key)
        label = f"{key[0]} · {key[1]}"
        if old is None or new is None:
            status["not compared"].append(label + (" (assistant not in baseline)" if old is None else " (assistant not run now)"))
            continue
        was, now = score(old), score(new)
        if was is None or now is None:
            reason = old.get("brand_named") if was is None else new.get("brand_named")
            status["not compared"].append(f"{label} ({reason or 'blank'})")
            continue
        total_before += was
        total_after += now
        if was == now:
            bucket = "held" if was == 1 else "absent" if was == 0 else "partial"
        else:
            bucket = "gained" if now > was else "lost"
        status[bucket].append(label + ("" if was in (0, 1) and now in (0, 1) else f" ({was:g} -> {now:g})"))
        for name in split(new.get("competitors_named", "")) - split(old.get("competitors_named", "")):
            competitor_shift[name] += 1
        for name in split(old.get("competitors_named", "")) - split(new.get("competitors_named", "")):
            competitor_shift[name] -= 1
        domains_before.update(split(old.get("cited_domains", "")))
        domains_after.update(split(new.get("cited_domains", "")))

    compared = sum(len(status[b]) for b in ("gained", "lost", "held", "absent", "partial"))
    new_domains = sorted(set(domains_after) - set(domains_before), key=lambda d: -domains_after[d])
    gone_domains = sorted(set(domains_before) - set(domains_after), key=lambda d: -domains_before[d])

    if args.json:
        print(json.dumps({
            "compared": compared, "named_before": total_before, "named_after": total_after,
            **status, "competitor_shift": dict(competitor_shift),
            "new_cited_domains": new_domains, "dropped_cited_domains": gone_domains,
        }, indent=2))
        return 0

    print(f"Pairs compared (query x assistant): {compared}")
    print(f"Brand named, over those pairs: {total_before:g} before, {total_after:g} now "
          "('sometimes' counts as half)")
    for bucket in ("gained", "lost", "held", "partial", "not compared"):
        print(f"\n{bucket.upper()} ({len(status[bucket])})")
        for label in status[bucket]:
            print(f"  {label}")
    moved = [(n, c) for n, c in competitor_shift.most_common() if c]
    if moved:
        print("\nCompetitors named more (+) or less (-) often")
        for name, change in moved:
            print(f"  {name}: {change:+d}")
    if new_domains:
        print("\nNewly cited domains: " + ", ".join(new_domains[:15]))
    if gone_domains:
        print("No longer cited: " + ", ".join(gone_domains[:15]))
    print("\nOne run per side is a sample, not a trend. A single flip is noise until it repeats.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
