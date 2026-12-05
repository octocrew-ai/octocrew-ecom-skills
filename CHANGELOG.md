# Changelog

## Unreleased

- ai-shopping-visibility 0.2.0: `scripts/ask_treg.py` runs ChatGPT's web answer and
  Perplexity through one treg.to token, three runs per query, and writes the run log with
  `yes` / `sometimes` / `no` folded from the runs; a variance note from a three-run test;
  a query-set rule against building the set only from the store's own topics; treg facts.
- ai-shopping-visibility fix: `ask_perplexity.py` marked every answer `not-run`, because
  the Agent API sends `"error": null` on success and the check looked only for the key.

## 0.1.0 (2026-11-26)

First release. Twelve skills for online stores:

- foundation: start-here, brand-voice, customer-voice, competitor-watch;
- store: product-pages, store-audit;
- traffic: seo-content, ai-shopping-visibility, ad-creative;
- retention: email-flows, social-posts;
- numbers: weekly-store-report.

Also in this release:

- a shared brand folder;
- dated facts files that expire;
- CI that checks the conventions, facts freshness and the scripts.
