# convexpi-replications

**Open, verified reference replications of canonical quantitative-finance strategies.**

Every strategy here is *recomputed from underlying building blocks* — reconstructing the Fama-French
factors from their component portfolios, forming long-short books by ranking assets — never read off
a finished factor. Each is scored **honestly out of sample** by splitting its returns at the paper's
publication year (the McLean & Pontiff test), and ships a **committed reference result** that CI
re-checks on every change, so the library stays trustworthy as it grows.

It pairs with the [ConvexPi](https://convexpi.ai) research library: each replication links to the
paper's wiki, and each paper's wiki links back to its runnable replication.

## Install
```bash
pip install git+https://github.com/convexpi/replications.git
```

## Use
```python
from replications import all_replications

reps = all_replications()
r = reps["jegadeesh_titman_momentum"]
print(r.report_card())     # IS vs OOS Sharpe, decay, turnover, net-of-cost, verdict
series = r.build()         # the recomputed daily return series
```

Run any replication on **live data** in Colab — see the badge in each `notebooks/<name>.ipynb`, or
the *Open in Colab* link on the [playground](https://convexpi.ai/playground) and on each paper's wiki.

## What's inside
See [`BENCHMARK.md`](BENCHMARK.md) for the live leaderboard. Each row is recomputed and OOS-scored:

| Strategy | Paper | Recomputed from |
|---|---|---|
| Value (HML) | Fama & French 1993 | 6 size × book-to-market portfolios |
| Size (SMB) | Banz 1981 | 6 size × book-to-market portfolios |
| Momentum (WML) | Jegadeesh & Titman 1993 | 6 size × prior-return portfolios |
| Profitability (RMW) | Novy-Marx 2013 | 6 size × operating-profitability portfolios |
| Industry momentum | Moskowitz & Grinblatt 1999 | 12 industry portfolios (ranked & rebalanced) |
| Trend (TSMOM) | Moskowitz, Ooi & Pedersen 2012 | a cross-asset futures universe (yfinance, live data) |
| Investment (CMA) | Cooper, Gulen & Schill 2008 | 6 size × investment portfolios |
| Short-term reversal | Jegadeesh 1990 | 6 size × prior-1-month portfolios |
| Long-term reversal | De Bondt & Thaler 1985 | 6 size × prior 13–60-month portfolios |

The leaderboard is re-run quarterly by CI and snapshotted to `history/leaderboard.jsonl`, so the
verdicts form a living time series. Some replications carry an honest `caveat` (e.g. short-term
reversal's gross Sharpe is unachievable net of costs). Most replications recompute from free,
offline Ken-French building blocks; a few are **live-data** (`online=True`) — e.g. trend (TSMOM)
pulls a cross-asset futures universe from Yahoo Finance — and run in their Colab notebook rather
than against a pinned CI reference.

## Reproduce the industry timing discrepancy

[Lab exercise 2](https://convexpi.ai/research/timing) compares a monthly shift with the
next-session rule in [portfolios.py](replications/portfolios.py). The
[student assignment](https://github.com/convexpi/missions/blob/main/docs/missions/timing.md)
uses a fixed April 2026 panel and gross returns from January 1999. Later leaderboard
input releases and modeled transaction costs are separate comparisons.

For a local check with sibling Platform and Replications checkouts, run the following
from their parent with matplotlib and the replication dependencies installed.

```bash
PYTHONPATH="$PWD/replications" python -m unittest discover -s platform/scripts -p test_research_snapshot.py
```

The tests use the same daily panel for both versions and check the current library
against the next-session portfolio, including weekend month-ends.

## Cross-validation against OSAP

The [OSAP comparison](tools/validate_against_osap.py) aligns monthly strategy
returns with mapped [Open Source Asset Pricing](https://www.openassetpricing.com)
series from Chen and Zimmermann. It preserves the signed correlation. The
labels use its absolute value, with clear from 0.70, partial from 0.40 and weak
below 0.40. An unmapped strategy remains unverified. A high correlation can
coexist with different mean returns or opposite portfolio orientations.

The cached external file ends in December 2024 for the current exercise.
Missing months are excluded from both sides. Each check records the actual
overlap, matched count, timestamp, external file digest, code digest and
portfolio input hashes. If a mapped series is missing, has fewer than 36 pairs
or yields an undefined correlation, generation stops before replacing
[the previous checks](osap_validation.json). The site only attaches the
separate overlap record to matching code, signal and inputs.

## Reproduce the matched-month comparison

Run from Replications after setting `CONVEXPI_REPLICATIONS_CACHE` to the
French files used for the saved site benchmark. Use the same replication
source tree. To repeat the external comparison, retain the corresponding
`~/.convexpi/osap/PredictorLSretWide.csv`. The validator downloads the file
when absent, which may produce a different data vintage.

```bash
export PYTHONPATH=.
site=../platform/web/public/research
python tools/export_comparison.py "$site/replications.json" comparison.stage.json
python tools/validate_against_osap.py
python -m pytest -q
```

Inspect the results before copying the staged panel to `$site/comparison.json`
and the validation file to `$site/osap-checks.json`. Compare file hashes,
dates, returned strategy names and observations. The panel exporter checks
the source digests, original daily or monthly out-of-sample Sharpes, calendar
coverage and common months. It compounds daily strategy returns and passes
monthly observations through unchanged. It rounds decimal returns to 12
places. Live price downloads are excluded. The current release has 16 series
and 718 observations each, January 1967 through October 2026.

Before updating the bundled data, review the date-specific text in the
research library and the independent fixtures in `web/__tests__/comparison.test.tsx`.
Test both downloads together and check that the fixed teaching examples still
use their own April 2026 files. The grader and classroom services are independent
of this comparison.

## Rebuild the individual study pages

Each `/replications/<name>` page documents a fixed calculation. The catalog
can load newer repository results. Study pages preserve the prior benchmark,
identify the rerun by its input hashes and stop at the benchmark's last return.
The website's [study exporter](tools/export_studies.py) makes a separate set
of offline notebooks. The existing Colab notebooks still install the package
and request current data.

From the Replications checkout, install the extras, use the same source
revision and set `CONVEXPI_REPLICATIONS_CACHE` to the matching French files.
The six Yahoo Finance strategies require live downloads. Use an empty output
directory so the previous studies remain available for comparison.

```bash
export PYTHONPATH=.
stage=$(mktemp -d)
python tools/export_studies.py ../platform/web "$stage"
python -m pytest -q
```

1. Review the rerun values, first and last scored dates, input digests and
   code digest in `$stage/study-results.json`. The exporter fails on a
   different cached input or a different score from matching inputs. A live
   download can change even when the strategy history ends on the same date.
2. Execute the staged notebooks in Jupyter with Python 3.10 or later. Every
   executable cell uses the standard library. The optional rebuild example
   in the final Markdown cell uses the package and may need network access.
   Verify every omitted-year score and both subperiods against the website.
3. Move the reviewed notebook files and JSON together into
   `../platform/web/public/research/`, retaining the `notebooks/` subdirectory.
   From the web checkout run `npm test` and the Playwright replication and
   comparison specs against a local production build.

The methodology, paper discussion and article links come from
`platform/web/lib/replication-papers.json`. Rebuild the notebooks when
editing that file. Two historical reference links need special handling.
The site uses [Pontiff and Woodgate](https://doi.org/10.1111/j.1540-6261.2008.01335.x)
and [Sloan](https://www.jstor.org/stable/248290) in place of the links in
the archived input metadata. The scoring source and benchmark stay pinned.

The yearly table stores counts, sums and sums of squares of native returns.
Pool them before calculating sample standard deviation. The bars use the
compounded gross spread for each year. The split-period test excludes the
publication year and final year, which is partial in this release. The later
window gets any extra calendar year. Revisit the partial-year label before
refreshing with complete December data.

## Contributing
We want replications of as many canonical strategies as possible — and **multiple takes** on the
same paper are welcome (replication is a choice; the disagreement is the lesson). Fork, add a module,
and open a PR; CI checks the contract and that your reference result reproduces. See
[CONTRIBUTING.md](CONTRIBUTING.md).

## Refresh the leaderboard

Install with `pip install -e ".[dev]"`. To check existing French files offline, run
`python tools/gen_benchmark.py --audit`. This prints a JSON report and exits nonzero for
missing, corrupt or short inputs. The floor is the prior result for every strategy using
that file. Add `--through YYYY-MM-DD` to require a known last trading day. Monthly inputs
are checked by calendar month. Old CSVs without a sidecar have an unknown download time.

Use a fresh directory for a new release. This leaves any previous cache in place.

```bash
work=$(mktemp -d)
export CONVEXPI_REPLICATIONS_CACHE="$work/inputs"
python -m pytest -q &&
python tools/gen_benchmark.py --scheduled --output "$work/reports" &&
python tools/gen_benchmark.py --audit --scheduled
```

Inspect the resulting sample dates, changed verdicts and costs before copying both
reports into this checkout. The scheduler allows a month for French releases with
four calendar days for non-trading days at month end, and seven days for market
quotes. These are operational minimums. Use an exact `--through` date when known.
A new run must retain the previous strategies, coverage and modeled cost estimates.
Live market runs exclude unfinished UTC days and month-end labels in the future.

The quarterly job uses an empty cache, validates references, rebuilds reports and
appends history from the same results. OSAP checks run separately and can reuse
previous correlations. No wiki is updated by the job. To refresh the site's fallback,
copy the checked `results.json` to `platform/web/public/research/replications.json`
and run the web tests before releasing both changes.

## Reading the evidence

The split starts in January of the publication year and can precede the paper.
Each card gives the return frequency, sample bounds, calculation time in UTC, code
revision, module and SHA-256 of the calculation sources. A dirty revision includes
local changes. Input hashes cover the exact cached decimal French CSV bytes or
the adjusted Yahoo Finance download serialized by pandas as CSV with sorted columns.
Hashes identify the files used. A later download can include historical revisions.
The input dates can span more history than the scored portfolio.

A null cost model means trading costs were omitted. For books with explicit weights,
average one-way turnover is half the sum of absolute weight changes averaged across
rebalances, rounded to three decimals. Multiply by two sides, cost per side in basis
points divided by 10,000 and annual rebalance count. Spread that drag across daily
or monthly observations. This is a simplified estimate and excludes financing and impact.

## Data and licensing

MIT-licensed code. French portfolios are fetched over HTTPS from the Ken French Data
Library and cached locally. Yahoo Finance downloads use yfinance and are reused
within each calculation run. This repository distributes derived results and code.
