# Improvements: scraper, odds logic and bet tracking

This document records what changed in the system after the UI redesign (`ui-redesign` branch):
the odds source, the scraper, the betting logic and the new **My bets** tracker. It explains
*why* each change was made and what it fixes. For day-to-day usage see [README.md](README.md);
for scraper internals see [SCRAPER.md](SCRAPER.md) §12–§14. For the complete operating
manual see [USER_GUIDE.md](USER_GUIDE.md).

Status: **105 unit tests OK, 16/16 Playwright live-smoke tests passed** (2026-11-30).
The unit tests include seven regressions added for the audit fixes in §9 and two new tests
for the Kambi-first provider in §10: missing-key degradation and optional API fill-in.

---

## 1. Summary

| Area | Before | After |
|---|---|---|
| Odds source | API-Football odds (100 calls/day, one call per fixture) and a dead `soccerapi` scraper | **Kambi (Unibet) public feed** as the single source of truth for odds: no daily quota, live, all main markets |
| Scraper | `soccerapi` pointed at `eu-offering.kambicdn.org` (host no longer resolves) | New `scraper/kambi_odds.py` on the working `eu1.offering-api.kambicdn.com` API |
| Team matching | n/a | Accent-safe fuzzy matcher (fixes e.g. *Tromsø* matching *Strømsgodset*) |
| BET decision | Edge vs the soft book's own prices only | Plus a **sharp check** against Pinnacle / market consensus from API-Football |
| Closing line (CLV) | Best price across books, and the **sign was inverted** | Pinnacle (or consensus) close, with the correct sign: positive = you beat the close |
| Volume caps | Unbounded | 30 BETs/day, 30 sharp checks/run, 30 closes/day, Top-picks shortlist up to 60 |
| Bet tracking | Only the system's own pick log | New **My bets** page: choose the picks you actually placed, per day, with stake and price |

---

## 2. Odds source: Kambi as the single source of truth

### Problem
- API-Football's free plan allows 100 requests a day, and each fixture's odds cost one request,
  so the app could price only a handful of matches a day.
- The `soccerapi` package the earlier scraper relied on calls `eu-offering.kambicdn.org`,
  which no longer exists, so that scraper returned nothing.

### What changed
- **`app/kambi.py`** (new, standard library only) is a client for the public Kambi offering API
  (operator `ub` = Unibet):
  - `listView/football/{path}/all/matches.json` lists a league's events.
  - `betoffer/event/{id}.json` returns every market for one event.
  - Odds and lines arrive as integers ×1000 and are divided back.
  - Markets are identified by **criterion id**, not by their display labels:

    | Market | Criterion id |
    |---|---|
    | Full Time 1X2 | 1001159858 |
    | Double Chance | 1001159922 |
    | Both teams to score | 1001642858 |
    | Total Goals | 1001159926 |
    | Total Corners | 1001159897 |

  - Outcomes are identified by type: `OT_ONE`/`OT_CROSS`/`OT_TWO`, `OT_ONE_OR_CROSS`…, `OT_YES`/`OT_NO`, `OT_OVER`/`OT_UNDER`.
  - Only **OPEN outcomes of non-suspended offers** are kept, so prices you can't bet are never used.
    Events whose state is `STARTED` are skipped by both the scraper and the app's price facade,
    so live in-play prices are never logged as pre-match picks.
  - Responses are cached on disk for 10 minutes, and "not found" results are cached too.
    Requests are throttled to at most one every 0.4 s.
  - `KAMBI_PATHS` maps 38 football-data `Div` codes to Kambi league paths.
    Checked live 2026-11-30: 29 of them currently list events; the rest are off-season
    or (for `B1`) not offered.
- **`app/odds.py`** (new) adds `MarketData`, the single entry point the app uses for prices:
  - it maps a fixture to its Kambi event once and remembers the mapping (`kambi_fxmap_{id}.json`);
  - it returns `{quotes, age, source, state}`, where `source` is `kambi`, `cache` or `None`;
  - if Kambi is unreachable or the event has started, it falls back to previously cached
    API-Football odds **from disk only**, so this fallback never spends quota. The `source`
    field distinguishes `kambi` from `cache`, and the age gate still applies.
- **`app/providers.py`**: the quote parsing was split out into `_parse_quotes()`, and
  `cached_quotes()` was added so cached odds can be read without a network call.

