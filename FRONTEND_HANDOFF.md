# Frontend Decoration Handoff — Betting Gala

## How to use this handoff

Paste this file to a Claude agent and ask it to **redesign the UI only**. The app is a
FastAPI + Jinja2 server-rendered dashboard. The goal is a polished, modern, trustworthy
sports-analytics interface without changing predictions, thresholds, data access, or
business logic.

> Agent brief: Improve the visual design and information hierarchy of the five Jinja2
> templates in `app/templates/`. Keep every route, form field, template variable, data
> column, status word, accessibility label, and Playwright selector intact. Do not touch
> model, provider, betting, evaluation, or storage code. Do not expose secrets. Prefer a
> shared base layout + CSS over duplicating styles. Validate with the provided commands.

## Scope and non-negotiables

**You may change:** layout, typography, spacing, colour, cards, nav, table styling,
empty states, microcopy around headings, responsive behaviour, icons, and shared CSS.

**You must not change:**

- Predictions, thresholds, ranking, gate decisions, staking math, or API behaviour.
- Route URLs: `/`, `/predict`, `/backtest`, `/fixtures`, `/fixtures/predict`, `/match`,
  `/picks`, `/picks/refresh`, `/snapshots/collect`, `/data/reload`, `/top`.
- Form method/action/names/values and hidden fields.
- The exact status words users rely on: `BET`, `TRACK`, `Open`, `Settled`, `close`,
  `latest`, `inconclusive`, `locked holdout`, `mapped to CSV model`, `not in CSV model`.
- The meaning of colours: green = positive/BET, red = negative, amber = warning/soft
  mapping, grey/muted = TRACK/informational.
- The fact that **TRACK rows are logged for CLV but excluded from performance**.
- The fact that **staking scenarios are illustrative, not recommendations**, and full
  Kelly is deliberately not shown.
- The fact that **corners/cards are excluded from `/top` ranking** until validated.
- The fact that `.env` values are injected only at runtime and must never appear in the
  UI, logs, database, image, or source.
- No external CDNs, remote fonts, analytics, trackers, or image hotlinks — the container
  runs offline with data baked into the image.

**Business constants for copy context only:** 2pp minimum edge, price ≥ 1.20, quotes ≤ 1h
old, one selection per match, 30–50 matches/day, 10 API calls/minute, 90-call/day guard.
Do not hard-code or alter these in the UI.

## Architecture and request flow

- Backend: FastAPI (`app/main.py`).
- Templating: `Jinja2Templates(directory="app/templates")`.
- There is **no shared base template and no static directory today**: each of the five
  HTML files has its own `<style>` block and duplicated navigation.
- Pages are server-rendered. POST endpoints return a full rendered page, not JSON.
- `app/main.py` registers a custom Jinja filter `pct` and injects `catalog` on most pages.
- Data history comes from plain CSVs plus seasonal main-league ZIPs; the Data table shows
  season counts and latest season.
- Cached provider limits are surfaced as muted warnings, not hard errors.

Recommended refactor: create `app/templates/base.html` with the shell, nav, CSS, and
footer; have the five templates `{% extends "base.html" %}` and fill blocks. Keep the
existing visible text and IDs. If adding `app/static/`, remember FastAPI would need a
`StaticFiles` mount; prefer inline/base CSS to avoid backend edits.

## Current page inventory

### Home (`/`)

`index.html` renders four things:

1. Manual predict form with dynamic match rows.
2. Prediction results table and top-slip table after `POST /predict`.
3. Data catalogue table with reload button.
4. Backtest selector and the full backtest report after `GET /backtest?league=...`.

Important home test hooks:

- Title contains `1X2 Predictor`.
- Links to `/top`, `/fixtures`, `/match`, `/picks` must remain visible.
- `select[name="league"]`, `select[name="home"]`, `select[name="away"]`,
  `input[name="oh|od|oa"]` must remain the first row of inputs.
- Buttons with accessible names `Predict` and `Reload CSVs`.
- Headings `Predictions`, `Top ... slips`, `Data`, `Backtest`.
- `table tr:has(td)` count must stay ≥ 16 on the Data table.

