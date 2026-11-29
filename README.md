# 1X2 Predictor

FastAPI backend + Jinja2 UI for a time-decayed Dixon-Coles football model.
Probabilities for 1X2, double chance, over/under, BTTS, corners and cards, a value
finder, top-N slips, and walk-forward backtests.

## Run with Docker

The CSV files and seasonal main-league ZIPs from `FOOTBALL-DATA/` are copied into the
image at build time, so the container is self-contained — no extra setup. Compose also
mounts `FOOTBALL-DATA/` read-only over `/app/data`, so results the platform writes into
today's league files are visible without rebuilding the image. `.env` is injected at
runtime only.

```sh
docker compose up --build -d
```

Open <http://localhost:8000>. To watch logs: `docker compose logs -f`.
To stop: `docker compose down`.

Without Compose:

```sh
docker build -t footy-predictor .
docker run -p 8000:8000 footy-predictor
```

### Adding or updating data

The files are treated as current for matches that have been played: the platform writes
results for today's matches into whichever league file they belong to. With Compose,
those updates are already visible in the container at `/app/data`; press **Reload CSVs**
on the home page (or `POST /data/reload`, or restart the container) to re-read them.
Rows without a score are unplayed fixtures and are simply excluded from fitting and
backtests until the result exists — that is normal, not a data insufficiency.

### Main leagues by season

`FOOTBALL-DATA/09-10.zip` through `26-27.zip` hold the standard football-data.co.uk
main-league CSVs (`E0`, `SP1`, `D1`, `I1`, `F1`, ...). The loader reads them directly —
no extraction or extra setup. Each archive supplies a `Season` label (`2009/2010`,
`2010/2011`, ...), while the `Div` code stays stable across seasons. That means one
time-decayed Dixon-Coles fit per league uses cross-season history (default: last four
years) rather than treating every summer as a brand-new team pool. The plain country
CSVs continue to be the smaller leagues; both sources appear in the Data table with a
season count. **Reload CSVs** re-reads only the plain CSVs that the platform updates,
keeping the loaded ZIP history in memory, so it stays fast. Restart the container after
replacing an archive.

A rebuild is only needed when adding/removing source files for a non-Compose run:

```sh
docker compose up --build -d
```

`DATA_DIR` can point the app at another folder of football-data.co.uk CSVs and ZIPs.

## Live fixtures and odds

Add your keys to `.env` (they are passed into the container at runtime, never baked
into the image or shown in the browser):

```
API_FOOTBALL_KEY=...
FOOTBALL_DATA_ORG_KEY=...
SPORT_MONKS_API_TOKEN=...
```

Open `/fixtures`, pick a date and press **Fetch fixtures**. The app pulls that day's
matches from API-Football and maps each one onto the CSV model. Mapping requires both
the **CSV league** (exact name or a documented alias such as `Liga I` → `Superliga` or
`Premier League` → `E0`) and **both team names** to match; country alone is not enough.
Youth and lower-division fixtures are therefore labelled **not in CSV model** and are
not selectable. The page
shows the mapped/other count, preselects mapped rows, and offers **Model-mapped only**
and **Select all visible** filters so hidden rows cannot stay selected.

**Predict selected** fetches the best available bookmaker price for each selected
match and feeds it into the model and the slip generator. API-Football's free plan
allows 100 requests/day: one call for the fixture list plus one per selected match.
Responses are cached (fixtures 15 min, odds 1 hour) and a daily counter stops at 90
calls. Only mapped fixtures are preselected; a run is capped at 50 matches.

The provider's real quota can be lower than the app's internal guard because the key may
be shared with other tools. If API-Football reports that the day is exhausted, the app
records a date-scoped marker and serves cached fixtures/odds rather than showing nothing.
Stale quotes are still aged honestly, so they cannot pass the BET gate, and forced
near-close pulls are skipped instead of reusing a stale price as a closing line.

### Top picks

Open `/top`, choose a date and a maximum of 1–50 matches, then press **Rank matches**.
For every fixture that maps to your CSV data the model picks its strongest goal market
(1/X/2, double chance, over/under or BTTS). Matches are **shortlisted by that model
probability** — so odds are fetched only for the shortlist — and the displayed rows are
then ordered by **edge** against a no-vig market probability. Set **Order by** to
*Probability* for the previous behaviour.

