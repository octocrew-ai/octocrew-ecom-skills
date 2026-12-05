# Tools

Every skill does its job with your agent's own web access and the exports you give it.
That is the free path, and it always comes first. Each tool below adds something to one
step. Use the ones that fit, skip the rest.

These are the tools Alina and the Octocrew team use. We have no paid relationship with any of them.

| Job | What we use | What it adds | Cost | Free path |
|---|---|---|---|---|
| Store data | Shopify Admin API (custom app, read scopes only) | Products, collections, orders and policies without copy-paste | Free with your store | Product CSV and order exports from Shopify admin |
| Site traffic | Google Analytics 4 Data API | Sessions, conversion rate and revenue by channel and landing page | Free | GA4 report exports |
| Search data | Google Search Console API | Queries, pages, clicks and positions | Free | Search Console exports |
| Page speed | PageSpeed Insights API | Core Web Vitals from real Chrome users, plus lab data | Free; get a free key, since keyless calls share one daily quota and often hit it | pagespeed.web.dev by hand |
| Competitor ads | Meta Ad Library | Every active ad a brand runs on Facebook and Instagram | Free | Same, it's public |
| Ad results | Meta Marketing API (read) | Spend, ROAS, CTR and frequency by ad | Free with an ad account | Ads Manager CSV export |
| Email | Klaviyo API | Flow and campaign results; drafts staged as templates | Free tier, then plans | Klaviyo CSV exports; paste the copy |
| Agent and search visibility | treg.to (one token for ChatGPT and Perplexity answers, Serper Google Shopping, Exa, Firecrawl, DataForSEO) | ChatGPT's web answer and Perplexity's, three runs per query, for `/ai-shopping-visibility` | Pay per call, about $0.004 per query and run for both assistants | Asking assistants by hand |
| Research and AI answers | Perplexity API (Agent API; the older Sonar endpoint is deprecated) | Cited web answers; one of the assistants checked by `/ai-shopping-visibility` | Pay per call | The agent's own web search; asking assistants by hand |
| Keyword data | Ahrefs | Search volume, difficulty and competitor rankings | Paid plans | Google autocomplete, Search Console |
| Images | Gemini image models (Google AI Studio) | Product scenes and ad images from your product photos | Pay per image, small free tier | Your own photos; the skill writes the shot list |
| Video | Higgsfield | Short product and UGC-style ad video | Plans with credits | A phone and the shot list the skill writes |
| Video comments | YouTube Data API | Comments under category and competitor videos, for `/customer-voice` | Free key with a daily quota | Read comments on the video page |
| Social scheduling | Buffer | Queue the drafts on every channel | Free plan for 3 channels | Post by hand |
| Reviews | Your review app's export (Judge.me, Okendo, Yotpo, Loox) | All reviews in one file | Free | Copy the reviews from product pages |

## Keys

Put keys in `.env` in your workspace (or `brands/<slug>/.env` for one store among
several). Skills check for these names and never print them:

```
SHOPIFY_STORE_DOMAIN=
SHOPIFY_ADMIN_TOKEN=
GA4_PROPERTY_ID=
GOOGLE_APPLICATION_CREDENTIALS=
PAGESPEED_API_KEY=
META_ACCESS_TOKEN=
KLAVIYO_API_KEY=
PERPLEXITY_API_KEY=
TREG_TOKEN=
GEMINI_API_KEY=
YOUTUBE_API_KEY=
```

Give every key read-only scopes where the platform allows it. Skills only read and draft.