### Top picks (`/top`)

`top.html` renders a control bar, ranking table, staking scenarios, and explanatory copy.

Test hooks:

- `#date`, `#max_n`, `#min_fair`, `#min_edge`, `#min_price`, `#bankroll`, `#rank_by`.
- Button `Rank matches`.
- Heading `Top picks`.
- First table's body rows must have exactly **18 `<td>` cells** in this order:
  `#`, `Time`, `League`, `Match`, `Best option`, `Probability`, `Model fair`,
  `Best odds`, `EV`, `Edge`, `Mkt fair p`, `Base p`, `Book`, `Margin`, `Decision`,
  `Reason`, `Stake %`, markets link.
- Cell 15 (`Decision`) must still contain `BET` or `TRACK`.
- Cell 16 (`Reason`) must still contain gate reasons such as `edge < 50.0pp`.
- Heading `Staking scenarios` must remain.
- `.err` count must be 0 on a normal cached run.
- `unpriced` note is muted text, not `.err`.

### Fixtures (`/fixtures`)

`fixtures.html` renders a date filter, mapping summary, league filter, mapped-only toggle,
select-all toggle, and a large fixture table.

Test hooks:

- Heading `Live fixtures`.
- `#date`, `#league-filter`, `#mapped-only`, `#all`.
- Rows keep `data-league` and `data-mapped="true|false"`.
- Checkboxes keep `class="pick-row"`, `name="fid"`, and `value="{{ f.id }}"`.
- Mapped rows are preselected and enabled; unmapped rows are disabled.
- Button `Fetch fixtures`; button `Predict selected`.
- Existing vanilla JS functions must keep working: `visibleRows()`, `selectable(rows)`,
  `syncSelectAll()`, `filterRows()`, `toggleAll()`.
- Filtering uses `style.display`; hidden rows must remain in the DOM because tests count
  all rows and separately count visible rows.
- Fixture id `1492471` is used by tests as a cached mapped fixture.

### Match value finder (`/match`)

`match.html` renders league/home/away selects and market tables grouped by family.

Test hooks:

- Heading `Market value finder`.
- Selects `#L`, `#H`, `#A` with names `league`, `home`, `away`.
- Button `Show markets`; button `Calculate EV`.
- Market row containing `Over 2.5 goals` with an `input` that accepts decimal odds.
- The inline `CATALOG` and `SEL` JSON must remain available to the select-populating JS.

### Pick log (`/picks`)

`picks.html` renders action buttons, performance summary, stratified CLV tables, and the
logged picks table.

Test hooks:

- Heading `Pick log`.
- Buttons `Refresh results` and `Collect near-close prices`.
- Heading `Stratified CLV`.
- Checkbox `Include TRACK rows in CLV diagnostics`.
- Text `inconclusive (N<30)` must remain visible for sparse strata.
- `.wrap table` body rows must have exactly **17 `<td>` cells** in this order:
  `Date`, `League`, `Match`, `Market`, `Taken price`, `Book`, `Model p`, `Fair p`,
  `Edge`, `Status`, `Decision`, `Reason`, `Ref price`, `Ref phase`, `Odds CLV`,
  `No-vig CLV`, `Result`.
- Cell 10 (`Status`) must be `Open` or `Settled`; cell 11 (`Decision`) must be `BET` or
  `TRACK`; cell 14 (`Ref phase`) must be `latest` or `close`.
- `.err` count must be 0 on a normal page; collector messages are informational.

### Collector and reload endpoints

- `POST /snapshots/collect` returns the pick log with a `Close pull: ...` message.
- `POST /picks/refresh` returns the pick log with settlement messages.
- `POST /data/reload` returns the home page with `Reloaded N played match rows ...`.
- These must never expose API keys or raw environment values.

## Template variable contract

Do not rename these. If you refactor into includes/macros, pass them through unchanged.

### Home / backtest (`index.html` via `page()`)

