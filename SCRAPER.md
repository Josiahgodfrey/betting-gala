# Scraper reference

This document describes the two scrapers, what data they produce, and exactly where they
sit relative to the prediction app. For the complete daily operating manual, see
[USER_GUIDE.md](USER_GUIDE.md).

- **`scraper.kambi_odds`** — live bookmaker odds for every modelled league (sections 12–13).
  Its client, `app/kambi.py`, is also the app's **single source of truth for prices**.
- **`scraper.soccerdata_scraper`** — optional historical match-stat enrichment (ESPN /
  Understat), validation only (sections 1–11).

## 1. Scope and integration boundary

The scraper is a research tool. It is **not** part of the running FastAPI app and it does
not change model, ranking, gate, backtest, odds, picks or CLV logic.

```text
FOOTBALL-DATA/ (CSV + ZIPs, baked into web image)
        |
        +--> app.data.load_matches --> model / top / backtests / picks
        |
        +--> scraper (read-only) ---> canonical team names

soccerdata public feeds (ESPN / Understat)
        |
        +--> scraper normalization --> SCRAPED-DATA/enriched_matches.csv
                                      (validation only, not imported by app)

.env API keys --> live odds/collector only
              \--> never read by scraper, never baked into an image
```

What the scraper does:

- reads public `soccerdata` feeds through `soccerdata`'s own cached HTTP layer;
- reads `FOOTBALL-DATA/` only to recover the exact canonical team names the app uses;
- writes one separate CSV under `SCRAPED-DATA/` for validation.

What the scraper does **not** do:

- does not write to `FOOTBALL-DATA/`;
- does not import scraped fields into `app.model`, `app.top`, `app.routes` or backtests;
- does not use `API_FOOTBALL_KEY`, `FOOTBALL_DATA_ORG_KEY`, `SPORT_MONKS_API_TOKEN`
  or any other secret;
- does not write to the picks database, UI, or logs beyond the JSON summary it prints.

The web image stays lean. The scraper has its own requirements file and Docker image so
`soccerdata` and its TLS dependencies never enter the runtime image.

## 2. Data currently in the repository

| Path | Tracked? | Purpose |
| --- | --- | --- |
| `FOOTBALL-DATA/*.zip` | yes | Main leagues, seasons `2009/2010` through `2026/2027`. Stable `Div` codes (`E0`, `SP1`, ...). Baked into the web image. |
| `FOOTBALL-DATA/*.csv` | yes | Smaller leagues and current files the platform updates. Baked in and mounted read-only by Compose. |
| `SCRAPED-DATA/enriched_matches.csv` | no (`*.csv` ignored) | Scraper output. One row per match, validation only. |
| `SCRAPED-DATA/.gitkeep` | yes | Keeps the output directory present in Git. |
| `storage/soccerdata/` | no | Raw `soccerdata` HTTP cache and merged config. Speeds up repeat runs. |
| `scraper/config/teamname_replacements.json` | yes | Canonical-name alias map shared with `soccerdata`. |
| `scraper/requirements.txt` | yes | Pins `soccerdata==2026.43.0` and its extras. |

The app's baked history currently covers 38 leagues and 197,858 played matches. The
scraper deliberately stays outside that dataset until a locked-holdout evaluation proves
the added fields help.

## 3. Sources and availability

### ESPN — default

Command: `--source espn`

`soccerdata.ESPN.read_schedule()` supplies fixtures, dates, team names, `game_id` and
`league_id`. The scraper then fetches each ESPN summary through `soccerdata`'s cached
HTTP layer and parses it with `parse_espn_summary()` in this project.

Why a project parser is needed: `soccerdata.ESPN.read_matchsheet()` is broken against
the current ESPN summary JSON (`KeyError: 'form'`). The compatibility parser reads the
stable parts of that JSON directly (`header.competitions[0]` and
`boxscore.teams[*].statistics`) without calling the broken method.

Available from ESPN:

- full-time goals;
- possession percentage;
- total shots, shots on target, blocked shots;
- corners;
- yellow and red cards;
- fouls;
- total passes, accurate passes, pass completion percentage;
- saves.

ESPN does **not** provide xG, non-penalty xG, PPDA, deep completions or expected points.
Those columns are emitted as empty for ESPN rows so the output schema is shared.

### Understat — optional xG source

Command: `--source understat`

`soccerdata.Understat` supplies schedule plus team-match stats. The project wrapper
validates every API response as JSON before allowing `soccerdata` to cache it. If
Understat serves its maintenance page (`Understat.com We will come back soon`) the
scraper exits with code `2` and prints:

