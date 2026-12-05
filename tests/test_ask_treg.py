"""Tests for skills/ai-shopping-visibility/scripts/ask_treg.py (and one fix in ask_perplexity.py).

Run: python3 -m unittest tests.test_ask_treg -v
Offline: no call reaches treg. Fixtures are trimmed answers in the shapes treg returns
(ChatGPT web answer; Perplexity Agent API, relayed as is), for the sample store
Fernhill Coffee (fictional).
"""
import csv
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "ai-shopping-visibility" / "scripts"
SCRIPT = SCRIPTS / "ask_treg.py"
sys.path.insert(0, str(SCRIPTS))

spec = importlib.util.spec_from_file_location("ask_treg", SCRIPT)
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)
import ask_perplexity as ap  # noqa: E402


def chatgpt(text, urls):
    return {"output": {"answer": text, "markdown": text,
                       "sources": [{"type": "chat_gpt_source", "url": u, "title": u} for u in urls]},
            "raw": {"tasks": [{"result": [{"model": "gpt-6"}]}]}, "_treg": {"served_by": "x"}}


def perplexity(text, urls):
    # The Agent API sends "error": null on a successful answer.
    return {"error": None, "model": "openai/gpt-6-luna", "output": [
        {"type": "search_results", "results": [{"url": u, "title": u} for u in urls]},
        {"type": "message", "content": [{"type": "output_text", "text": text, "annotations": []}]}]}


NAMED = "Good options:\n1. **Ridgeback Roasters**: dark roasts.\n2. **Fernhill Coffee**: single origins, easy pause."
NOT_NAMED = "Good options:\n1. **Ridgeback Roasters**: dark roasts.\n2. **Copper Kettle**: espresso blends."
CAPTION_ONLY = "![Fernhill Coffee | Fresh beans](https://images.example/x.png)\n1. **Copper Kettle**: blends."


def record(qid, assistant, run, raw):
    return {"id": qid, "query": f"query {qid}", "assistant": assistant, "run": run, "date": "2026-12-05",
            "request": {}, "raw": raw, "charged_usd": 0.0028, "parsed": at.parse_answer(assistant, raw)}


class AskTregRows(unittest.TestCase):
    def setUp(self):
        self.records = [
            # q01: named in all three ChatGPT runs
            *[record("q01", "chatgpt", r, chatgpt(NAMED, ["https://fernhill.example/subscriptions"])) for r in (1, 2, 3)],
            # q02: named in one of three runs -> sometimes
            record("q02", "chatgpt", 1, chatgpt(NAMED, ["https://ridgeback.example/"])),
            record("q02", "chatgpt", 2, chatgpt(NOT_NAMED, ["https://ridgeback.example/"])),
            record("q02", "chatgpt", 3, chatgpt(NOT_NAMED, [])),
            # q03: the name appears only in an image caption -> no
            *[record("q03", "chatgpt", r, chatgpt(CAPTION_ONLY, [])) for r in (1, 2)],
            # q04: every call failed -> not-run
            *[record("q04", "chatgpt", r, {"error": "HTTP 502"}) for r in (1, 2)],
            # Perplexity, q01: named in both runs
            *[record("q01", "perplexity", r, perplexity(NAMED, ["https://fernhill.example/"])) for r in (1, 2)],
        ]

    def rows(self, assistant):
        rows = at.to_rows(self.records, assistant, "Fernhill Coffee", ["Ridgeback Roasters", "Copper Kettle"],
                          "fernhill.example")
        return {r["query_id"]: r for r in rows}

    def test_runs_fold_into_yes_sometimes_no_not_run(self):
        rows = self.rows("chatgpt")
        self.assertEqual(rows["q01"]["brand_named"], "yes")
        self.assertEqual(rows["q02"]["brand_named"], "sometimes")
        self.assertIn("named in 1 of 3 runs", rows["q02"]["notes"])
        self.assertEqual(rows["q03"]["brand_named"], "no")
        self.assertEqual(rows["q04"]["brand_named"], "not-run")

    def test_position_citation_competitors_model(self):
        rows = self.rows("chatgpt")
        self.assertEqual(rows["q01"]["brand_position"], 2)
        self.assertEqual(rows["q01"]["store_cited"], "yes")
        self.assertEqual(rows["q02"]["competitors_named"], "Copper Kettle; Ridgeback Roasters")
        self.assertIn("model gpt-6", rows["q01"]["notes"])

    def test_perplexity_answer_with_error_null_counts(self):
        rows = self.rows("perplexity")
        self.assertEqual(rows["q01"]["brand_named"], "yes")
        self.assertEqual(rows["q01"]["assistant"], "Perplexity API (via treg)")
        self.assertIn("openai/gpt-6-luna", rows["q01"]["notes"])

    def test_ask_perplexity_treats_error_null_as_success(self):
        raw = perplexity(NAMED, [])
        rec = {"id": "q01", "query": "q", "date": "2026-12-05", "raw": raw, "parsed": ap.parse_response(raw)}
        self.assertEqual(ap.to_rows([rec], "Fernhill Coffee", [], "")[0]["brand_named"], "yes")

    def test_columns_match_the_run_log(self):
        columns = list(at.to_rows(self.records, "chatgpt", "Fernhill Coffee", [], "")[0].keys())
        self.assertEqual(columns, ["query_id", "query", "assistant", "date", "logged_out", "brand_named",
                                   "brand_position", "competitors_named", "store_cited", "cited_domains",
                                   "wrong_facts", "notes"])


class AskTregCli(unittest.TestCase):
    def test_dry_run_and_cap_call_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            qs = Path(tmp) / "query-set.csv"
            with qs.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["id", "type", "query"])
                for i in range(1, 11):
                    writer.writerow([f"q{i:02d}", "best-for", f"best coffee {i}"])
            env = {"PATH": "", "TREG_TOKEN": ""}
            dry = subprocess.run([sys.executable, str(SCRIPT), str(qs), "--dry-run"], capture_output=True,
                                 text=True, cwd=tmp, env=env)
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertIn("60 calls", dry.stdout)
            capped = subprocess.run([sys.executable, str(SCRIPT), str(qs), "--cap", "0.10"], capture_output=True,
                                    text=True, cwd=tmp, env=env)
            self.assertNotEqual(capped.returncode, 0)
            self.assertIn("over --cap", capped.stderr)
            self.assertEqual(list(Path(tmp).glob("treg-*.json")), [])

    def test_parse_rereads_a_saved_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            saved = Path(tmp) / "treg-2026-12-05.json"
            saved.write_text(json.dumps([
                {"id": "q01", "query": "q", "assistant": "perplexity", "run": 1, "date": "2026-12-05",
                 "raw": perplexity(NAMED, [])}]), encoding="utf-8")
            done = subprocess.run([sys.executable, str(SCRIPT), "--parse", str(saved), "--brand", "Fernhill Coffee",
                                   "--out", tmp], capture_output=True, text=True, cwd=tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("yes 1", done.stdout)


if __name__ == "__main__":
    unittest.main()
