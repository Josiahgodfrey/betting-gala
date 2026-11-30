# 1X2 Predictor

FastAPI backend + Jinja2 UI for a time-decayed Dixon-Coles football model.
Probabilities for 1X2, double chance, over/under, BTTS, corners and cards, a value
finder, top-N slips, and walk-forward backtests.

## Documentation

- **[USER_GUIDE.md](USER_GUIDE.md)** — start here to master the system: every page,
  control, gate, CLV rule, scraper command and troubleshooting step.
- **[SCRAPER.md](SCRAPER.md)** — scraper reference and integration boundary.
- **[IMPROVEMENTS.md](IMPROVEMENTS.md)** — design decisions, audit fixes and validation.
- **[FRONTEND_HANDOFF.md](FRONTEND_HANDOFF.md)** — UI structure and conventions.

## Login (single owner)

The app is private. Every page, form and API route requires signing in, and only one account
exists: the owner's, defined in `.env`. There is no sign-up, registration or password-reset
page, so nobody can create an account through the web.

Create the login once (any machine with Python 3; nothing is sent anywhere):

```sh
python -m app.auth
```

It asks for a username and a password (12+ characters) and prints three lines. Add them to
`.env` and restart (`docker compose up -d`):

```sh
APP_USERNAME=...
APP_PASSWORD_HASH=scrypt:...     # only the scrypt hash is stored, never the password
APP_SECRET_KEY=...               # signs session cookies; keep it stable
```

- Until these are set, the app refuses every login (fails closed).
- Sessions last 24 hours (`SESSION_HOURS` to change). **Sign out** is in the top bar.
- Changing the password (rerun `python -m app.auth`) logs out every existing session.
- 5 failed logins from one address lock it out for 15 minutes.
- Cookies are HttpOnly and SameSite=Lax; cross-site form posts are refused. If you put the app
  behind HTTPS, also set `COOKIE_SECURE=1`.
- `/healthz` (returns `ok`) and the font files are the only public paths; API docs are disabled.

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

## Historical enrichment scraper (soccerdata)

Full reference: [SCRAPER.md](SCRAPER.md).

`soccerdata` is an optional research tool, not a runtime dependency. The web image stays
lean; the scraper has its own dependency file and image. Two sources are supported:

* **ESPN (default)** — match sheets with possession, shots, shots on target, corners,
  cards, fouls, passes, pass completion and saves for the five big European leagues.
  The scraper uses `soccerdata`'s schedule feed and cached HTTP layer, plus a small
  compatibility parser for ESPN's current summary JSON because
  `soccerdata.ESPN.read_matchsheet()` no longer matches that payload.
* **Understat (`--source understat`)** — xG, non-penalty xG, PPDA, deep completions and
  expected points. At the time of writing Understat serves a maintenance page, so this
  source fails cleanly with exit code 2 and caches nothing; retry later when it recovers.

`MatchHistory` is skipped because it is the same football-data.co.uk source we already
bake in, and FBref is left out for now because it needs Selenium/Chrome.

The scraper writes `SCRAPED-DATA/enriched_matches.csv` with one row per match and these
stable keys: `Div, Season, Date, HomeTeam, AwayTeam`. Every row also records `Source`,
`SourceGameId` and `HasData`. Team names are canonicalised against the existing
CSV/ZIP history using `scraper/config/teamname_replacements.json`; unknown names are
kept but counted in the summary. Duplicate matches are collapsed by keeping the row
with the richest feature profile. The app's model, ranking, gate and backtests are
**unchanged**: scraped fields are written separately until a locked holdout evaluation
shows they help.

### Run locally

```sh
python -m pip install -r scraper/requirements.txt
python -m scraper.soccerdata_scraper --source espn --seasons all
```

Useful options:

```sh
python -m scraper.soccerdata_scraper \
  --source espn \
  --seasons 2023/2024 2024/2025 \
  --leagues "ENG-Premier League" "ESP-La Liga" \
  --output SCRAPED-DATA/enriched_matches.csv \
  --cache-dir storage/soccerdata \
  --force-cache
```

`--seasons all` means every season from 2014/15 onward. `2024`, `2024/2025` and `2425`
all mean the 2024/25 season. Raw downloads are cached under `storage/soccerdata`
(ignored by Git and Docker, or `SOCCERDATA_DIR` when set) so repeated runs are cheap;
use `--no-store` to avoid writing raw downloads. No API keys are read or logged.

### Run with Docker

```sh
docker build -f scraper/Dockerfile -t betting-gala-scraper .
docker run --rm \
  -v "$PWD/SCRAPED-DATA:/scraper/SCRAPED-DATA" \
  -v "$PWD/FOOTBALL-DATA:/scraper/FOOTBALL-DATA:ro" \
  -v "$PWD/storage:/scraper/cache" \
  betting-gala-scraper \
  --source espn \
  --seasons all \
  --output /scraper/SCRAPED-DATA/enriched_matches.csv
```

Mounting `FOOTBALL-DATA/` lets the scraper canonicalise against the exact team names
the app uses. The mount is optional; the committed alias file still applies. On Git
Bash for Windows, prefix the `docker run` command with `MSYS_NO_PATHCONV=1` so
`/scraper/...` arguments are not path-converted.

### Tests

```sh
python -m unittest tests/test_soccerdata_scraper.py
```

The tests normalise synthetic ESPN and Understat frames, parse ESPN summary JSON, check
season parsing and deduplication, verify alias merging, and assert that environment
secrets cannot leak into the output.

## Live fixtures and odds

Add your keys to `.env` (they are passed into the container at runtime, never baked
into the image or shown in the browser):