```json
{"error": "Understat returned a non-JSON page (maintenance or access block); nothing was cached. Retry later or use --source espn."}
```

Available from Understat when live:

- xG and non-penalty xG;
- PPDA;
- deep completions;
- expected points.

The validation subclass preserves `__name__ = "Understat"` because `soccerdata` derives
league keys from the class name.

### Sources intentionally not used

| Source | Why not |
| --- | --- |
| `MatchHistory` | Same football-data.co.uk data already baked into `FOOTBALL-DATA/`. |
| FBref | Needs Selenium/Chrome; deferred. |
| WhoScored | Avoided. |
| ClubElo, Sofascore | Unreachable from this environment during evaluation. |

## 4. Output schema

All sources write the same columns in the same order:

```text
Div, Country, League, Season, Date, HomeTeam, AwayTeam, FTHG, FTAG,
Source, SourceGameId,
HomeXG, AwayXG, HomeNPxG, AwayNPxG, HomePPDA, AwayPPDA,
HomeDeepCompletions, AwayDeepCompletions, HomeExpectedPoints, AwayExpectedPoints,
HomePossession, AwayPossession, HomeShots, AwayShots,
HomeShotsOnTarget, AwayShotsOnTarget, HomeBlockedShots, AwayBlockedShots,
HomeCorners, AwayCorners, HomeYellowCards, AwayYellowCards,
HomeRedCards, AwayRedCards, HomeFouls, AwayFouls, HomePasses, AwayPasses,
HomeAccuratePasses, AwayAccuratePasses, HomePassCompletion, AwayPassCompletion,
HomeSaves, AwaySaves,
HasData, HomeMapped, AwayMapped
```

### Identity and provenance

| Column | Meaning |
| --- | --- |
| `Div` | Stable league code matching the app: `E0`, `SP1`, `I1`, `D1`, `F1`. |
| `Country`, `League` | Human-readable labels for `Div`. |
| `Season` | Derived label such as `2024/2025`. |
| `Date` | UTC date normalised to `YYYY-MM-DD`. |
| `HomeTeam`, `AwayTeam` | Canonical app team names when mapping succeeds. |
| `FTHG`, `FTAG` | Full-time home and away goals. |
| `Source` | `ESPN` or `Understat`. |
| `SourceGameId` | ESPN event ID, or Understat's internal game key. |

### ESPN feature columns

Each suffix below appears as both `Home<suffix>` and `Away<suffix>`.

| Suffix | Meaning |
| --- | --- |
| `Possession` | Possession percentage, e.g. `55.4`. |
| `Shots` | Total shots. |
| `ShotsOnTarget` | Shots on target. |
| `BlockedShots` | Blocked shots. |
| `Corners` | Corner kicks. |
| `YellowCards` | Yellow cards. |
| `RedCards` | Red cards. |
| `Fouls` | Fouls committed. |
| `Passes` | Total passes. |
| `AccuratePasses` | Completed passes. |
| `PassCompletion` | Pass completion percentage. |
| `Saves` | Goalkeeper saves. |

### Understat feature columns

| Column | Meaning |
| --- | --- |
| `HomeXG`, `AwayXG` | Expected goals. |
| `HomeNPxG`, `AwayNPxG` | Non-penalty expected goals. |
| `HomePPDA`, `AwayPPDA` | Passes allowed per defensive action. |
| `HomeDeepCompletions`, `AwayDeepCompletions` | Deep completed actions. |
| `HomeExpectedPoints`, `AwayExpectedPoints` | Expected points from the underlying chances. |

### Quality flags

| Column | Meaning |
| --- | --- |
| `HasData` | `True` when at least one feature for that source is present. ESPN summary shells where every statistic is zero are treated as missing and set to `False`. |
| `HomeMapped`, `AwayMapped` | `True` when the scraped team name was resolved to an exact canonical app name via aliases, the baked history, or the high-confidence fuzzy match. |

The CLI summary reports `rows`, `leagues`, `seasons`, `unmapped_team_slots`,
`feature_columns`, `source`, and — for ESPN — `failed_summaries`. It never prints
environment secrets.

## 5. League and season mapping

| `soccerdata` league key | `Div` | Country | League |
| --- | --- | --- | --- |
| `ENG-Premier League` | `E0` | England | Premier League |
| `ESP-La Liga` | `SP1` | Spain | La Liga |
| `ITA-Serie A` | `I1` | Italy | Serie A |
| `GER-Bundesliga` | `D1` | Germany | Bundesliga |
| `FRA-Ligue 1` | `F1` | France | Ligue 1 |

