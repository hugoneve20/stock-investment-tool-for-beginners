# Product scout

A daily pipeline that finds physical products worth reselling: it watches trend
signals, proves demand against real resale sold-listing data, prices the same
item at supplier level, applies a full cost model, and emails you a short list
of what clears your margin bar.

```
trends -> filter -> demand -> supply -> margin gate -> rank -> digest
```

Zero third-party dependencies. Python 3.11+ and nothing else.

## Quick start

```bash
git clone https://github.com/hugoneve20/stock-investment-tool-for-beginners
cd stock-investment-tool-for-beginners
cp config.example.toml config.toml

python -m scout run --dry-run        # full pipeline, offline sample data
python -m unittest discover -s tests -t .
```

That works immediately, with no API keys, on deterministic fixture data. Use it
to decide whether the scoring model agrees with your judgement before you go
chasing API approvals.

## The commands

```bash
python -m scout run                  # today's digest: rank, write, deliver
python -m scout run --dry-run        # print only, record nothing
python -m scout run --top 5          # show more than 3

python -m scout breakeven 24.99      # max you can pay and still clear the bar
python -m scout explain "led lights" # full economics for one term
python -m scout mark "x" rejected    # stop it being suggested again
python -m scout history              # what has been suggested before
```

## Start with `breakeven`

Before anything else, run this:

```
$ python -m scout breakeven 24.99
Sale price:              £24.99
Variable fees:           23.7% (£5.92)
Fixed per order:         £3.70
Margin floor:            50%
----------------------------------------------
Max landed unit cost:    £2.87
Required markup:         8.7x
```

**50% margin after real costs needs roughly an 8-9x markup, not 2x.** Fees,
postage, packaging, ads and a returns allowance take about a third of the sale
price before goods cost. This is the single most useful output of the whole
project and it takes one command to get.

It also rules out low-ticket items entirely:

```
$ python -m scout breakeven 9.99
IMPOSSIBLE at this price: fixed costs alone (£3.70) plus fees exceed
what 50% margin leaves.
You would need to sell at £14.07+ before any supplier cost is affordable.
```

Fixed costs do not shrink with the sale price, so anything under about £14
cannot clear 50% no matter how cheap the supplier is.

## Configuration

Everything lives in `config.toml` (copy from `config.example.toml`). Secrets
come from the environment — see `.env.example`.

The section that matters most is `[fees]`. **The defaults are typical eBay UK
figures, not your figures.** If your postage is £3.95 rather than £2.95, every
margin in every digest is wrong. Set these first.

`[thresholds]` holds the gates — margin floor, minimum sold count, sell-through,
supplier rating. `[weights]` tunes how the surviving candidates are ranked.

## Going live

Set each entry in `[sources]` from `fixture` to a live adapter as you obtain
credentials. Sources are independent: real eBay demand with fixture supply is a
perfectly reasonable intermediate state.

**Read [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) before you start.** None of
these platforms offers simple public access to the data you want. eBay sold
counts need an application. AliExpress needs approval. TikTok trending has no
generally available API at all. That document says exactly what each route
requires and what the pipeline does when it is unavailable.

## Automation

`.github/workflows/daily-scout.yml` runs it at 06:30 UTC daily, publishes the
digest to the job summary, and commits the history database so week-over-week
growth keeps working. Add your keys as repository secrets.

For a normal cron box:

```
30 6 * * * cd /path/to/repo && /usr/bin/python3 -m scout run >> data/scout.log 2>&1
```

## What it will not do for you

- It cannot tell you whether a product is any good. It measures margin, demand
  and momentum. Taste, brand fit and whether you want to spend six months
  posting waffle makers are yours.
- Estimated sold counts are labelled as estimates. Verify by hand before
  spending money.
- Trend data ages fast. A product with 30 days of sold history behind it is a
  much safer bet than a hashtag that spiked yesterday.

---

_The earlier UK stock screener that this repository started as still lives in
`index.html` and is unrelated to the above._