```
API_FOOTBALL_KEY=...          # optional: final-score fill-in + sharp reference
FOOTBALL_DATA_ORG_KEY=...     # not read by the runtime
SPORT_MONKS_API_TOKEN=...     # not read by the runtime
```

Kambi needs no key. If `API_FOOTBALL_KEY` is absent, `/top` still ranks and prices
matches from Kambi; sharp checks simply fail closed, so fresh picks stay **TRACK**.
Never paste a key into chat or a template.

Open `/fixtures`, pick a date and press **Fetch fixtures**. The app pulls that day's
matches from Kambi's public offering feed and maps each one onto the CSV model using
the exact league path and both team names; country alone is not enough. Youth and
lower-division fixtures are therefore labelled **not in CSV model** and are not
selectable. The page shows the mapped/other count, preselects mapped rows, and offers
**Model-mapped only** and **Select all visible** filters so hidden rows cannot stay
selected.

**Predict selected** fetches the bookmaker price for each selected match and feeds it
into the model and the slip generator. Only mapped fixtures are preselected; a run is
capped at 60 matches.

**Fixtures and execution prices: Kambi / Unibet.** Every live price shown and logged by
`/top` and Predict selected comes from Kambi's public offering feed (`app/kambi.py`, the
maintained replacement for the retired `soccerapi` package). It needs no key and has no
daily quota; requests are paced (0.4 s) and cached for 10 minutes. One request per match
returns 1X2, double chance, BTTS, every goal line (0.5–8.5) and every corner line.
`app/providers.py` reads the day's event lists directly from Kambi and attaches the CSV
`Div` from the league path, so `app/odds.py` can use the Kambi event id as-is. Started/in-play
Kambi events are skipped, so a logged price is always pre-match. Prices are a single
book's (Unibet), and Kambi does not currently list Belgium's top flight (`B1`).

**API-Football is optional fill-in, not the primary feed.** With `API_FOOTBALL_KEY` set,
one cached call per day adds final scores/status to Kambi fixtures and supplies two
quota-capped sharp checks: the **sharp check** before any BET and the **near-close pull**
for CLV (both below). The near-close collector deliberately does **not** use Kambi,
because CLV needs a sharp benchmark rather than the execution book. Without the key,
cached payloads are still read from disk and sharp checks fail closed as TRACK; no key
error is shown on `/top`. Odds cached from earlier API-Football calls stay readable
offline, and a Kambi outage degrades to stale-but-labelled cache quotes. At most **30
matches a day can be BET**, so with a key the worst case is 30 sharp checks + 30 closes
= 60 calls a day, inside the 90-call guard. If the provider reports that the day is
exhausted, the app records a date-scoped marker and serves cached data; stale quotes
cannot pass the BET gate and forced near-close pulls are skipped rather than reusing a
stale price as a closing line.

### Top picks

Open `/top`, choose a date and a maximum of 1–60 matches, then press **Rank matches**.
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
- quotes no older than one hour (a freshness gate; Kambi's own cache TTL is 10 minutes);
- one selection per match, so no correlated same-match markets.
- **sharp check:** a row that passes the above against Unibet (the execution price) must
  also clear the same min edge against a sharp reference from API-Football's multi-book
  odds — Pinnacle's no-vig price when Pinnacle quotes the market, otherwise a median-price
  consensus. Missing, stale, or unconfigured references fail closed (TRACK); Kambi is
  never treated as a sharp reference because it is the execution book. If the optional key
  is configured, at most 30 such calls per `/top` run are made, cached for an hour; the
  reason column shows `no sharp reference` or `stale sharp reference` otherwise.
- **daily cap:** at most **30 distinct matches** may be BET per day (counted from the pick
  log, so reloads do not double-count). Further qualifying rows are TRACK with
  `daily BET cap (30) reached`, which keeps every BET within the sharp-check and close budget.

TRACK rows are still logged for CLV but excluded from hit rate and ROI on `/picks`.
The **Stake %** column and scenario table are illustrative only: flat 0.25/0.5/1% and
quarter/half Kelly capped at 1%/2% per match. Full Kelly is deliberately not shown, the
bankroll value is never stored, and the page carries set-your-own-limits language. This
is not staking advice.

Odds are cached for 10 minutes and cost no API-Football quota, so a cold run with 40–50
matches takes under a minute. Matches Kambi does not price yet (lower leagues often open
their main markets close to kickoff) are listed as TRACK with "no price".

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
**odds CLV** (taken price ÷ close/latest price − 1) and **no-vig CLV** (reference fair p −
taken fair p). Both are positive when you beat the close: you took a longer price than the
closing line, and the market moved toward your pick. Performance defaults to BET rows; TRACK rows can be included in the CLV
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
`/picks` (or `POST /snapshots/collect`) forces a fresh API-Football odds fetch — bypassing
the cache — for BET rows whose kickoff is within 20 minutes before or 10 minutes after now.
The stored close is a **sharp reference**, not the best price: Pinnacle's price and no-vig
probability when Pinnacle quotes the market, otherwise a median-price consensus across
books (the `Book` column says which). CLV therefore compares the Unibet price you took
with a sharp close.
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

The suite signs in as the owner, so pass the login at run time (it is never stored in the repo):

```sh
E2E_USERNAME=<your username> E2E_PASSWORD=<your password> \n  npx playwright test tests/live_smoke.spec.js --workers=1 --reporter=line
```

It also checks that signed-out visitors are redirected to the sign-in page, that a wrong
password is refused, and that no sign-up page exists.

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
- **Top picks:** `/top` ranks up to 60 matches for a day by each match's best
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