If you pass a league key outside this table, `_canonicalise_common()` drops that row;
the five big European leagues are the validated scope.

Season inputs are flexible:

- `2024`, `2024/2025`, `2024-2025` and `2425` all mean `2024/2025`;
- `all` expands seasons from `2014/15` onward;
- multiple values are accepted, e.g. `--seasons 2023/2024 2024/2025`.

`soccerdata`'s `2425` code is converted to the output label `2024/2025`.

## 6. Team canonicalisation

The scraper must not invent a new team identity. It resolves names in this order:

1. normalize the scraped name (Unicode NFKD, strip accents and punctuation, lowercase,
   remove non-alphanumerics);
2. look for an exact match in `scraper/config/teamname_replacements.json`;
3. look for an exact normalized match among the app's team names for that `Div`, loaded
   read-only from `FOOTBALL-DATA/`;
4. try a `difflib.get_close_matches()` lookup with cutoff `0.82`;
5. otherwise keep the raw name and mark it unmapped.

The alias file uses canonical names as keys and source variants as values, for example:

```json
"Man United": ["Manchester United", "Man Utd"],
"Newcastle": ["Newcastle United"],
"Nott'm Forest": ["Nottingham Forest", "Nottingham Forest FC", "Nott Forest", "Nottm Forest"]
```

Before `soccerdata` is imported, `prepare_soccerdata_config()` merges this file into
`<cache>/config/teamname_replacements.json`. Existing user aliases are preserved.

## 7. Normalisation and deduplication rules

- A row is kept only when `Date`, `HomeTeam`, `AwayTeam`, `FTHG` and `FTAG` are valid.
- Duplicate matches are collapsed on `Div, Date, HomeTeam, AwayTeam`; the row with the
  most populated feature columns wins, with `HasData` as a tie-breaker.
- Output rows are sorted by `Date`, then `Div`.
- ESPN display strings such as `55.4%` and `1,204` are parsed to numbers.
- An ESPN summary where every statistic is zero is treated as a missing shell, not a
  real match; goals are kept but `HasData` becomes `False`.
- The CSV is written atomically via a temporary file and `replace()`, so a failed run
  never leaves a half-written output file.

## 8. Running it

### Local

```sh
python -m pip install -r scraper/requirements.txt
python -m scraper.soccerdata_scraper \
  --source espn \
  --leagues "ENG-Premier League" "ESP-La Liga" \
  --seasons 2023/2024 2024/2025 \
  --output SCRAPED-DATA/enriched_matches.csv \
  --cache-dir storage/soccerdata
```

### Docker

```sh
docker build -f scraper/Dockerfile -t betting-gala-scraper .
MSYS_NO_PATHCONV=1 docker run --rm \
  -v "C:/Users/drmse/Documents/JOSIAH/betting-gala/SCRAPED-DATA:/scraper/SCRAPED-DATA" \
  -v "C:/Users/drmse/Documents/JOSIAH/betting-gala/FOOTBALL-DATA:/scraper/FOOTBALL-DATA:ro" \
  -v "C:/Users/drmse/Documents/JOSIAH/betting-gala/storage:/scraper/cache" \
  betting-gala-scraper \
  --source espn \
  --leagues "ENG-Premier League" \
  --seasons 2024/2025 \
  --output /scraper/SCRAPED-DATA/enriched_matches.csv
```

`MSYS_NO_PATHCONV=1` is needed on Git Bash for Windows so `/scraper/...` arguments are
not converted to Windows paths.

### CLI options

| Option | Default | Meaning |
| --- | --- | --- |
| `--source` | `espn` | `espn` or `understat`. |
| `--leagues` | big five | One or more `soccerdata` canonical league keys from the table above. |
| `--seasons` | `all` | Season codes/ranges; `all` means 2014/15 onward. |
| `--output` | `SCRAPED-DATA/enriched_matches.csv` | Destination CSV. |
| `--cache-dir` | `storage/soccerdata` locally, `/scraper/cache/soccerdata` in Docker | Raw `soccerdata` cache. |
| `--baseline-dir` | `FOOTBALL-DATA` | Read-only source of canonical team names. |
| `--force-cache` | off | Use cached data even for the current season. |
| `--no-store` | off | Do not persist raw downloads. |

Exit codes: `0` on success, `2` on `ScraperSourceError` (currently the Understat
maintenance page). Other exceptions use a normal traceback.

## 9. Caching

`soccerdata` config and raw downloads are kept under the chosen cache directory:

