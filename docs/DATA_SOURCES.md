# Data sources: what you can actually get

The pipeline is only as good as its inputs, and the inputs are the hard part.
None of the three platforms you want offers a simple public API for the data
you need. This is the honest state of each.

## TikTok — trending hashtags

| Route | Access | Reliability |
| --- | --- | --- |
| Research API (`open.tiktokapis.com`) | Approved researchers only; application required | Official and stable |
| Creative Center (`ads.tiktok.com/creative_radar_api`) | Public but undocumented | Best-effort. Rate-limited, anti-bot protected, can change or break without notice |
| Your own seed list (`[trends] seed_terms`) | Always | Total |

The adapter tries all three in that order. **Expect to end up on the seed list**
unless you get Research API access. That is less of a loss than it sounds:
hashtag discovery is the least valuable stage of this pipeline. Knowing that
`#cloudslippers` is trending tells you nothing you can act on. The demand proof
and the margin maths are where the decisions actually get made, and those work
fine on a list of terms you maintain yourself.

Automated scraping of TikTok outside these routes breaks their terms of
service. This repo does not do it.

## eBay — sold listings

Two APIs, very different access:

- **Browse API** — active listings. Any registered developer account. This is
  your competition count.
- **Marketplace Insights API** — items *sold* in the last 90 days. **Gated.**
  You must apply to eBay and be approved; most applications for small accounts
  are not. This is the number that proves demand.

Without Insights, the adapter falls back to inferring sales from the active
listing pool at a deliberately conservative 15% monthly sell-through, and sets
`sold_is_estimate` on the result. The digest then prints
_"Sold count is an estimate"_ next to that pick.

**Do not commit money on an estimated sold count.** Treat it as a shortlist to
verify by hand — eBay's own "sold items" search filter is free, it just is not
machine-readable. Verifying three products by hand takes five minutes and is
the difference between a real signal and a guess.

## Depop — sold listings

No public API. The only programmatic access is the internal endpoints the site
calls, and using those for automated collection breaks Depop's terms.

The adapter therefore reads a CSV you maintain (`term,sold_count,active_count,
median_sold_price`). If you want Depop in the ranking, you supply the numbers.

## AliExpress — supplier pricing

The Open Platform affiliate/dropshipping API at `api-sg.aliexpress.com`.
Requires an app key and secret from `openservice.aliexpress.com`, plus approval
for the affiliate product API. Approval takes time and is not guaranteed.

Requests are signed (sorted params, HMAC-SHA256, uppercase hex). The signing is
isolated in `AliExpressSource._sign` and unit-tested, because a bad signature
returns a generic error that is miserable to debug.

## Running without any of it

Every adapter has a `fixture` counterpart. `[sources]` set to `fixture` runs the
entire pipeline offline on deterministic sample data. That is the default, it is
what CI runs, and it is how you should evaluate whether the scoring model
matches your judgement before you spend a week chasing API approvals.
