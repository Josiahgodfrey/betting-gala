# Football Betting Markets Beyond 1X2, Data Constraints, and What a Small Analysis App Should Add First

Research date: 29 November 2026. Scope: licensed-bookmaker context only; no keys/secrets included. Source-quality note: the config's WebSearch tool returned HTTP 402, so discovery used DuckDuckGo/Bing HTML plus direct URLs. Some pages could not be fetched (API-Football pricing/docs 403, mrmega, ProTipster, ScienceDirect, some Reddit pages); where a claim rests only on a search-result snippet, it is explicitly labelled **snippet only** and treated as lower confidence. Community/operator content is treated as opinion, not verified fact.

## 1. Which markets are widely available and analysable, and which are hard or heavily margined?

### Takeaway
The broadly available, backtestable markets are 1X2, over/under (including quarter lines), BTTS, Asian handicap and double chance; those are the markets that historical-odds products actually sell with opening/closing prices. Correct score, HT/FT, corners, cards and especially player props require extra event/player data, are thinner or more referee/lineup-dependent, and should not be treated as equally validateable.

### Cited Findings
- A 2026 historical-odds product lists the markets it supplies across 1,000+ competitions as 1X2, over/under (all lines, including quarter lines), BTTS, Asian handicap and optional double chance, with opening and closing prices per bookmaker, plus no-vig consensus and line movement — notably, player-prop and card-line markets are not in its market list — [Apify sports-odds-lab actor](https://apify.com/sports-odds-lab/football-odds-results).
- The same provider says it has checked 380 Premier League 2024/25 matches against the free reference dataset football-data.co.uk, with 100% agreement on bet365 closing 1X2 and O/U 2.5 prices, and 93–95% agreement on shots, shots on target and corners (the remainder differing by ±1 because providers count slightly differently) — [Apify actor README](https://apify.com/sports-odds-lab/football-odds-results). Vendor self-check, not independent audit.
- football-data.org's free tier includes fixtures, schedules, league tables and delayed scores for 12 competitions, but lineups/subs, goalscorers, bookings/cards and squads appear only in paid tiers; corners, cards, shots, fouls and possession are in a separate €15/month statistics add-on, and its €15/month odds add-on covers only pre-match home/draw/away odds — [football-data.org pricing](https://www.football-data.org/pricing).
- Corners, penalties and cards are described as popular alternative markets focused on specific match events rather than the final score; available guides emphasise event-count analysis, referee and match-context factors (**snippet only**, full article could not be fetched) — [ProTipster academy](https://www.protipster.com/strategy/corner-betting-tips-or-protipster-academy-3145).
- Player-prop guides frame shots/goals/assists props as requiring shots, xG/xA and role/minutes data and describe props as among the highest-margin football markets (**snippet only**, lower-quality commercial guide) — [Kiqiq player props guide](https://kiqiq.com/guides/player-props-betting-strategy).
- A commercial analytics vendor claims Opta-level shots, tackles, cards and corners for players in 115+ leagues with fair odds on lines; this is a product claim, not an independent benchmark — [FootyMetrics](https://www.footymetrics.com/).

### Inferences
- For a small app, "widely available + analysable" roughly equals markets whose outcomes are functions of match goals (1X2, totals, BTTS, AH, double chance) plus count markets where historical corner/card data can be bought. Player props and HT/FT/correct score are lower priority because they need player-level, lineup, or minute-by-minute state data that free feeds do not provide.
- The current app's unvalidated corner/card count model is exactly the case where a plausible statistical model can exist without any way to grade it. football-data.org's statistics add-on or a low-cost historical-odds dataset with corner counts would supply validation data; until then these lines should be display-only, not ranking signals.
- Correct score and HT/FT are natural extensions of a fitted score-matrix model (no new data needed for the *model*), but no reliable source was found giving their typical retail margins or comparative efficiency; treat them as model extensions, not proven edge markets.

### Gaps
- No authoritative, comparable margin table was found for correct score, HT/FT, first goalscorer, corners and cards across bookmakers in 2026; most results were SEO/operator content.
- No reliable primary source was retrieved on relative bookmaker limits, grading disputes or void rules for player props and cards.

## 2. Asian handicaps and alternative goal lines vs 1X2: pricing, usefulness, and why serious bettors prefer them

### Takeaway
Peer-reviewed evidence supports the core practical claim: Asian handicap prices are less biased and more informative than 1X2 prices from the same books on the same matches, with no favourite-longshot bias in AH but substantial bias in 1X2. Two-way lines, quarter-ball push/half-win mechanics, lower margin and easier line-movement reading explain practitioner preference.

### Cited Findings
- Hegarty and Whelan, *International Journal of Forecasting* (2025), "Forecasting Soccer Matches with Betting Odds: A Tale of Two Markets", studied the same matches and bookmakers and concluded AH prices differ systematically from 1X2; AH has no favourite-longshot bias (average return does not depend on win probability) whereas 1X2 has substantial favourite-longshot bias (longshots have much lower average returns) — [Karl Whelan summary](https://www.karlwhelan.com/sports-betting-asian-handicap-vs-1x2/); [journal article](https://www.sciencedirect.com/science/article/pii/S0169207024000670).
- The same source's stated practical advice: "Asian Handicap bets on soccer have lower margins and their prices are better indicators of the underlying probabilities than the odds from typical 1X2 bets" — [Karl Whelan](https://www.karlwhelan.com/sports-betting-asian-handicap-vs-1x2/).
- AH is a two-outcome market (draw eliminated by a handicap) with quarter lines that split the stake and can produce push or half-win/half-loss settlement; this is described in an educational guide (**snippet only**) — [SportMotivation guide](https://sportmotivation.org/1x2-vs-asian-handicap-what-is-the-difference/).
- A betting education page gives typical AH margins of about 2–3% and says the two-outcome structure is why sharp bettors prefer it (**snippet only**, commercial source; treat the number as indicative, not universal) — [Oddsmint](https://oddsmint.com/asian-handicap-betting/).
- A practitioner-oriented 2026 article claims sharp bettors prefer AH because of lower margin, easier-to-read line movement, and because sharp books specialise in it (**snippet only**, opinion) — [The Edge Report](https://www.theedgereport.bet/en/news/asian-handicap-explained-2026).
- Historical-odds tooling explicitly treats the AH "main line" as the consensus line closest to 50/50 and reports the main line at open and close; a moved main line is described as "a strong market signal" — [Apify actor README](https://apify.com/sports-odds-lab/football-odds-results).
- The same historical dataset supplies AH lines from 2008/09 and consensus fair probabilities with the bookmaker margin removed, enabling comparison of a model's predicted goal margin against a de-margined market line — [Apify actor README](https://apify.com/sports-odds-lab/football-odds-results).

### Inferences
- For a Dixon-Coles-style goals model, AH is a better *diagnostic* than 1X2: both AH and O/U are direct functions of the fitted score matrix, but AH is a two-way price with lower vig and less bias, so model-vs-market disagreement is easier to interpret.
- Alternative O/U lines (e.g. 2.25, 2.75) and AH quarter lines require explicit push/split-stake settlement code. Without that, a model can appear to find edges that are artefacts of incorrect settlement.
- Line shopping matters more in low-margin markets: a smaller raw price difference can flip sign once each book's margin is removed. A no-vig consensus therefore belongs in any tool that compares model probability to offered odds.

### Gaps
- No fetched primary source quantified a universal AH-vs-1X2 margin ratio for 2026; the academic paper establishes quality of prices, not a single current margin figure.
- No direct evidence was found on how much HT/FT or correct-score prices differ from a score-matrix-implied fair price in current retail markets.

## 3. In-play betting: what it needs and what blocks a small tool

### Takeaway
In-play betting needs timestamped live scores/events *and* a fast, timestamped odds feed; the practical barriers are data delay, polling cost, rapid repricing and market suspension. Free/low-cost football APIs generally provide delayed or pre-match-only odds, so genuine in-play analysis is a paid-data problem.

### Cited Findings
- A historical-odds API records in-play prices with per-sportsbook timestamps and change types; in-play market IDs must be requested explicitly on the full-history route, i.e. in-play is a distinct data product rather than an automatic part of pre-match odds — [TheRundown historical odds API](https://therundown.io/historical-odds-api).
- That provider's published odds delays are 5 minutes on Free, 60 seconds on Starter, 30 seconds on Pro and real time on Ultra; Free includes only three books and delayed pre-match main lines — [TheRundown API](https://therundown.io/historical-odds-api).
- The same provider says its free key has no history access, and in-play support on Starter is delayed; real-time REST/WebSocket-style access is an Ultra-tier capability — [TheRundown API](https://therundown.io/historical-odds-api).
- A competitor's 2026 review states API-Football's standard odds endpoint is pre-match only and updated roughly once a day (with a recommended one call per day), that live scores are delivered by REST polling at roughly 15-second intervals, and that there is no WebSocket — [GOAL API comparison](https://goal-api.com/blog/api-football-alternative). Competitor source; verify against the vendor's own docs before relying on it operationally.
- In-play infrastructure descriptions identify match-event feeds, odds engines that reprice, and market suspension as core components (**snippet only**, vendor blog) — [GammaPlus live betting guide](https://www.gammaplus.io/blog/live-betting-infrastructure-guide/).
- The UK Gambling Commission's definition of courtsiding was quoted as a spectator using/passing on real-time information to bet before an operator or exchange adjusts odds (**snippet only**, secondary source quoting the regulator; primary UKGC page not retrieved) — [BettingAppIndex](https://bettingappindex.com/blog/live-betting-latency-2026).

### Inferences
- With a free API-Football tier of 100 requests/day and 10 requests/minute, polling multiple live matches for prices is not viable; even a single-match live experiment would consume the daily budget quickly.
- Delayed live data is usable for *research* (e.g. how prices react to goals) but not for proposing actionable in-play bets, because the same event that moves the model's estimate will already have moved the market.
- In-play should be the last major capability added, behind pre-match market expansion, odds history and validation. It requires different architecture (streaming/push, event-time alignment, suspension handling) rather than just another endpoint.

### Gaps
- No primary regulator guidance on in-play consumer risk was successfully retrieved; the courtsiding quotation is second-hand.
- No independent measurement was found of how many seconds/milliseconds a given free football API trails a bookmaker's in-play price.

## 4. Accumulators/multiples: pricing and why the value proposition is poor

### Takeaway
Accumulator odds multiply, so headline odds look large, but every leg's bookmaker margin compounds multiplicatively; a small per-leg disadvantage becomes a much larger one across a 4–10 leg slip. This is arithmetic, but published worked examples from betting-education sites support the framing.

### Cited Findings
- An operator education guide states that acca odds multiply and the bookmaker margin compounds across legs (**snippet only**, page fetch failed) — [MrMega accumulator guide](https://www.mrmega.com/en-gb/sport/guides/acca-betting/).
- A worked guide states that a 6% margin per leg means a 1-unit bet is worth about 0.94 units in EV terms, and that the cost is paid on every leg (**snippet only**) — [Kiqiq accumulator guide](https://kiqiq.com/football/accumulator-betting-explained).
- Another worked example says a 5% margin per single becomes about 18.5% on a four-fold (**snippet only**) — [BetCalc365](https://betcalc365.com/blog/bookmaker-margin-football-accumulators).
- Educational descriptions confirm that each leg must win and that void legs are settled differently, with overround figures reported across bookmakers (**snippet only**) — [RaceWatch](https://race.watch/learn/betting/doubles-trebles-and-accumulators).
- No regulator/consumer-protection guidance specifically on multiples was retrieved during this research; this is a source gap, not evidence that none exists.

### Inferences
- If each leg's offered price is fair price × (1 − margin fraction), the accumulator's expected return is the product of those factors; e.g. five legs at 5% each return about 0.95^5 ≈ 0.77 units per 1 staked at fair probabilities. This is the mechanism behind the cited 18.5% four-fold figure and is why headline odds are misleading.
- An analysis app can add value cheaply by showing per-leg margin, compounded margin/effective EV, and the required true-probability uplift for an acca to break even. It should warn that correlated legs (e.g. same match, related player/card/corner props) invalidate naive independence assumptions; this is an inference from probability theory, not a sourced 2026 statistic.
- Accumulators should be a reporting/education feature, not a core ranking feature: they do not create new information, they transform existing per-leg edges (usually unfavourably).

### Gaps
- No primary UK/EU regulator guidance on accumulator marketing or compounded margin was found with the available search tools.
- No sourced 2026 data on typical margins for bet builders/correlation-adjusted multiples was retrieved.

## 5. Odds history and line movement: how to obtain them and how bettors use open-to-close movement

### Takeaway
Odds history is obtainable either by self-recording daily snapshots (cheap, slow to accumulate) or by paying for timestamped historical feeds; free general football APIs generally do not provide it. Bettors use opening-to-closing movement as a market-consensus signal and closing line value (CLV) as a benchmark for whether their own price beat the market.

### Cited Findings
- TheRundown's historical API records every open, price move, close and reopen per book/market/line with timestamps and a main-line flag; it covers 25+ books and explicitly serves opening and closing snapshots plus per-sport daily openers/closers — [TheRundown](https://therundown.io/historical-odds-api).
- Its pricing: Free has no history; Starter is $69/month with a 7-day history window; Pro $249/month with 30 days; Ultra $599/month with 90 days; higher tiers extend to unlimited. Pro and above include opening/closing lines. Data-point billing applies — [TheRundown](https://therundown.io/historical-odds-api).
- The same provider says a sharp book's close (e.g. Pinnacle) is a common reference for CLV, and that free/Starter keys are for internal/personal use while commercial end-user display starts on Pro; history may be kept while subscribed but resale/sharing requires an agreement — [TheRundown](https://therundown.io/historical-odds-api).
- A low-cost alternative is a pay-per-match historical dataset: $5 per 1,000 matches on Apify's free plan (less on higher plans), with a free sample dataset, opening/closing prices for up to ~120 book listings for 1X2/O/U/BTTS/AH, no-vig consensus, line movement in percentage points, and history back to the mid-2000s for major leagues. It states that data comes from publicly available Flashscore information and is not affiliated with Flashscore or bookmakers — [Apify actor](https://apify.com/sports-odds-lab/football-odds-results).
- That dataset's stated use cases include training on closing-line probabilities, calculating CLV, finding "steam" moves between open and close, and building one's own history by scheduling daily runs — [Apify actor](https://apify.com/sports-odds-lab/football-odds-results).
- The Odds API states historical odds are available as snapshots from 6 June 2020 at 10-minute intervals for featured markets (**snippet only**; direct fetch failed) — [The Odds API](https://the-odds-api.com/historical-odds-data/).
- OddsPortal-type comparison sites exist, but no accessible, citable API documentation for them was retrieved; do not assume free programmatic access.

### Inferences
- For the evaluated app, the lowest-friction path is to start recording pre-match odds snapshots itself (current API-Football odds endpoint, timestamped) and compute an opening-to-latest move. That creates a proprietary history at zero extra API cost, though it takes weeks/months to become useful and lacks a sharp-book reference.
- Once enough snapshots exist, log CLV on every generated pick: the difference between the price/model probability at bet time and the latest/no-vig closing price. This directly addresses the absence of any outcome benchmarking in the current app.
- Opening-to-closing movement is best used to *condition* model picks (e.g. flag large moves, compare model direction with market direction), not to replace the model; the cited sources describe it as a signal/reference, not as a guarantee of profit.

### Gaps
- No free, licence-clear, multi-book historical odds API with deep history was verified; the cheapest verified option was pay-per-match via Apify, and the verified free tier from TheRundown had no history.
- No quantified success rate for "follow the opening-to-closing move" strategies was found in reliable literature.

## 6. Realistic free/low-cost API options and limits in 2026

### Takeaway
The current app's API-Football free tier is adequate for fixtures and a small daily pre-match pull but not for in-play, deep history or in-season lineups at scale. football-data.org's free tier is similar for fixtures but has no odds and delayed scores; low-cost odds-history options exist as pay-per-match data rather than free APIs.

### Cited Findings
- football-data.org official policy: unauthenticated clients get 100 requests/24 hours and only area/competition lists; registered clients get 10 requests/minute on Free, 30 on Standard, 60 on higher plans — [football-data.org API policies](https://docs.football-data.org/general/v4/policies.html).
- football-data.org official pricing: Free (€0) = 12 competitions, delayed scores/schedules, fixtures, tables, 10 calls/min; paid tiers from €12 (live scores) to €199 (100 competitions, 120 calls/min); lineups/subs, goalscorers, bookings/cards and squads start at €29; odds add-on €15 for 40 competitions with pre-match home/draw/away only; statistics add-on €15 covers corners, free-kicks, shots, cards, possession, fouls etc — [football-data.org pricing](https://www.football-data.org/pricing).
- API-Football's free tier is reported by a competitor as 100 requests/day, 10 requests/minute, all endpoints available, with odds pre-match/updated roughly daily and no WebSocket; this confirms the limit stated in the app context, but the official pricing page returned 403 when fetched — [GOAL API comparison](https://goal-api.com/blog/api-football-alternative); [API-Football pricing (fetch failed)](https://www.api-football.com/pricing/).
- TheRundown Free plan: $0, 5-minute odds delay, 20,000/day and 200,000/month data points, three books, internal/personal use, no history — [TheRundown](https://therundown.io/historical-odds-api).
- Apify actor: $5 per 1,000 matches on the free plan, per-match billing, includes opening/closing odds, consensus, xG and event data; xG coverage stated as 2023-24 onward in the big five leagues and 2025-26 for most others; shots/corners from 2013-14; cards in older seasons — [Apify actor](https://apify.com/sports-odds-lab/football-odds-results).
- The same actor reports 78% of men's senior matches priced with a median 25 bookmaker brands on a sampled day, and 100% of top divisions/national cups in that sample — vendor-measured coverage, not independent audit — [Apify actor](https://apify.com/sports-odds-lab/football-odds-results).
- No verified free xG API was found; xG appears in the paid/low-cost historical dataset and in some commercial products, while football-data.org's free tier offers neither xG nor player-level stats — [Apify actor](https://apify.com/sports-odds-lab/football-odds-results); [football-data.org pricing](https://www.football-data.org/pricing).

### Inferences
- For this app: keep API-Football for fixtures/results/lineups/odds, use the existing 16 CSV leagues as the statistical backbone, and avoid adding endpoints that consume the 100/day budget without changing decisions.
- If a budget opens, the first paid purchase with the biggest modelling payoff is historical odds with opening/closing prices and no-vig consensus (Apify-style per-match purchase or a trial of a proper odds API), not live in-play data.
- Second paid purchase would be corner/card historical counts to validate the existing count model; football-data.org's €15/month statistics add-on or the Apify dataset both cover corner counts, but licensing/use terms should be checked before storing/redistributing.
- Any provider switch should be hidden behind a thin adapter layer (normalised match/odds types) because response shapes and market naming differ across vendors; this is a design inference from the endpoint differences documented in the GOAL API comparison.

### Gaps
- Official API-Football documentation could not be fetched (403), so its exact 2026 odds-market list and update cadence rest on a competitor's account plus search snippets.
- No verified 2026 pricing/rate-limit sheet was retrieved for SportMonks, StatsBomb, OddsPortal or football-data.co.uk; football-data.co.uk is referenced only as a well-known free reference dataset inside the Apify README.

## 7. Common missing capabilities in home-built models, and the priority order for this app

### Takeaway
Practitioner discussion repeatedly identifies data plumbing and backtest discipline — not model family — as the main gaps: timestamped historical odds, line movement, missing data/scraping, and backtests that accidentally use information unavailable at decision time. For this app, the highest-value next step is a price/margin and closing-line layer around the existing Dixon-Coles model, not more exotic markets.

### Cited Findings
- A third-party summary of r/algobetting says community time goes more to data problems (where to get historical odds, handling line movement, missing data, scraping) than to modelling, and that backtesting mistakes are a recurring theme (**opinion summary of community discussion; fetched page failed, snippet only**) — [Sportsbooks.ag r/algobetting summary](https://sportsbooks.ag/reddit/algo-betting-subreddit/).
- A backtesting guide states that the most damaging mistakes give the model information, flexibility or prices it would not have had at real decision time, and recommends timestamping every feature and quote, fitting transformations in chronological folds, locking a final test period, and simulating the actual market, stake, margin and availability (**snippet only**) — [The Wager Theorem](https://thewagertheorem.com/backtesting-sports-betting-model-mistakes/).
- A practitioner-oriented guide warns about overfitting in betting models and recommends professional validation techniques (**snippet only**) — [Predictology](https://www.predictology.co/blog/7-mistakes-youre-making-with-overfitting-betting-models-and-how-to-fix-them/).
- Squad news, lineup rotation and recent form are repeatedly called out as necessary pre-match checks in betting-advisor content (**snippet only**, low-quality commercial source) — [Soccer Expert Advisor](https://soccerexpertadvisor.com/business/10-mistakes-to-avoid-in-soccer-betting/).
- The app context supplied by the coordinator: current coverage is 1X2, double chance, O/U 0.5–3.5 and BTTS/NBTTS from a Dixon-Coles model on 16 CSV leagues; corner/card lines come from a count model with no historical corner/card data to validate; live API-Football odds include corners/cards/AH but are unused for ranking; there is no odds history and no in-play data. These are context statements from the assignment, not externally sourced facts.

### Inferences (prioritised recommendations)
1. **Add a price-quality layer using odds already in the app — first priority.** Parse the existing API-Football odds for all offered markets, compute per-book overround and a no-vig consensus, and separate "model says X" from "market says Y after margin". This directly exploits the AH evidence (lower margins, less bias, better probability signal) and needs no new data vendor or extra requests if the odds payload is already fetched — [Karl Whelan](https://www.karlwhelan.com/sports-betting-asian-handicap-vs-1x2/); [GOAL API comparison](https://goal-api.com/blog/api-football-alternative).
2. **Start a timestamped odds-history store immediately — second priority.** Persist every pre-match snapshot (timestamp, book, market, line, price) to build opening-to-latest movement and CLV. Free to start within existing limits; deep multi-book history can later be bought — [Apify actor](https://apify.com/sports-odds-lab/football-odds-results); [TheRundown](https://therundown.io/historical-odds-api).
3. **Extend the score-matrix model to AH, alternative O/U lines, correct score and HT/FT, with correct push/split settlement.** This is cheap relative to new data acquisition and makes the current unused AH odds actionable; flag correct score/HT/FT as model estimates until margin-calibrated — [Apify actor](https://apify.com/sports-odds-lab/football-odds-results); [SportMotivation guide](https://sportmotivation.org/1x2-vs-asian-handicap-what-is-the-difference/).
4. **Validate or suppress the corner/card count model.** Obtain historical corner/card counts (paid add-on or low-cost dataset) and run a locked chronological out-of-sample test; until then, keep those lines out of rankings — [football-data.org pricing](https://www.football-data.org/pricing); [Apify actor](https://apify.com/sports-odds-lab/football-odds-results); [The Wager Theorem](https://thewagertheorem.com/backtesting-sports-betting-model-mistakes/).
5. **Add accumulator diagnostics later.** Show per-leg and compounded margin and break-even probability uplift; do not build acca "value" claims on independent-leg assumptions involving correlated events — [Kiqiq accumulator guide](https://kiqiq.com/football/accumulator-betting-explained); [BetCalc365](https://betcalc365.com/blog/bookmaker-margin-football-accumulators).
6. **Defer player props and in-play to last.** Props need player/lineup/shot/xA data absent from free tiers; in-play needs fast timestamped feeds the current free tier cannot supply — [football-data.org pricing](https://www.football-data.org/pricing); [TheRundown](https://therundown.io/historical-odds-api); [GOAL API comparison](https://goal-api.com/blog/api-football-alternative).

### Gaps
- No source-backed ranking of which single feature most improves a small football model's betting performance was found; the priority order above is an inference from evidence quality, data availability and the app's stated state, not a measured outcome.
- Direct practitioner threads (Reddit r/SoccerBetting, r/algobetting) could not be fetched in full; the practitioner findings rely on third-party summaries and snippets and should be read as opinion.