`app/pricing.py` devigs each complete quoted market (1X2, each over/under pair, BTTS)
under multiplicative and Shin's model; double chance is derived from the fair 1X2
probabilities because its outcomes overlap. The table reports:

- **Edge** — model probability minus the *conservative* no-vig probability (the higher
  fair probability across the two devig methods, i.e. the smallest edge).
- **Mkt fair p / Base p** — conservative / multiplicative-only market probabilities.
- **Margin** — the quoted overround on that market; **Book** — who offers the best price.
- **EV** — model probability × raw best price − 1, which still contains bookmaker
  margin, so read edge first.

The **min fair odds** control (default 1.15) stops near-certainties such as over 0.5 at
~1.02 from dominating every match — lower it to 1.01 to include those high-hit-rate,
low-price picks. Corners and cards are left out until historical data for them is added.

### BET / TRACK gate and staking scenarios

An `EDGE` label is not a bet signal: the backtest has no demonstrated edge against closing
prices. `app/betting.py` applies a pre-declared gate, and `/top` shows **BET** or **TRACK**
with the reason for every row:

- conservative edge ≥ **Min edge (pp)**, default **2pp**;
- taken price ≥ **Min price**, default **1.20**;
- quotes no older than one hour (the odds cache TTL);
- one selection per match, so no correlated same-match markets.

TRACK rows are still logged for CLV but excluded from hit rate and ROI on `/picks`.
The **Stake %** column and scenario table are illustrative only: flat 0.25/0.5/1% and
quarter/half Kelly capped at 1%/2% per match. Full Kelly is deliberately not shown, the
bankroll value is never stored, and the page carries set-your-own-limits language. This
is not staking advice.

Odds are cached for an hour, so a re-run costs no extra API calls. The free plan allows
only 10 requests/minute, so the first run with 40–50 matches takes a few minutes while
requests are paced; the page notes this.

Unit tests: `python -m unittest tests/test_pricing.py tests/test_betting.py tests/test_store.py tests/test_evaluation.py`.

Fixture-mapping and seasonal-loading tests need numpy/pandas (use the image):
`python -m unittest tests/test_providers.py tests/test_data_zip.py`. They cover league
aliases, team aliases, exact-league matching, rejection of youth/lower divisions, ZIP
season labels and mixed CSV/ZIP loading.

### Pick log and closing-line value

Every `/top` run writes to SQLite at `storage/picks.sqlite3` (mounted as a volume, never
baked into the image):

- a **pick** snapshot — the exact price, book, model probability and fair probability
  the app saw when the pick was made (immutable);
- a **latest** snapshot from each later `/top` run;
- a **close** snapshot written only by the near-close collector described below;
- a pick row, deduplicated by day + fixture + market, including its BET/TRACK decision and reason.

`/picks` shows the log, decision/reason, settled results, ROI at one unit flat (no commission),
**odds CLV** (close/latest price ÷ taken price − 1) and **no-vig CLV** (taken fair p −
reference fair p). Performance defaults to BET rows; TRACK rows can be included in the CLV
diagnostics with the checkbox. **Refresh results** settles finished picks from fixture lists
already cached for up to seven days with unresolved picks.

`app/evaluation.py` also breaks the log into **league**, **market family** and **taken-price
bucket** strata. Each stratum reports `N`, CLV count, settled count, mean odds/no-vig CLV,
ROI and a deterministic 95% percentile bootstrap interval. A stratum with fewer than **30**
CLV observations, or an interval touching zero, is labelled **inconclusive**. This is the
place to look before claiming an edge in a particular league or market.

A *latest* snapshot is not a closing line: it may be an hour-old cached price from a
`/top` visit hours before kickoff. CLV therefore falls back to it only when no genuine
close was captured. Small settled samples are not evidence of profitability, and push
lines (e.g. exactly 2 goals on O2.0) are recorded as unsettled. No `.env` values are
stored in the database.

Unit tests for the log: `python -m unittest tests/test_store.py`.

### Near-close snapshots

`app/closer.py` is the only writer of `close` snapshots. **Collect near-close prices** on
`/picks` (or `POST /snapshots/collect`) forces a fresh odds fetch — bypassing the one-hour
cache — for BET rows whose kickoff is within 20 minutes before or 10 minutes after now.
It stores the raw quotes, timestamp, book and devigged fair probability, and records one
attempt per fixture/day even on failure, so retries cannot silently spend quota.