```text
<cache>/
  config/teamname_replacements.json   # merged aliases, installed before import
  data/ESPN/                          # Schedule_*.json, Summary_<id>.json
  data/Understat/                     # Understat schedules and team stats
```

Locally the default is `storage/soccerdata`. The Docker image sets
`SOCCERDATA_DIR=/scraper/cache/soccerdata`; the scraper honours that variable, and
mounting host `storage/` at `/scraper/cache` makes the cache persistent across container
runs. `storage/` and `scraper/cache/` are ignored by Git, and `storage/` is excluded from
the web image by `.dockerignore`.

Repeated runs are cheap because schedule and summary payloads are read from this cache.
Use `--force-cache` to avoid refreshing the current season, or `--no-store` for a one-off
run that leaves no raw payloads behind.

## 10. Validation workflow

1. Run a small, explicit scrape first, for example one league and one season.
2. Check the printed summary: `rows`, `unmapped_team_slots`, `failed_summaries` and
   `HasData` coverage.
3. Validate the new fields themselves. For ESPN, check corner and card totals for
   plausible ranges and compare against the baked history where overlapping fields
   exist. For Understat, check xG distributions and team-name joins.
4. Keep the output in `SCRAPED-DATA/`. Do not copy it into `FOOTBALL-DATA/`.
5. Only after a locked-holdout evaluation with fixed thresholds and a 95% bootstrap
   confidence interval shows a real gain should any field be considered for the model
   or `/top` ranking. Corners and cards are currently excluded from `/top` ranking.

Important: both sources default to the same output path. If you want to retain ESPN and
Understat snapshots side by side, pass distinct `--output` paths, then join them on
`Div, Date, HomeTeam, AwayTeam` in a separate validation step.

Last verified ESPN sample: `ENG-Premier League`, `2024/2025` — 380 rows, 0 unmapped team
slots, 0 failed summaries, 368 rows with `HasData=True`; the remaining 12 were all-zero
ESPN summary shells and were marked as missing.

## 11. Tests and troubleshooting

```sh
python -m unittest tests/test_soccerdata_scraper.py
```

The suite normalises synthetic ESPN and Understat frames, parses ESPN summary JSON,
checks all-zero summaries, season parsing, deduplication, alias merging, and asserts that
environment secrets cannot leak into the output. The app's separate Playwright live suite
is `npx playwright test tests/live_smoke.spec.js --workers=1 --reporter=line`.

Common issues:

- **Understat maintenance page** — expected while the site is down; retry later or use
  `--source espn`. Nothing bad is cached.
- **`KeyError: 'form'` from `soccerdata.ESPN.read_matchsheet()`** — this is why the
  project uses `parse_espn_summary()` instead.
- **Empty output after a Git Bash Docker run** — use `MSYS_NO_PATHCONV=1` and absolute
  Windows-style volume sources.
- **Unexpected cache location** — check `SOCCERDATA_DIR` and the `--cache-dir` argument;
  both must point at the same mounted path you intend to persist.
- **Unmapped teams** — add the source spelling to `scraper/config/teamname_replacements.json`
  under the canonical app name, then rerun.

## 12. Kambi odds scraper (replaces `soccerapi`)

### Why not the `soccerapi` package

`soccerapi` 0.8.0 (last release 2021) wraps the Kambi feed behind Unibet/888sport, but it
no longer works and was never safe for this app:

| Problem in `soccerapi` 0.8.0 | Effect | Fix in `app/kambi.py` |
| --- | --- | --- |
| Hard-coded `eu-offering.kambicdn.org` | Host retired: every request times out | Current host `eu1.offering-api.kambicdn.com` |
| Old `listView/<competition>.json?category=` URLs | Return nothing on the current API | `listView/football/<country>/<league>/all/matches.json` + `betoffer/event/<id>.json` |
| Positional parsing (`outcomes[0]` is "1" / "Over") | Silent side swaps when Kambi reorders | Kambi criterion ids + outcome types (`OT_ONE`, `OT_OVER`, …) |
| Every over/under treated as **2.5** | Wrong line, wrong edge | Real line from each outcome (`line / 1000`) |
| Raw integer odds (`2280`) | Off by 1000× | `odds / 1000` → `2.28` |
| No suspension / in-play handling | Dead or live prices look like pre-match | Suspended offers/outcomes dropped; `STARTED` events skipped by the scraper and the app's price facade |
| One market per request, `requests` dependency | 4 calls per league, extra dependency | One call per match returns every market; stdlib only |