| Variable | Meaning |
|---|---|
| `catalog` | Dict `Div -> {name, teams, matches, seasons, last_season, last, stale_days, odds_cov, corners...}` |
| `rows` | Submitted manual rows: `league/home/away/oh/od/oa` |
| `results` | Prediction dicts: `league/home/away/p/p_model/pick/conf/xg/mkt/markets` |
| `slips` | `{p, picks}` where picks are `1/X/2` symbols |
| `coverage` | Probability at least one slip wins all matches |
| `errors` | List of user-facing error strings |
| `n_slips` | Slip count input, 1–200 |
| `w` | Market weight input, 0 model → 1 odds |
| `bt` | Backtest dict or `none` |
| `bt_league` | Selected league code |

`bt` contains: `n`, `accuracy`, `accuracy_ci`, `always_home_acc`, `log_loss`,
`log_loss_ci`, `baseline_log_loss`, `buckets`, `market`, `roi`, `primary_threshold`,
`odds_buckets`, `strata`, `strata_threshold`, `verdict`, `locked_holdout`,
`markets_table`, `counts`, `league`.

### Top (`top.html`)

| Variable | Meaning |
|---|---|
| `day` | Selected date `YYYY-MM-DD` |
| `max_n` | Shortlist size, 1–60 |
| `min_fair`, `min_edge`, `min_price`, `bankroll`, `rank_by` | Control values |
| `rows` | Ranked row dicts: `league/home/away/time/key/label/p/price/fair/ev/edge/market_p/base_p/book/margin/no_bet/reason/stake/id` |
| `scenarios` | `{name, n, per_bet_pct, total_pct, total, max_match_pct, note}` |
| `errors` | Real issues only |
| `unpriced` | Count of matches with no cached odds during provider limit |
| `available` | Number of eligible shortlisted candidates |

### Fixtures (`fixtures.html`)

| Variable | Meaning |
|---|---|
| `day` | Selected date |
| `items` | Fixture dicts: `id/time/league/country/home/away/status/div/model_home/model_away/map_score` |
| `mapped` | Count with `div` set |
| `error` | Provider error string or `none` |
| `n_slips`, `w` | Form defaults |

### Match (`match.html`)

| Variable | Meaning |
|---|---|
| `catalog` | League metadata |
| `groups` | List of `(group_name, rows)`; row keys: `key/label/group/p/fair/odds/ev` |
| `error` | Validation/model error or `none` |
| `sel` | `{league, home, away}` current selection |

### Picks (`picks.html`)

| Variable | Meaning |
|---|---|
| `rows` | Pick dicts with CLV: `day/league/home/away/market_key/price/book/model_p/fair_p/edge/status/no_bet/reason/ref_price/ref_phase/odds_clv/novig_clv/won` |
| `summary`, `summary_all` | BET only vs BET+TRACK: `n/hit_rate/roi/odds_clv/novig_clv/beat_close` |
| `strata` | `{n, min_n, by_league, by_market, by_odds}`; each stratum has `group/n/clv_n/odds_clv/odds_clv_ci/novig_clv/roi/verdict` |
| `include_track` | Checkbox state |
| `errors` | Collector/refresh messages |

## Visual direction and design system

Aim for a **calm, credible sports-analytics dashboard**, not a flashy betting site. The
product's central claim is honesty about uncertainty, so the UI should make uncertainty,
sample size, and TRACK status visually obvious rather than hiding it.

Suggested tokens:

| Token | Suggested value | Use |
|---|---|---|
| `--bg` | `#f4f7fb` | Page background |
| `--surface` | `#ffffff` | Cards/tables |
| `--ink` | `#162033` | Primary text |
| `--muted` | `#60708a` | Secondary text, `.muted` |
| `--line` | `#dce3ec` | Borders |
| `--accent` | `#2563eb` | Links, focus rings, active nav |
| `--good` | `#0f9d58` | `.pos`, BET, positive CLV |
| `--warn` | `#b7791f` | `.warn`, weak mapping, stale data |
| `--bad` | `#d93025` | `.neg`, negative ROI |
| `--radius` | `10–14px` | Cards/inputs |
| `--shadow` | `0 1px 3px rgba(16,24,40,.08)` | Subtle elevation |