Guardrails: at most **10 calls per run** (configurable with `?max_calls=`, hard cap 30),
**30 attempts per day**, and it never exceeds the provider's remaining daily budget. A
stale fixture-list fetch counts against the same run budget. Set `CLOSE_COLLECTOR=1` to
enable an opt-in background thread that runs every 10 minutes; it is off by default.

```sh
# manual pull, e.g. from cron or a scheduled task
curl -X POST http://127.0.0.1:8000/snapshots/collect

# opt-in background collector in docker-compose.yml
environment:
  CLOSE_COLLECTOR: "1"
```

A captured close is still a proxy: kickoff-time prices can be suspended or stale, and a
single book's best price is not a consensus close. Report CLV with `N` and treat small
samples as inconclusive.

Unit tests for the collector: `python -m unittest tests/test_closer.py` (numpy required,
so run inside the image like `tests/test_backtest_ci.py`).

### Backtest uncertainty and locked holdout

The `/backtest` page no longer shows bare point estimates. It reports `N` and 95% percentile
intervals for accuracy, log loss and ROI at the pre-set 5% edge threshold, plus an
odds-weighted yield (each return weighted by the price's implied probability). A ROI interval
that includes zero is labelled **inconclusive**. Calibration is also broken out by closing-price
bucket, comparing model probability, no-vig market probability, hit rate and ROI.

A **Stratified value bets** table splits the selected league by market (1X2 and over/under
2.5, the only markets with CSV odds) and closing-price bucket. It uses one
best-expected-return selection per match at the fixed 5% edge, with `N`, hit rate, ROI,
a 95% bootstrap CI and the same inconclusive rule. Live-pick league strata live on
`/picks`; do not add these groups together as independent confirmations.

The final 30-day window is a **locked holdout**: it is expanded in 30-day steps until it holds
at least 30 matches. Thresholds are fixed in advance and the model/market blend weight is
selected without the holdout, then evaluated on it. For `BRA:Serie A` the honest read is
negative: ROI at 5% edge is −36.6% (95% CI −58.9% to −12.7%) over 137 bets, with 43 holdout
matches — not evidence of betting skill. Closing odds are an optimistic execution benchmark,
and the match-level bootstrap treats adjacent forecasts as independent, so intervals understate
uncertainty from correlated blocks. Multiple thresholds and markets are shown for diagnosis,
not as independent confirmations.

Unit tests for the bootstrap helper (numpy required):

```sh
docker run --rm -v %CD%:/work -w /work footy-predictor:latest \
  python -m unittest tests/test_backtest_ci.py
```

## Playwright smoke tests

With the container running, a browser suite exercises the live UI (navigation, `/top`
ranking/controls/BET-TRACK gate, staking scenarios, pick log/CLV and strata, near-close
collector, CSV reload, backtest confidence intervals/strata and locked holdout, fixture
mapping counts, model-mapped-only filtering/visible selection, odds-backed prediction,
EV calc and manual prediction):

```sh
npx playwright test tests/live_smoke.spec.js --workers=1 --reporter=line
```

Screenshots are written to `artifacts/`. Use `--workers=1` so the API quota and cache
are not hit concurrently.

## Run locally (without Docker)

```sh
pip install -r requirements.txt
# copy FOOTBALL-DATA/*.csv into data/
uvicorn app.main:app --reload    # http://127.0.0.1:8000
```

`DATA_DIR` can point the app at any folder of football-data.co.uk CSVs.

## Using the app

- **Predict:** add match rows (league, home, away), optionally enter bookmaker 1/X/2
  odds, set slip count and market weight (`0` = model only, `1` = odds only), then
  press Predict.
- **Top picks:** `/top` ranks up to 50 matches for a day by each match's best
  goal-market probability, with live odds and EV.
- **Market value finder:** `/match` shows every market with fair odds; enter the
  bookmaker's odds to see expected value (+5% or more is highlighted).
- **Backtest:** pick a league on the home page to see walk-forward accuracy, log
  loss, confidence buckets, market comparison, value-betting ROI and market/price strata.
- **Reload CSVs:** after the platform writes played results, re-read the files without
  an API call or an image rebuild.

The 70% target is only realistic for a handful of high-confidence picks or short
3-5 leg slips — never for 20 legs. High hit-rate markets such as over 0.5 pay very
little, so bet on positive expected value, not hit rate alone.
# betting-gala