### Team-name matching
- Kambi and API-Football spell teams differently ("Newcastle United" vs "Newcastle").
  `match_event()` first tries a *strict* match (both names score ≥ 0.6). If that fails, it tries
  a *timed* match: kickoff within 10 minutes, average score ≥ 0.55 and the lower score ≥ 0.35.
- **Bug fixed:** Unicode NFKD normalisation silently dropped characters like `ø`, so `Tromsø`
  became `troms` and then matched inside `stromsgodset`. Two fixes:
  - a transliteration table (`ø→o`, `æ→ae`, `ß→ss`, …);
  - name containment now only counts **whole words** (the shorter name must be ≥ 4 characters).

  Regression tests are in `tests/test_kambi.py`.

---

## 3. Scraper: `scraper/kambi_odds.py`

A new CLI that replaces the dead `soccerapi` path and fills in the data the system was missing:
**live odds for all main markets**.

```bash
python -m scraper.kambi_odds                      # all mapped leagues
python -m scraper.kambi_odds --leagues E0 SP1     # selected leagues
python -m scraper.kambi_odds --check-paths        # verify every league path still resolves
python -m scraper.kambi_odds --force              # ignore the 10-minute cache
```

- **Output:** a long-format CSV at `SCRAPED-DATA/kambi_odds.csv` (path set by `--output`) with columns
  `captured_at, Div, kambi_path, event_id, start, state, home, away, HomeTeam, AwayTeam, market_key, price, book`.
- `HomeTeam`/`AwayTeam` are translated to **football-data names** using the historical CSVs
  (`--baseline-dir`), so scraped rows join directly to the model's training data.
  For each event, the scraper reports how many team names it could not map.
- The CSV is written **atomically** (temporary file, then rename), so a crash leaves neither a
  half-written CSV nor a stray `.tmp` file.