Typography: system UI stack; monospace for league codes, market keys (`O2.5`, `1X`), and
slip picks. Use an 8px spacing grid. Keep tables dense but readable; use sticky headers and
horizontal scroll wrappers for wide tables. Prefer inline SVG icons over emoji, except the
existing `⚠` stale-data marker which must retain its meaning.

Page shell suggestion:

- Compact top bar with product name, one-line subtitle, and primary nav.
- Active nav link highlighted.
- Content max-width ~1500px for `/top` and `/picks`, ~1200px for `/fixtures`, ~760px for
  `/match`, ~1150px for home.
- Footer with the honesty note: model is not proven against closing odds; small samples
  are inconclusive; stake only what you can afford to lose.

## Page-by-page decoration brief

### Home

- Turn the predict form into a clean "Match inputs" card with labelled columns.
- Style the `+ Add match` and `×` row buttons as clear, accessible controls.
- Present `Predictions`, `Top slips`, and `Data` as separate cards/sections.
- Highlight the chosen 1X2 cell with `.pick`, but keep percentage text exact.
- Make stale data rows visibly amber using the existing `⚠`.
- Data table: show `Matches`, `Seasons (last)`, `Last match`, `Odds` as scannable columns.
- Backtest report: group the many tables under subheadings; keep `Value-betting verdict`
  prominent and colour it by `pos/neg/muted` exactly as the template does.
- Keep the long methodology footnotes visible; style them as muted details, not hidden.

### Top picks

- Make the control bar a filter card with small labels above inputs.
- Keep `available` and "odds fetched only for N" as a subtle status chip.
- Ranking table: sticky header, zebra rows, and a distinct BET pill in cell 15; TRACK rows
  should be visibly de-emphasised via `.track`, not removed.
- Keep EV/Edge colours tied to the existing conditions; do not change thresholds.
- Put `Staking scenarios` in its own card with a clear "illustrative only" badge.
- The `unpriced` note should look like an informational banner, not an error.
- Do not add columns or reorder the 18 cells.

### Fixtures

- Date + mapping summary in a top card.
- League filter, mapped-only, select-all, slips, weight, and predict button in a toolbar.
- Show `mapped` count as a green/blue chip and `other leagues/divisions` as muted.
- Fixture table: keep unmapped rows clearly disabled and greyed; weak mappings
  (`map_score < 0.8`) amber via `.warn`.
- Preserve checkbox behaviour: preselect mapped, disable unmapped, deselect hidden rows.
- Add a visually clear legend: "mapped = selectable", "not in CSV model = disabled".
- Do not paginate away rows; tests expect all rows in the DOM.

### Match value finder

- Use a narrow, focused layout: selection card → market groups → calculate button.
- Group headings (`1X2`, `Double chance`, `Over/Under`, `BTTS`, corners, cards) as cards.
- Highlight EV ≥ +5% via `.pick`; keep blank EV cells blank, never `0%`.
- Keep the warning footnote that the model did not beat closing odds on 1X2.
- Keep `#L/#H/#A` and the `CATALOG`/`SEL` JS intact.

### Pick log

- Action buttons in a primary toolbar; collector message shown as an info banner.
- Performance summary: two-row comparison card (`BET only`, `BET + TRACK`) with small
  sample-size callouts.
- Stratified CLV: three compact tables; verdict column gets `pos/neg/muted` badges.
- Make `inconclusive (N<30)` visually explicit, e.g. grey pill with an info icon.
- Logged picks table: TRACK rows de-emphasised via `.nobet`; `close` reference phase
  highlighted more strongly than `latest`.
- Do not reorder the 17 cells or change status/reference words.

### Backtest

This report lives inside `index.html`; style it as an evaluation dashboard.

- Lead with a "Backtest result" card containing accuracy, CI, log loss, verdict, and
  locked holdout.
- Separate the following tables into clearly titled cards:
  confidence buckets, market blend, ROI by threshold, price-bucket calibration,
  stratified value bets, per-market calibration, corners/cards models.