### What it fills

Before this change the app had live prices only through API-Football's free plan
(100 requests/day, 90-call guard, 10/minute), so `/top` could price at most a few dozen
matches and the near-close collector competed for the same quota. Kambi has no key and
no daily quota. Per match it returns:

- 1X2 (`1`, `X`, `2`), double chance (`1X`, `12`, `X2`), BTTS (`BTTS`, `NBTTS`);
- every full-time goal line, `O0.5`/`U0.5` … `O8.5`;
- every corner line, `CO5.5`/`CU5.5` … `CO13.5` (logged; corners stay out of `/top`).

League coverage (checked 2026-11-30): 29 of the 38 modelled leagues list events.
Off-season leagues (China, Finland, Ireland, Mexico, Russia, Sweden, Scottish League
One/Two) resolve but list nothing until their season starts. **Belgium's top flight
(`B1`) is not offered** by Unibet's feed in any market. Smaller leagues often open only
Correct Score until close to kickoff; those matches stay TRACK with "no price" until
real markets open.

### Run it

```sh
python -m scraper.kambi_odds                        # all mapped leagues
python -m scraper.kambi_odds --leagues E0 "BRA:Serie A"
python -m scraper.kambi_odds --check-paths          # events per league path
```

No extra dependencies (stdlib; pandas only for the optional team-name join). Output:
`SCRAPED-DATA/kambi_odds.csv`, long format, one row per match × market:

```text
captured_at, Div, kambi_path, event_id, start, state, home, away,
HomeTeam, AwayTeam, market_key, price, book
```

`HomeTeam`/`AwayTeam` are the model's CSV spellings (blank when no convincing match,
counted as `unmapped_team_slots` in the summary). Raw payloads are cached for 10 minutes
under the app's own cache directory (`cache/` locally and `/app/cache` in Docker), or
wherever `KAMBI_CACHE_DIR` points. The scraper and app therefore share the same
`kambi_*.json` files; `--force` refreshes what `/top` will subsequently read.

## 13. How the app uses Kambi

```text
Kambi (Unibet) ── every displayed/taken price, no quota ──> app/odds.py ──> /top, /fixtures/predict
API-Football ──┬─ fixture list + final scores (1 cached call/day)
               ├─ sharp BET check in /top (Pinnacle / consensus, <=30 BETs/day, BET rows only)
               └─ near-close pull in closer.py (Pinnacle / consensus close, <=30/day)
```

- **Mapping:** a fixture is matched to a Kambi event inside the league's Kambi path by
  both team names (API-Football and CSV spellings, Nordic letters transliterated,
  whole-word containment) and kickoff within 90 minutes; an exact kickoff lets weaker
  names pass. The mapping is stored (`cache/kambi_fxmap_<fixture>.json`) so the
  near-close collector re-uses it.
- **Gate:** quote age is the Kambi cache age, so the one-hour rule still applies.
- **Sharp check:** a BET against Unibet must also clear min edge against Pinnacle's no-vig
  price (or a consensus) from API-Football; missing/stale references fail closed.
- **Closes:** forced API-Football pull near kickoff, stored as the Pinnacle (or consensus)
  close, so CLV is measured against a sharp line rather than the execution book.
- **History:** API-Football odds cached before the switch are read from disk only, so
  past days and existing picks keep their prices. They are also the fallback when Kambi
  is unreachable or an event has started. No API-Football odds call is made.
- **Caveat:** prices you see and take are one book's (Unibet). The sharp check and sharp
  close exist precisely so that edge and CLV are not judged against that soft book alone.

## 14. Where the soccerdata scraper fell short

Recorded so the next iteration targets real gaps:

- **Duplicate data.** Its only verified run (`ENG-Premier League 2024/2025`) re-downloaded
  goals, corners and cards the baked history already has: 380/380 rows joined, 0 goal or
  corner differences. The big-five leagues already have ~100% corners/cards in the ZIPs.
- **Wrong leagues.** It is limited to the big five. The real gaps are the 16 country
  leagues (ARG, BRA, MLS, Liga MX, J1, the Nordics, …) with **0%** corners/cards and **0%**
  over/under odds in the CSVs.
- **No xG in practice.** Understat (the only xG source) was down, so every xG/PPDA column
  in the output is empty.
- **Not consumed.** Nothing reads `enriched_matches.csv`; the app's data gaps were untouched.
- **Odds were out of scope.** The app's tightest constraint — the API-Football odds quota —
  was not addressed. Sections 12–13 fix that.

See [README.md](README.md) for the application overview.