- Shares its cache with the app (the app's `cache/` directory, or `KAMBI_CACHE_DIR` when set),
  so `--force` refreshes the same payloads `/top` reads.

**Known gaps** (documented in SCRAPER.md §14):
- Belgium (B1) is not offered by Kambi in any market.
- Some leagues, such as Brazil, publish only Correct Score until close to kickoff. The main markets appear later.

---

## 4. Betting logic

### 4.1 What API-Football is still used for
API-Football is no longer the odds source. It now does the three jobs where it adds something
Kambi can't:

| Use | Calls/day |
|---|---|
| Fixture list and results | ~1 |
| **Sharp check** before a BET (Pinnacle / consensus) | ≤ 30 |
| **Near-close reference** for CLV | ≤ 30 |
| **Total** | **≈ 61 of 100** (the app's own guard stops at 90) |

### 4.2 Sharp check (new BET gate step) — `app/betting.py`, `app/pricing.py`
- **Problem:** an "edge" measured only against one soft book often means that book is slow to
  move, not that the model has found anything.
- **New step:** before a row becomes **BET**, the model probability is compared with a *sharp*
  fair probability:
  - `reference_fair()` uses Pinnacle's complete market, devigged.
  - If Pinnacle doesn't quote the market, it uses the median price per outcome across all
    books, labelled `consensus (N books)`.
  - `sharp_check()` requires that the model still has **≥ 2pp edge over the sharp fair price**,
    and that the reference is ≤ 1 hour old.
- A row that fails the check, or has no reference, stays **TRACK**. The reason is shown,
  for example `Pinnacle edge 0.8pp < 2.0pp`.

**Full BET gate (in order):**
1. edge ≥ 2pp against the Kambi price, and price ≥ 1.20;
2. Kambi quotes ≤ 1 hour old;
3. one pick per match;
4. daily cap not reached;
5. sharp check passes.

### 4.3 Volume caps
| Cap | Value | Why |
|---|---|---|
| BETs per day | 30 | Keeps stakes manageable and the quota predictable |
| Sharp checks per run | 30 | Bounds API-Football calls |
| Closes per day | 30 | Bounds API-Football calls |
| Top-picks shortlist | 1–60 matches | Ranks more candidates now that Kambi pricing has no quota |

### 4.4 CLV sign fix — `app/store.py`, `app/closer.py`
- **Bug:** CLV was calculated as `reference / taken − 1`, so beating the close showed as
  *negative*. That made a good pick log look bad.
- **Fix:**
  - `odds_clv  = taken_price / reference_price − 1`
  - `novig_clv = reference_fair_p − taken_fair_p`

  For both, **positive means you beat the closing line**.
- The close itself is now **Pinnacle (or consensus), not the best price across books**.
  The best price is the most generous bookmaker's number, not the market's view, so it made CLV look worse than it was.
- Each close snapshot stores which book it came from, the price, the fair and base probabilities, and the overround.

---

## 5. My bets — tracking what you actually placed

**Where:** `/bets` (the "My bets" nav item), and the link *Choose my bets for <day> →* on Top picks.

- **Problem:** the pick log records every system decision, but not which picks you actually
  placed, at what stake, or at what price. So it couldn't tell you whether *your* betting
  follows, beats or lags the system.
- **How it works:**
  1. Each day has its own list of logged picks (BET rows first).
  2. Tick the picks you placed. Optionally enter a stake (units, default 1) and the price you
     actually got; if left blank, the logged price is used.
  3. Results settle automatically from the pick log, and P/L and per-row CLV are calculated
     from the price you actually got (unplaced rows keep the system's logged-price CLV).
- **What the page shows:**
  - **Day result:** placed, won/settled, P/L, ROI.
  - **You vs the system:** your stake-weighted record at your prices, next to the system's BET
    rows at 1 unit each (settled count, hit rate, ROI, average CLV).
  - **All my bets by day:** one line per day, with links.
- **Integrity rules:**
  - **Settled picks are locked.** The server refuses to add, remove or edit them, so the record
    can't be changed after the result is known.
  - Placing TRACK rows is allowed but counted. The page warns that your record is then no longer
    a clean test of the BET gate.
  - Only priced (logged) picks can be chosen.
  - Choices are stored in a separate `my_bets` table. The original pick records are never changed.
  - The page makes **no API calls**.

---

## 6. Files changed

| File | Change |
|---|---|
| `app/kambi.py` | **new**: Kambi client, parsing, team matching |
| `app/odds.py` | **new**: `MarketData` facade (Kambi → disk-cache fallback) |
| `app/providers.py` | `_parse_quotes()`, `cached_quotes()` |
| `app/pricing.py` | `reference_fair()` (Pinnacle / consensus) |
| `app/betting.py` | `sharp_check()`, `MAX_BETS_PER_DAY`, `SHARP_CHECKS_PER_RUN` |
| `app/closer.py` | Sharp close instead of best price |
| `app/store.py` | CLV sign fix, `bet_fixtures()`, `my_bets` table, `set_my_bets()`, `my_bets()`, `summarise_bets()` |
| `app/main.py` | Kambi pricing in `/top` and `/fixtures`, gate caps and sharp check, `GET`/`POST /bets` |
| `app/templates/bets.html` | **new**: My bets page |
| `app/templates/base.html`, `top.html`, `fixtures.html`, `picks.html` | Nav entry, link to My bets, Kambi wording, CLV formula text, shortlist up to 60 |
| `scraper/kambi_odds.py` | **new**: Kambi odds CLI → CSV |
| `README.md`, `SCRAPER.md` | Odds source, budget, gate and CLV docs; scraper §12–§14 |
| `tests/test_kambi.py`, `test_odds.py`, `test_sharp.py` | **new** |
| `tests/test_store.py`, `test_closer.py` | CLV sign, sharp close, bet-fixture count, My bets (locking, P/L, summary) |
| `tests/live_smoke.spec.js` | Render-only My bets test (never submits the form) |

## 7. How to validate

```bash
docker compose up --build -d
docker cp tests/. footy-predictor:/app/tests/ && docker cp scraper/. footy-predictor:/app/scraper/
MSYS_NO_PATHCONV=1 docker exec footy-predictor python -m unittest discover -s tests -p 'test_*.py'
curl -s -o /dev/null 'http://127.0.0.1:8000/top?date=2026-11-29&max_n=5'  # warm the cold fit
npx --no-install playwright test tests/live_smoke.spec.js --workers=1 --reporter=line
```

The warm-up matters: on a freshly recreated container the first `/top` fits the model across
all modelled leagues (~17 s here) and can otherwise drop the browser's first request.

The Playwright suite normally spends only a few API-Football calls (chiefly to refresh the
fixtures list); with cold or stale caches it may spend more. It never spends an odds call
for Kambi prices.

## 8. Known limitations
- Kambi is one bookmaker (Unibet). Its prices are softer than the sharp market, which is exactly
  why the sharp check exists.
- Belgium (B1) has no Kambi coverage. Brazil's main markets open late.
- The first decision of the day stays in the pick log (`INSERT OR IGNORE`). Re-running Top picks
  later in the day does not overwrite it.
- Fewer than about 30 settled bets is too small a sample to judge either the system or your own record.

---

## 9. Audit follow-up (2026-11-30)

A line-by-line audit of this document against the running system found four real gaps
behind the passing tests. All are fixed and covered by seven new unit tests (93 total).

| Gap | Fix |
| --- | --- |
| Kambi outage raised `ProviderError` instead of using the documented disk-only API-Football cache | `app/odds.py::price()` now falls through to `cached_quotes()` on `KambiError` as well as on an empty Kambi response; the `source` field still distinguishes `kambi` from `cache` and the one-hour age gate still applies. No odds quota is spent. |
| A `STARTED` Kambi event could supply in-play prices to `/top` and be logged as pre-match | `app/odds.py` treats `STARTED` as unavailable (falls back to disk cache); the scraper already skipped it. |
| App and scraper used different default Kambi cache directories | Both now default to the app's `cache/` (`/app/cache` in Docker) and honour `KAMBI_CACHE_DIR`, so `--force` refreshes what `/top` reads. |
| The My bets CLV column showed the system price's CLV next to "Your price" | `app/main.py` passes `my_clv` through as `display_clv`; `app/templates/bets.html` renders it (unplaced rows keep the system CLV). |
| The **Min edge (pp)** form box posted percentage points while `/top` interpreted the value as a fraction, so clicking **Rank matches** silently applied a 50pp gate | The form now posts `min_edge_pp`; `edge_pp_to_fraction()` converts and clamps it. Direct URL callers may still pass `min_edge` as a fraction. Documented in `USER_GUIDE.md` and covered by a unit test plus the live smoke suite. |

Smaller corrections from the same audit: the BET gate only marks a fixture as seen *after*
it passes price/edge/age, so a failed row cannot suppress a later market; settled-pick edit
attempts are always reported as `locked`; the scraper's unmapped-name count includes events
without current quotes and cleans up its atomic-write temp file on failure; the fixtures
heading and README no longer call Kambi prices "API-Football" or claim a 50-match shortlist;
and the one-hour gate is described as a freshness gate (Kambi's own cache TTL is 10 minutes).

---

## 10. Kambi-first provider (production `API_FOOTBALL_KEY is not set` fix)

Production reported `1 issue(s): API_FOOTBALL_KEY is not set` on `/top` after the data
provider change. The cause was structural: `app/main.py` still constructed `ApiFootball()`
for the fixture list, and that provider raises whenever its key is absent and the 15-minute
cache is stale.

| Change | Why |
| --- | --- |
| New `KambiProvider` in `app/providers.py` | Kambi listViews now supply the fixture list and exact CSV `Div`; API-Football is an optional fill-in for final scores/status and sharp multi-book quotes. |
| Missing API key is no longer a page error | Without the key, cached API payloads are still read from disk and `/top` renders ranked rows. A banner explains that fresh picks stay TRACK because no sharp reference is available. |
| `resolve_fixture()` trusts `fx["div"]` when present | Kambi league paths map directly to CSV divisions, so lower/youth divisions cannot leak in and no country-name guessing is needed. |
| `MarketData.event_for()` skips name/kickoff search for Kambi fixtures | Kambi event ids are already the fixture ids, avoiding a redundant listView request per match. |
| Forced near-close pulls still fail closed | `quotes(force=True)` raises when no sharp key exists, so no stale quote is ever written as a fake `close` snapshot. |

Kambi is a single soft book (Unibet), so it is deliberately **not** used as the sharp
benchmark. Injecting `API_FOOTBALL_KEY` in production re-enables sharp checks and near-close
CLV; without it the system remains usable but conservative. `README.md`, `USER_GUIDE.md`,
`app/templates/top.html` and `app/templates/fixtures.html` were updated to match.