- Keep `95% CI`, `locked holdout:`, `Calibration by closing-price bucket`, and
  `Stratified value bets` headings/text visible for tests and honesty.
- Negative ROI cells must stay red; `inconclusive` must stay muted, never green.
- Keep the bootstrap caveat text: match-level resampling underestimates correlated blocks.

## Interaction, states, and accessibility

Required states to design for:

- Empty: no picks logged, no market rows, no backtest data, no fixture rows.
- Loading/cold: `/top` can take ~28s on a cold cache; do not add blocking animations or
  spinners that hide content.
- Error: `.err` for genuine issues only.
- Warning: `.warn` for weak mapping/staleness; `unpriced` for provider-limit gaps.
- Success/info: reload and collector messages are informational.
- Disabled: unmapped fixture checkboxes.
- Selected: `.pick` cells and checked fixture rows.

Accessibility requirements:

- Keep every `<label for>` associated with its input.
- Maintain visible focus rings; use `:focus-visible`.
- Use sufficient contrast for muted text; do not rely on colour alone for BET/TRACK.
- Buttons need clear accessible names; tests use regex matches on their text.
- Tables need `<thead>/<tbody>` if refactored; do not remove header text.
- Preserve `lang="en"` and viewport meta.
- Avoid auto-refresh or JS that changes form values unexpectedly.

Jinja caution: use lowercase `none` in comparisons (`is not none`). `is not None` has
previously caused HTTP 500. Available filters include `pct`, `round`, `int`, `urlencode`,
`tojson`, `capitalize`, and `safe`.

## Technical constraints

- Python 3.12-slim image; no Node build step for the app itself.
- Templates are baked into the Docker image; rebuild after edits.
- Compose mounts `FOOTBALL-DATA/` read-only at `/app/data`.
- No external assets; everything must work offline.
- Vanilla JS only. Existing inline scripts must continue to run.
- Playwright runs against `http://127.0.0.1:8000` and takes screenshots into `artifacts/`.
- Keep DOM IDs/classes and table column counts listed above; tests depend on them.
- Do not log or render environment values. `.env` is excluded by `.gitignore` and
  `.dockerignore`.

## Files Claude should edit

Preferred:

- `app/templates/base.html` (new shared shell/CSS/nav/footer).
- `app/templates/index.html`
- `app/templates/top.html`
- `app/templates/fixtures.html`
- `app/templates/match.html`
- `app/templates/picks.html`

Avoid unless explicitly approved:

- `app/main.py` — only if adding a static mount becomes unavoidable.
- Any file under `app/model.py`, `app/data.py`, `app/providers.py`, `app/betting.py`,
  `app/pricing.py`, `app/evaluation.py`, `app/store.py`, `app/closer.py`.
- `tests/` — do not weaken tests to make design changes pass.

## Validation checklist

Run from the project root:

```sh
docker compose up --build -d
docker cp tests footy-predictor:/app/tests
MSYS_NO_PATHCONV=1 docker exec footy-predictor python -m unittest discover -s tests -p 'test_*.py'
npx playwright test tests/live_smoke.spec.js --workers=1 --reporter=line
```

Expected:

- Unit tests: 48 passed.
- Playwright: 12 passed.
- Home page visual screenshot: `artifacts/home.png`.
- Top picks: 5 rows, 18 cells each, no `.err`.
- Fixtures: >800 rows, mapped preselected, unmapped disabled, filters work.
- Picks: 17 cells per logged row, `inconclusive (N<30)` visible.
- Backtest: CI, locked holdout, calibration, and stratification headings visible.
- API counter unchanged; no fresh API calls triggered by decoration.

## Definition of done

- All five pages share one coherent visual language.
- Navigation and headings remain recognisable and test-compatible.
- Tables are readable on desktop and horizontally scrollable on mobile.
- BET/TRACK, positive/negative, warning/muted semantics are preserved.
- No secrets, no CDNs, no business-logic changes, no weakened tests.
- Both test commands pass and updated screenshots are produced.
