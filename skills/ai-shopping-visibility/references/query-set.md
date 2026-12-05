# Building the query set

Load this in AUDIT mode, before writing `query-set.csv`. The set is the measuring stick.
Every later run reuses it unchanged, so the time to get it right is now.

## The five money-query types

| Type | Shape | Why it matters |
|---|---|---|
| `best-for` | best <category> for <use / person / constraint> | The core shopping question. The assistant names a short list of products; being on that list is the whole game |
| `vs` | <store or product> vs <competitor>; <A> or <B> for <use> | The buyer is already deciding. Losing here loses a sale that was nearly yours |
| `is-good` | is <brand> good; <brand> reviews; is <brand> worth it | What the assistant says about the store when a shopper checks it. Wrong facts show up here first |
| `under-price` | <category> under $<N>; cheap / affordable <category> that <job> | Price-banded answers; the store's price data has to be readable to qualify |
| `problem` | how to <job the product does>; why is my <thing> <problem> | Upstream questions where a product gets suggested as the fix. Lower intent, but cheap to win with content |

Default mix for 20 queries: 7 `best-for`, 4 `vs`, 3 `is-good`, 3 `under-price`,
3 `problem`. Shift it toward what the store's buyers actually ask.

## Where the queries come from

- **`catalog.md`**: hero products and the categories they compete in. Use the shopper's
  category word, not the store's collection name ("whole bean coffee", not "Origins").
- **`customers.md`**: the jobs and constraints customers name in reviews ("for a French
  press", "low acid", "fits a deep-pocket mattress"). These make `best-for` queries real.
- **`competitors.md`**: the 2-3 brands named most often against the store, for `vs`.
- **Search Console or Google autocomplete**: if available, the long questions that
  already bring impressions. Rewrite as a person would ask an assistant, in a full
  sentence.

Write queries the way shoppers type to an assistant: longer than a search, with a
constraint. "best coffee beans" is a search query. "what's the best whole bean coffee for
a French press if I don't like bitter coffee" is an assistant query.

## Rules for a set that stays useful

- 15-30 queries. Under 15 and one flip swings the result. Over 30 and the by-hand
  path takes too long to repeat, so nobody reruns it.
- Stable ids (`q01`...). Never reuse an id for a different query.
- No query names the store, except `vs` and `is-good`. Otherwise you only measure
  whether the assistant can repeat the name you gave it.
- One market and language per set. A UK set is a second set, not extra rows.
- Don't build the set only from topics the store already has pages on. Assistants find
  those pages, so a set drawn from them shows where the store is already visible and
  says little about where buyers ask and it is absent. Take at least a third of the
  queries from buyer questions with no store page yet (`customers.md`, the roundups that
  name competitors, Search Console queries with impressions and no clicks).
- Freeze the set after the baseline. A new idea goes in `query-ideas.md` and joins at the
  next quarterly re-baseline, never in a scheduled run.

## Example: Fernhill Coffee (sample store)

Fernhill sells whole-bean specialty coffee by subscription, US only, bags from about $16
to $24 (illustrative). Competitors in `competitors.md`: Ridgeback Roasters and Copper
Kettle (both fictional).

```csv
id,type,query
q01,best-for,What's the best whole bean coffee subscription for someone who drinks one pot a day?
q02,best-for,Best coffee beans for a French press that aren't bitter
q03,best-for,Best low acid whole bean coffee for a sensitive stomach
q04,best-for,What coffee subscription lets me pick single origins and pause easily?
q05,best-for,Best freshly roasted coffee delivered in the US
q06,best-for,Best coffee subscription gift for a dad who uses a pour-over
q07,best-for,Best decaf whole bean coffee that still tastes like coffee
q08,vs,Fernhill Coffee vs Ridgeback Roasters subscription
q09,vs,Fernhill Coffee or Copper Kettle for espresso at home?
q10,vs,Is a coffee subscription better than buying beans at the grocery store?
q11,vs,Ridgeback Roasters alternatives
q12,is-good,Is Fernhill Coffee good?
q13,is-good,Fernhill Coffee subscription reviews
q14,is-good,Is Fernhill Coffee worth the price?
q15,under-price,Good whole bean coffee subscription under $20 a bag
q16,under-price,Affordable specialty coffee beans that ship fast
q17,under-price,Best coffee gift under $40
q18,problem,How long do whole coffee beans stay fresh after roasting?
q19,problem,Why does my French press coffee taste bitter?
q20,problem,How to choose coffee beans for a pour-over
```

Note q11: an "alternatives" query for the main competitor is often the cheapest win,
because roundup articles answer it and the store can get into those articles.

For Loom & Lane (sample store, linen bedding), the same shape gives queries like "best
linen sheets for hot sleepers", "linen vs percale for summer", "are Loom & Lane sheets
good", "linen duvet cover under $200", "why do linen sheets feel rough at first".

## The run log

Every run, by hand or by script, goes into one CSV per assistant per date in
`./campaigns/ai-visibility/runs/`, with these columns:

`query_id, query, assistant, date, logged_out, brand_named, brand_position,
competitors_named, store_cited, cited_domains, wrong_facts, notes`

- `brand_named`: one of
  - `yes`: the store or one of its products is named as an option;
  - `sometimes`: named in some runs but not all (one of two by hand, one or two of
    three with `ask_treg.py`); counts as half;
  - `no`: not named;
  - `no-overview`: Google showed no AI Overview for this query;
  - `not-run`: the assistant couldn't be run, or the API call failed.
  The last two are left out of comparisons, never counted as lost. A link in the
  sources without a mention in the text is `store_cited: yes`, `brand_named: no`.
- `brand_position`: the item number in a ranked or bulleted list; blank if not listed.
- `wrong_facts`: the claim, word for word, and the correct fact from `store-facts.md`.
- `logged_out`: yes / no. Logged-in answers carry memory and history; note it either way.
