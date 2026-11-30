# Master User Guide

This is the complete operating manual for the 1X2 Predictor. It explains **what every
feature does, which button to press, what the numbers mean, and which rules the system
will not let you break**.

Read sections 1–4 once from top to bottom. After that, use the table of contents as a
reference.

> The model is not proven against closing odds. Small samples are inconclusive, and every
> probability shown here is an estimate. Stake only what you can afford to lose.

## Contents

1. [The mental model](#1-the-mental-model)
2. [Start, stop and configure](#2-start-stop-and-configure)
3. [The daily workflow](#3-the-daily-workflow)
4. [Feature guide: every page](#4-feature-guide-every-page)
   - [Predictor (`/`)](#41-predictor-)
   - [Top picks (`/top`)](#42-top-picks-top)
   - [Live fixtures (`/fixtures`)](#43-live-fixtures-fixtures)
   - [Value finder (`/match`)](#44-value-finder-match)
   - [Pick log & CLV (`/picks`)](#45-pick-log--clv-picks)
   - [My bets (`/bets`)](#46-my-bets-bets)
   - [Backtest (from the home page)](#47-backtest-from-the-home-page)
5. [Odds, sharp checks and CLV in depth](#5-odds-sharp-checks-and-clv-in-depth)
6. [Staking scenarios and risk rules](#6-staking-scenarios-and-risk-rules)
7. [Scraper tools](#7-scraper-tools)
8. [Command cheat sheet](#8-command-cheat-sheet)
9. [Troubleshooting](#9-troubleshooting)
10. [Mastery checklist and glossary](#10-mastery-checklist-and-glossary)

---

## 1. The mental model

The system has six distinct jobs. Keeping them separate is the key to using it well.

| Job | Source | What it is used for | What it is **not** used for |
| --- | --- | --- | --- |
| Historical fitting | `FOOTBALL-DATA/*.csv` and `*.zip` | Time-decayed Dixon–Coles model, goal matrix, backtests | Live prices |
| Fixtures and prices | Kambi / Unibet public feed | Today's match list and every price shown in `/top` and `Predict selected`, every logged "taken" price | Sharp-reference or closing-line truth |
| Results fill-in | API-Football (optional) | Adds final scores/status to Kambi fixtures when its key is configured | Execution prices |
| Sharp check | API-Football multi-book odds (optional, Pinnacle first, consensus fallback) | Second BET condition before a pick is labelled BET | Betting execution |
| Closing-line reference | Forced near-close API-Football pull (optional) | CLV benchmark when configured | Bet settlement |
| Your own record | `my_bets` in SQLite | What you actually placed, your price, your stake, P/L | Changing the system's pick log |

```text
FOOTBALL-DATA/ ──> model (per league, last ~4 years) ──> probabilities
                                                        |
Kambi fixtures ──> team/league mapping ──────────────────+
                                                        |
Kambi / Unibet ──> live prices ──> devig + edge ──> BET / TRACK gate
                                                        |
       optional API-Football scores + sharp odds ───────+
                                                        |
                     SQLite: pick log + snapshots + my_bets
```

Three rules explain most of the design:

1. **A probability is not a bet.** BET requires price, edge, freshness, one pick per
   match, daily caps, and a sharp-reference check.
2. **A latest price is not a closing line.** Only the near-close collector writes a
   genuine `close` snapshot.
3. **Nothing stored is hindsight-proof unless it is locked.** Settled picks in
   **My bets** cannot be edited or removed.

---

## 2. Start, stop and configure

### 2.1 Docker (recommended)

```sh
docker compose up --build -d
```

Open <http://localhost:8000>.

```sh
docker compose logs -f          # follow logs
docker compose down             # stop and remove the container
docker compose up --build -d    # rebuild after changing source or data files
```

The first request that fits many leagues can take roughly **17–24 seconds** on a cold
container. Warm it up before a live session if speed matters:

```sh
curl -s -o /dev/null -w 'warmup status=%{http_code} time=%{time_total}s\n' \
  'http://127.0.0.1:8000/top?date=2026-11-29&max_n=5' --max-time 180
```

Without Compose:

```sh
docker build -t footy-predictor .
docker run -p 8000:8000 footy-predictor
```

### 2.2 What is baked in and what is mounted

`docker-compose.yml` provides:

| Mount | Container path | Purpose |
| --- | --- | --- |
| `./FOOTBALL-DATA` | `/app/data` (read-only) | Lets the app see results the platform writes into today's CSV/ZIP files without a rebuild. |
| `./cache` | `/app/cache` | API-Football payloads, Kambi payloads, fixture↔event map, daily call counter and limit marker. |
| `./storage` | `/app/storage` | SQLite pick log (`picks.sqlite3`) and scraper caches when you point them there. |

The same CSV/ZIP files are also copied into the image at build time, so the container is
self-contained. `.env` is injected by Compose at runtime; it is never baked into the
image and never rendered in the UI, logs, database or scraper output.

### 2.3 Environment variables

Only names are shown here. Put real values in `.env`, never in documentation or chat.

| Variable | Default | Used by | Meaning |
| --- | --- | --- | --- |
| `API_FOOTBALL_KEY` | none | App | Optional fill-in for final scores/status and sharp multi-book quotes. Kambi supplies fixtures and execution prices without a key. Without this key, cached fill-in data is used where possible and fresh picks stay TRACK because the sharp check fails closed. |
| `CACHE_DIR` | `/app/cache` in Docker | App | Kambi cache and optional API-Football fill-in cache directory. |
| `KAMBI_CACHE_DIR` | `CACHE_DIR` | App + Kambi scraper | Kambi cache override. Point app and scraper at the same directory so `--force` refreshes what `/top` reads. |
| `STORE_DIR` | `/app/storage` | App | Directory for `picks.sqlite3`. |
| `DATA_DIR` | `/app/data` in Docker | App | Alternate football-data.co.uk CSV/ZIP folder. |
| `CLOSE_COLLECTOR` | off | App | Set to `1`, `true` or `yes` to start the optional background near-close thread (every 10 minutes). |
| `SOCCERDATA_DIR` | `storage/soccerdata` locally, `/scraper/cache/soccerdata` in scraper image | Scraper | Raw historical-scraper cache. |
| `FOOTBALL_DATA_ORG_KEY`, `SPORT_MONKS_API_TOKEN` | none | None currently | Listed in the README `.env` template; the current runtime and scrapers do not read them. |

### 2.4 Data files and reload behaviour

- `FOOTBALL-DATA/*.zip` (`09-10.zip` … `26-27.zip`) = main leagues with stable `Div`
  codes and season labels. The loader reads the ZIPs directly and keeps that history in
  memory.
- `FOOTBALL-DATA/*.csv` = smaller leagues and the current files the platform updates.
- Rows without a score are unplayed fixtures and are excluded from fitting and
  backtests. That is normal.
- **Reload CSVs** on the home page re-reads only the plain CSV files; it keeps the ZIP
  history loaded, so it is fast. Restart/rebuild after adding, removing or replacing an
  archive.

---

## 3. The daily workflow

This is the loop to follow when you want to use the system seriously.

1. **Refresh data.** After results are written, open **Predictor** and press
   **Reload CSVs**. Confirm the played-row count increased.
2. **Get the day's candidates.** Choose one:
   - **Top picks → date → Rank matches** for the automated best-market shortlist; or
   - **Live fixtures → date → Fetch fixtures → Predict selected** when you want to
     choose fixtures yourself.
3. **Read the gate, not just the edge.** Look at **Decision** and **Reason** on
   `/top`. `TRACK` rows are diagnostics, not approved bets.
4. **Check the value finder if you want another market.** Open **markets →** on a row,
   or use **Value finder** directly. This does not log a pick and does not apply the BET
   gate.
5. **Record reality.** Open **My bets** for the day, tick the picks you actually
   placed, enter **Your price** when it differs from the logged price, set **Stake** in
   units, and press **Save my bets**. Do this before results settle.
6. **Collect a genuine close when appropriate.** Before kickoff, use
   **Pick log & CLV → Collect near-close prices**. This is capped and only acts within
   20 minutes before or 10 minutes after kickoff.
7. **Evaluate slowly.** Use **Refresh results** on `/picks`, then read the stratified
   CLV table. Do not call a league or market "working" until `N ≥ 30` and the 95%
   interval excludes zero.

---

## 4. Feature guide: every page

The navigation bar has six entries: **Predictor**, **Top picks**, **Live fixtures**,
**Value finder**, **Pick log & CLV**, **My bets**.

### 4.1 Predictor (`/`)

**Purpose:** manual predictions, slip generation, data reload and backtest launch.

#### Match inputs

| Control | Default / limits | What it does |
| --- | --- | --- |
| League | first available | Selects the fitted league model. The catalog is built from your CSV/ZIP history. |
| Home, Away | — | Must be known teams in that league and must differ. |
| `1`, `X`, `2` odds | blank | Optional decimal odds. If supplied, all three must be `> 1.0`. |
| **Slips** | `10`, clamped `1–200` | Number of best full-slip combinations to generate from the selected matches. |
| **Market weight** | `0.5`, clamped `0–1` | `0` = model only, `1` = market odds only; applies only to rows where you entered 1/X/2 odds. Intermediate values use a log-linear blend. |
| **+ Add match** | — | Adds another input row. |
| **Predict** | — | Runs the model and renders predictions and slips. |

Useful reading of the output:

- **Pick / confidence** — highest-probability 1X2 outcome and its probability.
- **Model p** — Dixon–Coles probability without market odds.
- **Expected goals** — the fitted home/away goal expectations for the matchup.
- **Top N slips** — the *N* highest joint-probability 1/X/2 combinations. `1 = home`,
  `X = draw`, `2 = away`; order matches the input rows. A slip with three legs is not
  likely just because each leg is likely: probabilities multiply.

#### Data table

Shows league, country, match count, season count, last match date, staleness, odds
coverage and whether corners/cards data is usable. Press **Reload CSVs** after the
platform updates results. No API call is made.

#### Backtest

Pick a league and press **Run walk-forward backtest (6 months, locked holdout)**. See
[section 4.7](#47-backtest-from-the-home-page).

---

### 4.2 Top picks (`/top`)

**Purpose:** the main decision screen. It shortlists one market per match, prices it,
applies the BET/TRACK gate, logs the result, and shows stake scenarios.

#### Controls

| Control in UI | Query parameter | Default | Clamp | Meaning |
| --- | --- | --- | --- | --- |
| Date | `date` | today | `YYYY-MM-DD` | Match day from the Kambi fixture feed. |
| Matches (max 60) | `max_n` | `40` | `1–60` | Shortlist size after sorting by model probability. |
| Min fair odds | `min_fair` | `1.15` | `1.01–3.0` | Ignores markets whose model fair odds are below this when choosing each match's best option. Stops `Over 0.5` near `1.02` from dominating every match. |
| Min edge (pp) | `min_edge_pp` | `2.0` | `-50–50` | Required conservative edge in **percentage points**. The form posts this name; the value is converted to a fraction internally. |
| Min price | `min_price` | `1.20` | `1.01–5.0` | Minimum accepted decimal price for BET. |
| Bankroll | `bankroll` | `1000` | `100–1,000,000` | Used only to convert scenario percentages into a sample currency amount. Never stored. |
| Order by | `rank_by` | `edge` | `edge` / `probability` | Sort the displayed rows by conservative edge or by model probability. |
| **Rank matches** | — | — | — | Runs the shortlist, gate and logging. |

For scripts, the raw URL parameter `min_edge` still accepts a **fraction**:
`/top?min_edge=0.02` means 2pp. The UI field uses `min_edge_pp=2`. Do not pass
`min_edge=2` expecting 2pp — that is 200pp and is clamped to 50pp.

#### How the list is built

1. Fetch the day's fixtures from Kambi (cached 10 minutes; optional API-Football fill-in for scores).
2. Keep only fixtures that map to a CSV league **and** both CSV team names.
3. Fit/return each league's goal model and calculate all goal-market probabilities.
4. For each match, keep markets whose model fair odds are `≥ min_fair`, then choose the
   single market with the highest model probability.
5. Sort all candidates by that probability (then kickoff time) and take the first
   `max_n`. The page shows `N eligible · odds fetched only for M`.
6. Ask Kambi for that match's prices. Best price per market is selected; the book is
   Unibet. Started events and unreachable feeds fall back to disk-only cached quotes.
7. Devig the complete quoted market with multiplicative and Shin methods. **Mkt fair p**
   is the *higher* fair probability across methods — the conservative (smallest-edge)
   estimate. **Base p** is multiplicative only.
8. Compute `Edge = model p − conservative fair p` and `EV = model p × best price − 1`.
9. Apply the gate below. Write `pick`, `latest`, and a pick-log row for every priced
   row, then display the table.

#### Table columns

| Column | Meaning |
| --- | --- |
| `#`, Time, League, Match | Rank and fixture identity. |
| Best option | The one selected market and its internal key (`1`, `1X`, `O2.5`, `BTTS`, …). |
| Probability | Model probability for that market. |
| Model fair | `1 / model probability`. |
| Best odds | Best Kambi/Unibet decimal price seen for that market. |
| EV | Raw expected value including bookmaker margin. Read **Edge** first. |
| Edge | Conservative no-vig edge in percentage points. |
| Mkt fair p / Base p | Conservative / multiplicative market probabilities after devigging. |
| Book / Margin | Book offering the best price / quoted overround on that market. |
| Decision | `BET` or `TRACK`. |
| Reason | Short gate explanation, e.g. `price < 1.2`, `stale quotes`, `Pinnacle edge 3.1pp`. |
| Stake % | Display-only quarter-Kelly percentage, capped at 1%, for BET rows. |
| markets → | Opens the value finder for the same match. |

Corners and cards are **not** ranked here. They can be inspected in the value finder,
but historical validation has not yet earned them a place in `/top`.

#### The BET gate (all must pass)

| # | Condition | Default |
| --- | --- | --- |
| 1 | A usable price exists | Kambi/Unibet or disk-only legacy cache |
| 2 | Price ≥ **Min price** | `1.20` |
| 3 | Conservative edge ≥ **Min edge** | `2pp` |
| 4 | Quote age ≤ 1 hour | Kambi cache TTL is 10 minutes; this is a freshness gate |
| 5 | One selection per match | A failed earlier market does not consume the slot |
| 6 | Daily BET cap | 30 distinct matches per day, counted from the pick log |
| 7 | Sharp check | Pinnacle/consensus no-vig edge ≥ the same min edge, reference ≤ 1 hour old |

When the optional API-Football key is configured, at most **30 sharp odds calls** are
spent per `/top` run. Missing, stale, or unconfigured sharp references fail closed with
`no sharp reference` or `stale sharp reference`; Kambi is never used as the sharp
benchmark because it is the execution book. TRACK rows are still logged for CLV but
excluded from hit rate and ROI.

#### Staking scenarios

Five illustrative rows are shown for the current BET list:

- Flat `0.25%`, `0.5%`, `1%`
- Quarter Kelly, capped `1%` per match
- Half Kelly, capped `2%` per match

Full Kelly is deliberately not shown. The bankroll box only scales the sample numbers.
See [section 6](#6-staking-scenarios-and-risk-rules).

---

### 4.3 Live fixtures (`/fixtures`)

**Purpose:** fetch a day's fixtures and choose which mapped matches to predict manually.

#### Controls

| Control | Meaning |
| --- | --- |
| Date + **Fetch fixtures** | Loads that day's Kambi fixture list. Fresh lists are cached for 10 minutes. |
| Filter league | Client-side dropdown; hides non-matching rows and unchecks hidden boxes. |
| **Model-mapped only** | Hides unmapped rows and unchecks them. |
| **Select all visible** | Ticks every selectable row currently shown. |
| **Slips** | `1–200`, default `10`. |
| **Market weight** | `0–1`, default `0.5`, same meaning as on the home page. |
| **Predict selected** | Predicts up to the first 60 selected fixtures. |

Fixture lists are **not** an odds quota problem: Kambi needs no key or daily quota.
Prices for selected rows come from Kambi, not API-Football odds.

#### Mapping legend

A fixture is selectable only when **all** of these hold:

- the API country/league resolves to a CSV `Div` through the exact name or a documented
  alias (`Premier League` → `E0`, `Liga I` → `ROU:Superliga`, …);
- both team names fuzzy-match that league's CSV teams with a reliable score;
- the two matched teams are not the same team.

Rows labelled **not in CSV model** are greyed out and disabled. This is what stops
youth or lower-division fixtures from being attached to a top-flight model.

After **Predict selected**, you land back on the Predictor page with rows filled in,
including live 1/X/2 prices where Kambi offers them. Missing prices leave the odds boxes
blank; the model still produces a prediction.

---

### 4.4 Value finder (`/match`)

**Purpose:** inspect every model market for one match and compare it with odds *you*
enter.

1. Choose **League**, **Home**, **Away**.
2. Press **Show markets**.
3. Enter your bookmaker's decimal odds in **Your odds**.
4. Press **Calculate EV**.

| Column | Meaning |
| --- | --- |
| Market | Label and internal key. |
| Model | Model probability. |
| Fair odds | `1 / model probability`. |
| Your odds | Decimal price you enter. |
| EV | `model probability × your odds − 1`. Green at `≥ +5%`. Blank when no odds entered. |

Available groups:

- **Result** — `1`, `X`, `2`
- **Double chance** — `1X`, `X2`, `12`
- **Goals** — over/under `0.5`, `1.5`, `2.5`, `3.5`
- **BTTS** — `BTTS`, `NBTTS`
- **Corners / Cards** — shown only when that league has at least 300 usable historical
  rows and both teams are known to that count model; line labels use the expected total.

This page is a calculator. It does **not** apply the BET gate, does not check quote age,
does not log a pick, and does not know which bookmaker's price is sharp. Use the line
your bookmaker actually offers when the displayed line differs.

---

### 4.5 Pick log & CLV (`/picks`)

**Purpose:** audit everything `/top` recorded, settle results, collect closes, and read
stratified diagnostics. This page makes no API calls just by loading.

#### Actions

| Button | What it happens |
| --- | --- |
| **Refresh results** | Re-reads Kambi fixture lists for up to the last seven days that still have unsettled picks. If `API_FOOTBALL_KEY` is configured, one cached fill-in call per day can add final scores; otherwise only scores already in Kambi/cached payloads settle rows. |
| **Collect near-close prices** | Forces fresh API-Football odds for BET rows within 20 minutes before or 10 minutes after kickoff, but only when the optional key is configured. Without it, no fake close is written and picks stay TRACK. At most 10 calls per run (URL `?max_calls=`, hard cap 30), 30 attempts per day, and never more than the provider's remaining budget. One attempt per fixture/day is recorded even on failure. |
| **Include TRACK rows in CLV diagnostics** + **Apply** | Adds TRACK rows to the stratified CLV tables. The top **Performance** table always shows both BET only and BET + TRACK; BET only is the default. |

#### Performance table

Columns: **N settled**, **Hit rate**, **ROI (1u flat)**, **Odds CLV**, **No-vig CLV**,
**Beat close**. ROI assumes one unit per BET at the recorded price and no commission.
`N < 30` is flagged as a small sample.

#### Stratified CLV

Three tables break the log down by **league**, **market family** and **taken-price
bucket**. Each row shows `N`, CLV count, settled count, mean odds/no-vig CLV, a 95%
percentile bootstrap interval, ROI and a verdict.

Verdict rules:

- `N < 30` CLV observations → **inconclusive (N<30)**
- interval includes zero → **inconclusive (CI includes 0)**
- interval entirely above/below zero → **positive/negative (CI excludes 0)**

These three views are diagnostics, not three independent confirmations of the same
effect.

#### Logged picks table

| Column group | Meaning |
| --- | --- |
| Date, League, Match, Market | Pick identity. |
| Taken price, Book | Exact price and book seen when `/top` ran. Immutable. |
| Model p, Fair p, Edge | Model probability, conservative fair probability and their difference. |
| Status, Result | `open`/`settled`, then `Won`/`Lost`; push lines stay unsettled. |
| Decision, Reason | BET/TRACK and gate explanation. |
| Ref price, Ref phase | `close` when a collector snapshot exists, otherwise `latest`. |
| Odds CLV, No-vig CLV | See [section 5.3](#53-clv-formulas-and-snapshot-phases). |

A `latest` badge is a warning: it is a fallback, not a genuine closing line.

---

### 4.6 My bets (`/bets`)

**Purpose:** the honest record of what *you* placed, separate from the system's picks.

#### Using the page

1. Use **← previous day**, **Day → Show day**, or **→ next day** to navigate.
2. In the table, tick **Bet** for each logged pick you really placed.
3. Enter **Your price** only when it differs from the logged price. Blank means "use the
   logged price".
4. Enter **Stake** in units (default `1`, accepted `0.01–1000`).
5. Press **Save my bets**.

Saving replaces the placed set for that day: added, updated and removed counts are
reported. Unticking an open pick removes it.

#### Locking

A settled pick is **locked**. Its checkbox, price and stake are disabled and cannot be
added, removed or edited. If a settled row is still selected or submitted, the save
message reports `N settled pick(s) left unchanged`. This is deliberate: results cannot
be chosen in hindsight.

#### Columns and summaries

- **Logged price** — what `/top` saw, with book.
- **Your price** — what you actually got.
- **Edge** — the system's logged conservative edge.
- **CLV (your price)** — `your price / reference price − 1` using the same close/latest
  reference as the pick log.
- **P/L** — `stake × (price − 1)` on a win, `−stake` on a loss, blank while open.

The **Day result** card shows placed, open, TRACK, wins/settled, P/L in units and
stake-weighted ROI. **You vs the system** compares your stake-weighted record with the
system's BET rows at one unit flat. **All my bets by day** gives the full history.

If you place TRACK rows, the page tells you so: your record is no longer a clean test of
the BET gate. Fewer than 30 settled bets is too few to judge either line.

---

### 4.7 Backtest (from the home page)

**Purpose:** check whether a league's probabilities and fixed value thresholds would
have worked historically, with uncertainty shown.

After choosing a league and running the backtest, read:

- **Accuracy, log loss, skill** with 95% match-level bootstrap intervals (`2000` draws,
  seed `42`), plus `N`.
- **Value-betting ROI at the fixed 5% edge threshold**, with a 95% interval. An interval
  that includes zero is labelled **inconclusive**.
- **Odds-weighted yield** — each return weighted by the price's implied probability.
- **Calibration by closing-price bucket** — model probability vs no-vig market
  probability vs realised hit rate and ROI.
- **Market comparison** — model only, market only and blends, with the blend weight fit
  without touching the final holdout.
- **Stratified value bets** — one best-expected-return pick per match, split by market
  (1X2 and over/under 2.5, the only markets with CSV odds) and closing-price bucket,
  with `N`, hit rate, ROI, 95% CI and the same inconclusive rule.
- **Locked holdout** — the final chronological window, expanded in 30-day steps until it
  contains at least 30 matches. Thresholds are fixed in advance and the blend weight is
  chosen on earlier data only.

Closing odds are an optimistic execution benchmark, and the match-level bootstrap treats
adjacent forecasts as independent, so intervals can understate uncertainty from
correlated blocks. Multiple thresholds and markets are diagnostic views, not independent
proofs.

---

## 5. Odds, sharp checks and CLV in depth

### 5.1 Price source roles

| Question | Source | Notes |
| --- | --- | --- |
| Which matches play today? | Kambi / Unibet | League listViews cached for 10 minutes; no key or daily quota. |
| Who won? | Kambi state, optionally enriched by API-Football | Final scores settle picks; the optional key adds scores Kambi does not expose. |
| What price can I actually see/take? | Kambi / Unibet | No key, no daily quota. 10-minute cache, 0.4s pacing. |
| Is the edge real against a sharp book? | API-Football odds (optional) | Pinnacle no-vig when quoted; median-price consensus otherwise. Cached 1 hour. |
| Did the price move favourably? | Forced near-close API-Football pull (optional) | Sharp `close` snapshot, not the Unibet execution price. |

No API-Football odds request is made for execution prices, and no key error is shown on
`/top`. Odds cached before the Kambi switch are still read from disk only so old picks
keep their prices and a Kambi outage degrades gracefully.

### 5.2 Kambi details

- Client: `app/kambi.py`; endpoint host `eu1.offering-api.kambicdn.com`; operator `ub`.
- Leagues are keyed by CSV `Div` → Kambi `country/league` path.
- Markets are parsed by **criterion id**, not English label, and by Kambi **outcome
  type**, not position: `OT_ONE/X/TWO`, `OT_ONE_OR_CROSS…`, `OT_YES/NO`,
  `OT_OVER/UNDER`. Lines come from the outcome's real `line / 1000`.
- One event response gives 1X2, double chance, BTTS, all goal lines `0.5–8.5`, and all
  corner lines. Corner prices are logged by the scraper but excluded from `/top`.
- Suspended offers/outcomes are dropped. `STARTED` events are treated as unavailable so
  in-play prices cannot be logged as pre-match picks.
- Fixture↔event mapping is remembered in `cache/kambi_fxmap_<fixture>.json`.
- Coverage changes with the season. At the last audit, 29 of 38 modelled leagues listed
  events; `B1` (Belgium) is not offered. Smaller leagues often open only Correct Score
  until close to kickoff, so their main markets remain `no price` → TRACK.

### 5.3 CLV formulas and snapshot phases

Three snapshot phases are stored in SQLite:

| Phase | Written by | Behaviour |
| --- | --- | --- |
| `pick` | Every `/top` run | Immutable exact price, book, model p, fair p and quotes when the pick was made. |
| `latest` | Every `/top` run | Overwritten each time; a convenience reference only. |
| `close` | Only `app/closer.py` | Written once from a forced fresh near-kickoff sharp pull. |

CLV is computed against `close` when available, otherwise `latest`:

```text
odds_clv  = taken_price / reference_price − 1
novig_clv = reference_fair_p − taken_fair_p
```

Positive means you beat the reference: you took a longer price, and/or the sharp no-vig
probability for your side is higher at the reference than when you took it. On **My
bets**, `taken_price` is replaced by **Your price** for the odds-CLV column.

The sharp reference is Pinnacle's complete market when Pinnacle quotes it; otherwise the
median price per outcome across quoted books, devigged as one market. If no complete
market exists, no close is written — the system does not invent one.

---

## 6. Staking scenarios and risk rules

The system does not tell you how much to bet. It shows scenarios so you can see the
shape of a staking plan and its total exposure.

| Scenario | Per bet | Cap |
| --- | --- | --- |
| Flat | `0.25%`, `0.5%`, `1%` of bankroll | None beyond the bankroll you entered |
| Quarter Kelly | `0.25 × Kelly`, computed from displayed model probability | `1%` per match |
| Half Kelly | `0.5 × Kelly`, computed from displayed model probability | `2%` per match |

Rules:

- Full Kelly is deliberately not shown.
- The **Stake %** column is quarter Kelly capped at 1%, display only.
- The bankroll number is never stored, sent or inferred.
- Fractional Kelly assumes the displayed probabilities are correct. They are estimates
  and are not proven to beat closing odds, so the caps exist.
- Only one selection per match is allowed, so "max / match" equals the per-bet stake.
- Treat short-priced near-certainties carefully; high hit rate is not positive value.

---

## 7. Scraper tools

Full reference: [SCRAPER.md](SCRAPER.md). Both tools are research tools; neither writes
to the app's model, gate, pick log or UI.

### 7.1 Kambi odds scraper

```sh
python -m scraper.kambi_odds                              # all mapped leagues
python -m scraper.kambi_odds --leagues E0 "BRA:Serie A"   # selected leagues
python -m scraper.kambi_odds --check-paths                # events per league path
python -m scraper.kambi_odds --leagues E0 --force         # bypass the 10-minute cache
```

Output: `SCRAPED-DATA/kambi_odds.csv`, one row per match × market:

```text
captured_at, Div, kambi_path, event_id, start, state, home, away,
HomeTeam, AwayTeam, market_key, price, book
```

The scraper and app share `cache/` (or `KAMBI_CACHE_DIR`), so `--force` refreshes what
`/top` will subsequently read. Use `MSYS_NO_PATHCONV=1` for Docker POSIX arguments in
Git Bash on Windows.

### 7.2 Historical enrichment scraper

```sh
python -m pip install -r scraper/requirements.txt
python -m scraper.soccerdata_scraper --source espn --seasons all
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--source` | `espn` | `espn` or `understat`. |
| `--leagues` | big five | One or more `soccerdata` league keys. |
| `--seasons` | `all` | `all` = 2014/15 onward; `2024`, `2024/2025`, `2425` also work. |
| `--output` | `SCRAPED-DATA/enriched_matches.csv` | Destination CSV. |
| `--cache-dir` | `storage/soccerdata` locally | Raw download cache. |
| `--baseline-dir` | `FOOTBALL-DATA` | Read-only canonical team-name source. |
| `--force-cache` | off | Reuse cached data even for the current season. |
| `--no-store` | off | Do not persist raw downloads. |

ESPN provides possession, shots, corners, cards, fouls, passes and saves. Understat
provides xG, non-penalty xG, PPDA, deep completions and expected points, but is currently
blocked by a maintenance page; the scraper exits `2` and caches nothing.

Validation boundary: keep the output in `SCRAPED-DATA/`. Do not copy it into
`FOOTBALL-DATA/`. A field must win a locked-holdout evaluation with fixed thresholds and
a 95% interval before it enters the model. Until then, corners and cards stay out of
`/top`.

---

## 8. Command cheat sheet

### Start and warm up

```sh
docker compose up --build -d
curl -s -o /dev/null -w 'warmup status=%{http_code} time=%{time_total}s\n' \
  'http://127.0.0.1:8000/top?date=2026-11-29&max_n=5' --max-time 180
```

### Routes

| Route | Method | Purpose / key parameters |
| --- | --- | --- |
| `/` | GET | Predictor home. |
| `/data/reload` | POST | Re-read mutable CSVs. |
| `/predict` | POST | `league`, `home`, `away`, `oh`, `od`, `oa`, `n_slips`, `w`. |
| `/backtest` | GET | `?league=<Div>`. |
| `/fixtures` | GET | `?date=YYYY-MM-DD`. |
| `/fixtures/predict` | POST | `date`, `fid[]` (max 60), `n_slips`, `w`. |
| `/top` | GET | `date`, `max_n`, `min_fair`, `min_edge_pp` (UI) or `min_edge` (fraction), `min_price`, `bankroll`, `rank_by`. |
| `/match` | GET | `league`, `home`, `away`, `o_<key>` odds inputs. |
| `/picks` | GET | `?include_track=1` optionally. |
| `/picks/refresh` | POST | Settle unresolved picks. |
| `/snapshots/collect` | POST | `?max_calls=10` and `?retry=true` optional; hard cap 30. |
| `/bets` | GET / POST | View/save your placed bets; `?date=YYYY-MM-DD`. |

### Useful curl calls

```sh
curl -s 'http://127.0.0.1:8000/top?date=2026-11-29&max_n=5&min_edge_pp=2'
curl -s 'http://127.0.0.1:8000/picks'
curl -s -X POST 'http://127.0.0.1:8000/picks/refresh'
curl -s -X POST 'http://127.0.0.1:8000/snapshots/collect?max_calls=10'
curl -s 'http://127.0.0.1:8000/bets?date=2026-11-29'
```

### Tests

From the host (stdlib-only suites):

```sh
python -m unittest tests/test_betting.py tests/test_pricing.py \
  tests/test_store.py tests/test_evaluation.py tests/test_odds.py \
  tests/test_kambi.py tests/test_sharp.py tests/test_soccerdata_scraper.py
```

Inside the image (numpy/pandas suites and the full discovery run). The tests and scraper
are not baked into the slim web image, so copy them in for a full check:

```sh
MSYS_NO_PATHCONV=1 docker exec footy-predictor rm -rf /app/tests /app/scraper
docker cp tests/. footy-predictor:/app/tests/
docker cp scraper/. footy-predictor:/app/scraper/
MSYS_NO_PATHCONV=1 docker exec footy-predictor \
  python -m unittest discover -s tests -p 'test_*.py'
```

Live browser smoke suite (container must be running):

```sh
npx --no-install playwright test tests/live_smoke.spec.js --workers=1 --reporter=line
```

Use one worker so the API quota and cache are not hit concurrently. Screenshots land in
`artifacts/`.

---

## 9. Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| `/top` takes 17–24s on first visit | Cold fit across 38 leagues | Warm up with the curl command in section 8; later visits are fast. |
| No fixtures for the date | Wrong date or Kambi feed temporarily empty | Check the date; inspect `docker compose logs -f`; try another date. API-Football is optional fill-in, not required for the list. |
| Many fixtures greyed out | League/team mapping failed | Expected for youth/lower divisions. Only mapped rows are selectable; check the mapping legend. |
| `no price` / TRACK everywhere in a small league | Kambi opens main markets close to kickoff, or `B1` is not offered | Try nearer kickoff; inspect with `python -m scraper.kambi_odds --leagues <Div>`. |
| `stale quotes` reason | Cached price older than 1 hour | Re-run after a fresh Kambi fetch; do not override the gate. |
| `no sharp reference` / `stale sharp reference` | Optional API-Football key not configured, odds unavailable, daily limit active, or cached odds old | Row stays TRACK. Add the key in production to enable sharp checks; cached sharp quotes cannot pass the gate if old. |
| `Sharp-reference key is not configured` banner | `API_FOOTBALL_KEY` absent from the production container | Expected with a Kambi-only deployment. Ranking and prices still work; all fresh picks stay TRACK until a sharp key is injected. |
| `API-Football daily limit reached` message | Optional provider quota exhausted (possibly shared key) | The app marks today as limited and serves cached fill-in data. Forced closes are skipped, not faked. |
| Kambi outage but old prices still shown | Disk-only legacy cache fallback | Age is still shown and the 1-hour gate still applies. No API-Football odds quota is spent. |
| Started match has prices | In-play event state | `STARTED` is treated as unavailable; fallback cache is used if present. |
| `daily BET cap (30) reached` | 30 distinct BET fixtures already logged that day | Further qualifiers remain TRACK. This is intentional and survives page reloads. |
| `sharp check cap reached` | 30 sharp calls already spent in this `/top` run | Re-run later or accept TRACK; the cap protects the quota. |
| Close pull says `budget exhausted` | 30 attempts already recorded today, or provider remaining is zero | Wait for tomorrow; `?retry=true` cannot exceed the daily cap. |
| My bets row says `locked` | Pick settled | Nothing to fix. This protects against hindsight editing. |
| Empty scraper output on Git Bash Docker run | POSIX path converted by Git Bash | Use `MSYS_NO_PATHCONV=1` and absolute Windows-style volume sources. |
| Understat exits `2` | Upstream maintenance/access block | Retry later or use `--source espn`; nothing bad was cached. |
| Unmapped scraped teams | Source spelling not in alias map | Add the variant under the canonical name in `scraper/config/teamname_replacements.json` and rerun. |

---

## 10. Mastery checklist and glossary

### Daily mastery checklist

- [ ] Results written? Press **Reload CSVs**.
- [ ] Chose the right date and shortlist size (`≤ 60`)?
- [ ] Read **Reason**, not just **Decision**?
- [ ] Confirm price `≥ 1.20` and quotes fresh?
- [ ] Confirm sharp check passed (reason shows a Pinnacle/consensus edge)?
- [ ] Only one selection per match?
- [ ] Recorded what you actually placed in **My bets**, with your real price and stake?
- [ ] Collected a genuine close near kickoff when possible?
- [ ] Reading CLV with `N` and the 95% interval, not a point estimate?
- [ ] Refused to treat `N < 30` or an interval including zero as evidence?

### Glossary

| Term | Meaning |
| --- | --- |
| **Dixon–Coles** | Poisson score model with a low-score correction, fitted per league with time decay. |
| **Goal matrix** | Probability distribution over home and away scores; all goal markets are derived from it. |
| **Market weight** | Blend between model probability and implied 1X2 market probability (`0` = model, `1` = market). |
| **Devig** | Remove the bookmaker's margin so probabilities sum to 1. |
| **Multiplicative / Shin** | Two devig assumptions used to bracket small edges. |
| **Conservative fair p** | Higher fair probability across methods, giving the smaller edge. |
| **Edge** | Model probability minus conservative fair probability. |
| **EV** | Model probability × raw price − 1; still contains margin. |
| **Sharp reference** | Pinnacle no-vig price, or median-price consensus when Pinnacle is absent. |
| **BET / TRACK** | Passed/failed the pre-declared gate. TRACK rows are diagnostics only. |
| **Pick / latest / close** | Immutable taken snapshot / overwritten convenience snapshot / genuine near-close sharp snapshot. |
| **CLV** | Closing-line value: whether your price beat the later reference. |
| **No-vig CLV** | Change in the sharp no-vig probability for your side, in percentage points. |
| **Kelly fraction** | Theoretical stake fraction from edge and odds; only fractional, capped versions are displayed. |
| **Locked holdout** | Final chronological backtest window excluded from threshold and blend fitting. |
| **Inconclusive** | `N < 30` or a confidence interval touching zero; no claim is made. |

---

## Related documents

- [README.md](README.md) — quick start and high-level overview.
- [SCRAPER.md](SCRAPER.md) — full scraper reference and integration boundary.
- [IMPROVEMENTS.md](IMPROVEMENTS.md) — why the odds/gate/tracking design changed and
  what was verified.
- [FRONTEND_HANDOFF.md](FRONTEND_HANDOFF.md) — UI structure and visual conventions.
