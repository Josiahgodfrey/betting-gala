# Predictive features beyond a time-decayed Dixon–Coles goals model: 2026 briefing

## Scope and standard used here

This briefing is about **signal that could plausibly be added on top of the existing app's time-decayed Dixon–Coles model**, which currently uses only historical goals/results from football-data.co.uk CSVs and has no xG, lineups, injuries, rest, travel, weather, referee, or odds-movement features. Recommendations are separated into **established findings** (peer-reviewed, replicated, or directly documented) and **more tentative/opinionated judgements** (operator/community material or inference from a narrower study).

Two cross-cutting cautions matter throughout:

* Public match data sources often have licensing, freshness, history, or point-in-time limitations, and some are loose scrapers rather than official feeds. Treat them as research conveniences, not clean production inputs ([StatsBomb Open Data README](https://raw.githubusercontent.com/statsbomb/open-data/master/README.md); [football-data.org pricing](https://www.football-data.org/pricing); [football-data.org quickstart](https://www.football-data.org/documentation/quickstart)).
* A feature being interesting in a paper is not the same as it beating a market or a strong goals model out of sample. Any candidate below should be tested as an **increment** over the current baseline using pre-match snapshots and time-respecting validation. Vanity accuracy is inadequate: another football-data-mining review warns that poor data dredging and inappropriate validation lead to misleadingly high reported accuracies ([data-dredging review](https://doi.org/10.3390/data9060054); [multiple-comparisons discussion](https://doi.org/10.3390/data9080142)).

## 1. xG, shot quality, set pieces, and sequence features

### Key Takeaway

There is credible evidence that xG and shot/sequence context carry information beyond raw goal counts. The strongest case is not "replace Dixon–Coles with xG" but "use xG-derived attacking/defensive strength, shot volume/quality, and shot-sequence features as additional team-state covariates, with careful leakage control." The marginal gain is likely largest for team-level xG over multiple matches and for features that capture shot creation quality; set-piece and intricate sequence features are promising but more fragile and less likely to be worth early implementation.

### Cited Findings

* A PLOS One study evaluated xG models and their predictive utility. It aggregated shots, goals, "study xG," and StatsBomb xG per team/league over the **previous six matches**, then modelled match outcomes. It reports that its xG model had good predictive ability and that xG metrics were useful for prediction, but its outcome modelling used a six-match window, draws were around 25% and no draws were predicted, and expected shots on target were not explicitly modelled ([PLOS One xG study](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0282295)).
* A separate PLOS One event-sequence study used the events leading up to a shot, not just the shot event. It added an **advancement factor** and **player position column**, and found that including three preceding events plus the shot event improved ROC-AUC and lowered Brier score relative to using fewer events; a random-forest model performed better than published single-event-based models in that study ([PLOS One sequence study](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0312278)).
* StatsBomb Open Data provides free event-level data for selected competitions and includes matches, events, lineups, and some three-sixty data, but explicitly requires attribution if research/insights are published or shared ([StatsBomb Open Data README](https://raw.githubusercontent.com/statsbomb/open-data/master/README.md)).
* football-data.org's paid Statistic Add-On lists corners, free-kicks, goal-kicks, offsides, fouls, possession, saves, throw-ins, and shots on/off goal; this is a documented route to set-piece and shot-count style features, though it is a paid add-on ([football-data.org pricing](https://www.football-data.org/pricing)).
* Public/free xG sources are constrained: Understat was not reachable during this research effort, and StatsBomb's freely available data is selected rather than comprehensive ([Understat](https://understat.com/); [StatsBomb Open Data README](https://raw.githubusercontent.com/statsbomb/open-data/master/README.md)).

### Inferences

* For the current app, the most practical first xG upgrade is **team-level rolling xG for and against** (e.g., 6–10 matches, possibly decayed), plus shot volume and shot-on-target rates. This mirrors the six-match aggregation used in the PLOS xG predictive assessment while avoiding reliance on individual shot outcomes alone ([PLOS One xG study](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0282295)).
* Shot-quality features should be expressed as **relative to league/season baseline** and team strength of opposition, not raw totals, because xG scales with style, tempo, and opponent.
* Sequence features such as "number of preceding passes," "progressive carry/pass," and "shot preceded by cross/through ball" are plausible but should be tested only after basic xG features; the sequence paper's improvement came in shot-level modelling, and its transfer to match-result forecasting is not established ([PLOS One sequence study](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0312278)).
* Set pieces are probably worth a small, interpretable feature block (corners, free kicks, shots after set pieces) because they are obtainable from some paid APIs ([football-data.org pricing](https://www.football-data.org/pricing)); the evidence located here is availability-oriented rather than a demonstrated independent predictive lift.

### Gaps

* No exact effect sizes or out-of-sample improvements from the xG paper were extractable in a form safe to quote here, beyond its qualitative conclusion and modelling setup ([PLOS One xG study](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0282295)).
* The sequence paper's exact AUC/Brier values and whether the improvements were statistically robust across leagues/seasons still need extraction ([PLOS One sequence study](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0312278)).
* No reliable free, comprehensive, point-in-time xG source for all 16 existing leagues was confirmed.
* No citable study was located that isolates the incremental value of set-piece features over a goals/xG baseline.

## 2. Team news, injuries, lineups, rest, travel, congestion, and motivation

### Key Takeaway

This is the most plausible area for **genuine pre-match information advantage**, but also the hardest to productionise. Lineups and injuries can matter because they change the team that is actually playing, but the main public evidence found is a single ML paper rather than a settled consensus. Rest/congestion and travel/home advantage have peer-reviewed evidence, but reported effects are often small and context-dependent. Motivation remains difficult to quantify from public data.

### Cited Findings

* "Betting the system: Using lineups to predict football scores" analyses lineups with ML prediction models; the paper's abstract says it analyses the role of lineups in final scores, with submission/revision dates in 2022–2023 ([arXiv lineup paper](https://arxiv.org/abs/2210.06327)).
* A systematic review/meta-analysis of fixture congestion in male professional players defined congestion as two matches within 96 hours. It found forwards performed less high-intensity activity under congestion, away fixtures had reduced total distance and average velocities, and most reported effects were trivial or small ([PMC fixture-congestion review](https://pmc.ncbi.nlm.nih.gov/articles/PMC7846542/)).
* A Bundesliga study of 17,376 matches from seasons beginning 1964–2020 found home advantage existed both historically and recently (`p < 0.01`), existed even for negligible travel distances (`p < 0.01`), and that home advantage and the influence of distance decreased over decades (`p < 0.01`) ([PMC travel/home-advantage study](https://pmc.ncbi.nlm.nih.gov/articles/PMC8656141/)).
* football-data.org's Free tier includes delayed scores/fixtures/schedules and league tables with 10 calls/minute; its Advanced tier adds live scores, line-ups/substitutions, scorers, cards, and squads at €99/month and 100 calls/minute ([football-data.org pricing](https://www.football-data.org/pricing)).
* StatsBomb Open Data includes lineups alongside events for selected competitions ([StatsBomb Open Data README](https://raw.githubusercontent.com/statsbomb/open-data/master/README.md)).

### Inferences

* **Team-news/lineups** should be treated as a two-stage problem: (1) predict or observe the likely XI, and (2) reprice the match model from that XI. A practical implementation would store confirmed lineups when available and pre-match probable-XI proxies only when their source and timestamp are known.
* Expected lineup strength could be built from player-level off-ball/attack/defence ratings or prior contributions, but the cited lineup paper alone is not enough to justify a complex player model immediately; start with simple XI presence/absence and key-player omission flags.
* **Rest/congestion** is probably a modest feature, not a dominant one: the review's effects were mostly trivial/small, with some position- and venue-specific patterns ([PMC fixture-congestion review](https://pmc.ncbi.nlm.nih.gov/articles/PMC7846542/)). Add rest days, matches-in-last-7/14, and "away after short turnaround" cautiously.
* **Travel/home advantage** should not be reduced to raw kilometres: the Bundesliga evidence shows home advantage persists at negligible distances and has declined over time ([PMC travel/home-advantage study](https://pmc.ncbi.nlm.nih.gov/articles/PMC8656141/)). Keep the existing home parameter and add travel only as a small, season-aware interaction.
* **Motivation** is plausible (title race, relegation, dead rubber, cup rotation) but no citable, quantitatively reliable public source was found here. Encode only unambiguous cases and test them.

### Gaps

* Exact lineup-paper performance gains, dataset size, leakage controls, and whether lineups were known pre-match were not fully extracted ([arXiv lineup paper](https://arxiv.org/abs/2210.06327)).
* Injury data requires a dependable point-in-time historical feed; no such source was verified. Public Transfermarkt data exists but its terms need careful review ([Transfermarkt terms](https://www.transfermarkt.com/intern/anb)).
* The congestion review's exact meta-analytic effect sizes and heterogeneity by position/competition were not extracted ([PMC fixture-congestion review](https://pmc.ncbi.nlm.nih.gov/articles/PMC7846542/)).
* The exact season in which Bundesliga home advantage reversed/ceased in the travel study was not extracted ([PMC travel/home-advantage study](https://pmc.ncbi.nlm.nih.gov/articles/PMC8656141/)).
* No citable evidence was located for a robust, publicly obtainable motivation index.

## 3. Referee, weather, pitch, venue, and home advantage

### Key Takeaway

This category has some peer-reviewed and observational evidence, but the incremental signal over a strong team/goals model is likely small except in narrow conditions. Weather and referee effects are real enough to test, not real enough to trust without out-of-sample validation. Venue/pitch effects are less well covered by the sources obtained here.

### Cited Findings

* A Scientific Reports study analysed referee decisions and found evidence consistent with social pressure influencing decisions, including crowd-related effects on card decisions ([Scientific Reports referee-decision study](https://www.nature.com/articles/s41598-021-00784-8)).
* A PubMed-indexed weather study exists on the relationship between weather conditions and football match outcomes, but during this research only the bibliographic record was located, not the full text or effect estimates ([PubMed weather study](https://pubmed.ncbi.nlm.nih.gov/42926123/)).
* The Bundesliga travel/home study of 17,376 matches found robust home advantage and a decline in both home advantage and distance effects across decades ([PMC travel/home-advantage study](https://pmc.ncbi.nlm.nih.gov/articles/PMC8656141/)).
* A PMC study on environmental/contextual factors in football was also retrieved, but its exact contribution to outcome-prediction incremental value was not extracted ([PMC contextual study](https://pmc.ncbi.nlm.nih.gov/articles/PMC11474995/)).

### Inferences

* **Referee features** can be constructed as referee-level foul/card/penalty tendencies with heavy shrinkage, but should be introduced only if pre-match referee assignments are available reliably. The Scientific Reports evidence supports behavioural influence, not a guarantee of match-outcome predictive lift ([Scientific Reports referee-decision study](https://www.nature.com/articles/s41598-021-00784-8)).
* **Weather** features are most defensible for extreme conditions (heavy rain, wind, heat/cold) rather than small differences. The PubMed record alone is insufficient to choose functional form or magnitudes ([PubMed weather study](https://pubmed.ncbi.nlm.nih.gov/42926123/)).
* **Pitch/venue** may matter through surface, altitude, and crowd size, but no solid citable estimate was found here. If used, keep it as team/venue random effects or interactions rather than large hand-coded adjustments.
* Home advantage is already partially captured by the baseline home parameter; the literature suggests keeping it but testing interaction with era/competition rather than adding a raw travel term blindly ([PMC travel/home-advantage study](https://pmc.ncbi.nlm.nih.gov/articles/PMC8656141/)).

### Gaps

* Full text/effect sizes for the PubMed weather study were not obtained ([PubMed weather study](https://pubmed.ncbi.nlm.nih.gov/42926123/)).
* No exact referee-effect sizes or validated match-outcome lift were extracted from the Scientific Reports paper ([Scientific Reports referee-decision study](https://www.nature.com/articles/s41598-021-00784-8)).
* No reliable free historical referee-assignment source was confirmed.
* No citable evidence here quantifies pitch type or stadium effects after controlling for team strength and home advantage.
* The PMC contextual study's specific findings were not extracted ([PMC contextual study](https://pmc.ncbi.nlm.nih.gov/articles/PMC11474995/)).

## 4. Market signals

### Key Takeaway

Betting odds are the strongest single "external" signal discussed in the literature consulted, but they are also a benchmark that is hard to beat. For a betting tool, odds should be used primarily for **market calibration, closing-line evaluation, and detection of model edge**, not assumed to be a cheap feature that automatically improves profit.

### Cited Findings

* Existing notes in this research directory already cover bookmaker odds construction, favourite-longshot behaviour, and market efficiency; they should be treated as the canonical summary for those topics ([bookmaker odds notes](C:/Users/drmse/Documents/JOSIAH/betting-gala/research_notes/Football Betting Analysis Gaps/bookmaker_odds.md)).
* Existing coverage notes document market/data coverage constraints and prior conclusions about public feeds ([market coverage notes](C:/Users/drmse/Documents/JOSIAH/betting-gala/research_notes/Football Betting Analysis Gaps/market_coverage.md)).
* "Forecasting Soccer Matches With Betting Odds: A Tale of Two Markets" compares betting-market odds in two distinct markets for a large sample of European soccer matches; full quantitative conclusions were not extractable here ([MPRA paper page](https://mpra.ub.uni-muenchen.de/116925/index.html)).
* football-data.org's €15/month Odds Add-On covers 40 competitions and pre-match 1X2 odds ([football-data.org pricing](https://www.football-data.org/pricing)).
* The app currently receives live odds from API-Football's free tier; no API-Football pricing page was accessible directly during this research ([API-Football pricing attempt](https://www.api-football.com/pricing)).

### Inferences

* Research priority should be: (1) log every available pre-match and closing odds snapshot with timestamps and bookmaker, then (2) compare the Dixon–Coles model's predicted probabilities to the de-vigged market. This creates a proper evaluation baseline.
* Odds movement can be represented as opening-to-latest drift, latest-to-close drift, and disagreement across books, but this requires stored snapshots; live odds alone are insufficient.
* If the model cannot beat the closing line, adding complex features is unlikely to create betting edge unless they explain market mispricing.
* Market signals should be evaluated on **return/profit and calibration against closing odds**, not just log-loss on outcomes.

### Gaps

* Exact findings/numbers from the MPRA betting-odds paper were not extracted ([MPRA paper page](https://mpra.ub.uni-muenchen.de/116925/index.html)).
* API-Football pricing, coverage, rate limits, and odds-history terms were not directly confirmed due to HTTP 403 ([API-Football pricing attempt](https://www.api-football.com/pricing)).
* No confirmed free historical odds archive covering the app's 16 leagues with reliable timestamps was located.
* No source-backed conclusion was obtained about the incremental profitability of odds-movement features for this specific league set.

## 5. Public/free data sources: what is cheaply obtainable in 2026

### Key Takeaway

Free/cheap sources exist, but they split into (a) selected-event datasets useful for research, (b) limited public REST APIs, and (c) scraped public tables whose terms and point-in-time reliability require care. For production-quality features, a mix of one paid API tier plus free historical files is usually more realistic than a purely free stack.

### Cited Findings

* StatsBomb Open Data is free for research/genuine interest, covers selected leagues, and includes competitions, matches, events, lineups, and selected three-sixty; attribution is required if publishing/sharing research or insights ([StatsBomb Open Data README](https://raw.githubusercontent.com/statsbomb/open-data/master/README.md)).
* football-data.org Free tier is €0/month, covers 12 competitions, provides delayed scores/fixtures/schedules and tables, and allows 10 calls/minute; Advanced is €99/month; Pro is €199/month with 100 competitions and 120 calls/minute ([football-data.org pricing](https://www.football-data.org/pricing); [football-data.org quickstart](https://www.football-data.org/documentation/quickstart)).
* The football-data.org quickstart documents API access via an `X-Auth-Token` header and a base URL of `https://api.football-data.org/v4/` ([football-data.org quickstart](https://www.football-data.org/documentation/quickstart)).
* football-data.org's Odds and Statistic add-ons are each €15/month, with the odds add-on covering 40 competitions and the statistics add-on listing shot, foul, possession, corner, and card counts ([football-data.org pricing](https://www.football-data.org/pricing)).
* SportMonks has API documentation including rate-limit documentation, but detailed pricing/coverage was not confirmed here ([SportMonks docs](https://docs.sportmonks.com/v3/api/rate-limit)).
* FBref extraction is supported by the `worldfootballR` documentation, which describes functions for extracting FBref data ([worldfootballR FBref article](https://jaseziv.github.io/worldfootballR/articles/extract-fbref-data.html)).
* Understat was down when fetched directly ("We will come back soon"), so its live availability/coverage could not be confirmed here ([Understat](https://understat.com/)).
* Transfermarkt has published terms of use; use of its data should be checked against those terms ([Transfermarkt terms](https://www.transfermarkt.com/intern/anb)).
* football-data.co.uk's data page could not be fetched here, despite being the current app's data source ([football-data.co.uk data page](https://www.football-data.co.uk/data.php)).

### Inferences

* **Cheapest credible upgrade path**: keep football-data.co.uk for goals/results where already used, add StatsBomb Open Data for selected leagues to prototype xG/event features, and use football-data.org Advanced/Statistic/Odds add-ons only if broader league coverage and pre-match team-news/statistics are needed.
* For the app's 16 leagues, verify each source's league coverage before committing; football-data.org's 12/100-competition tiers and StatsBomb's selected-league model do not guarantee complete overlap.
* Scraped sources such as FBref/Understat/Transfermarkt are best treated as research inputs unless their terms, update cadence, and historical snapshots are acceptable.
* API keys are not needed in the briefing; use environment variables in any implementation and avoid committing credentials.

### Gaps

* football-data.co.uk page fetch failed; exact data dictionary, update cadence, and licence terms remain unconfirmed from direct source ([football-data.co.uk data page](https://www.football-data.co.uk/data.php)).
* SportMonks pricing, free-tier limits, competition coverage, odds/lineup coverage, and history depth were not confirmed ([SportMonks docs](https://docs.sportmonks.com/v3/api/rate-limit)).
* API-Football pricing/rate limits/coverage were blocked ([API-Football pricing attempt](https://www.api-football.com/pricing)).
* Understat coverage, licensing, and point-in-time availability were not confirmed ([Understat](https://understat.com/)).
* No complete 2026 price/coverage comparison across all relevant providers was obtained.

## 6. Data-quality traps and validation design

### Key Takeaway

The biggest practical risk is not lack of features; it is silent leakage, mismatched snapshots, stale leagues, team-name drift, survivorship/availability bias, and overfitting from repeated experiments. These are especially dangerous when adding event/lineup/odds data, because those feeds often update after kickoff or backfill correction.

### Cited Findings

* A data-mining review warns that poor data dredging and inappropriate validation lead to misleadingly high football prediction accuracies ([data-dredging review](https://doi.org/10.3390/data9060054)).
* A related discussion of multiple comparisons explains that testing many hypotheses inflates false-positive findings unless multiplicity is handled ([multiple-comparisons discussion](https://doi.org/10.3390/data9080142)).
* The current working context includes stale CSVs (e.g., Russia ending in August) and fuzzy team-name matching; these are known local data-quality issues rather than external literature findings.
* Understat's direct site was unavailable during this research, illustrating that scraped public sources can have availability risk ([Understat](https://understat.com/)).
* StatsBomb and football-data.org both state usage/rate/access constraints that can change how reproducible a feature pipeline is ([StatsBomb Open Data README](https://raw.githubusercontent.com/statsbomb/open-data/master/README.md); [football-data.org pricing](https://www.football-data.org/pricing)).

### Inferences

* Every new feature needs a **point-in-time contract**: the value must be reproducible using only data available before kickoff. Lineups, injuries, odds, and weather are particularly prone to leakage through backfills or post-match corrections.
* Use time-ordered backtests with walk-forward validation; do not randomly split matches if the goal is future prediction.
* Store raw snapshots and ingestion timestamps, not only final values. For odds, store bookmaker, odds type, timestamp, and whether it is opening/latest/closing.
* Normalize team names with stable IDs wherever possible; fuzzy matching is acceptable for presentation but dangerous for joins.
* Track coverage and missingness by league/season. A feature available for only a subset of leagues can create apparent improvement that is really a sample-selection artefact.
* Compare each feature block against the existing baseline using log-loss/Brier for probabilities and closing-line/ROI for betting decisions. Keep a holdout period untouched until the final design is fixed.

### Gaps

* The data-dredging and multiple-comparisons sources were only partially extracted; exact examples and recommended correction procedures still need full reading ([data-dredging review](https://doi.org/10.3390/data9060054); [multiple-comparisons discussion](https://doi.org/10.3390/data9080142)).
* No direct source was fetched for football-data.co.uk's own update/correction policy ([football-data.co.uk data page](https://www.football-data.co.uk/data.php)).
* No audit was performed here of the app's exact stale-league rows or team-mapping collisions; those remain local engineering tasks.

## Practical priority order

1. **Instrument odds properly first**: log pre-match odds snapshots and closing odds; evaluate the current model against the market ([bookmaker odds notes](C:/Users/drmse/Documents/JOSIAH/betting-gala/research_notes/Football Betting Analysis Gaps/bookmaker_odds.md)).
2. **Add team-level rolling xG for/against** where available, using a decayed or 6–10 match window with opponent/league normalisation ([PLOS One xG study](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0282295); [StatsBomb Open Data README](https://raw.githubusercontent.com/statsbomb/open-data/master/README.md)).
3. **Add rest/congestion and simple travel** as low-weight, well-regularised covariates, with home advantage kept and tested separately ([PMC fixture-congestion review](https://pmc.ncbi.nlm.nih.gov/articles/PMC7846542/); [PMC travel/home-advantage study](https://pmc.ncbi.nlm.nih.gov/articles/PMC8656141/)).
4. **Prototype lineups/injuries** only after a reliable point-in-time source exists; start with key-player availability rather than a full player-rating system ([arXiv lineup paper](https://arxiv.org/abs/2210.06327); [football-data.org pricing](https://www.football-data.org/pricing)).
5. **Test referee/weather/pitch/motivation** last, and only with strict shrinkage and temporally separated validation ([Scientific Reports referee-decision study](https://www.nature.com/articles/s41598-021-00784-8); [PubMed weather study](https://pubmed.ncbi.nlm.nih.gov/42926123/)).
6. Throughout, enforce the data-quality practices above; the literature explicitly warns that data dredging and multiple testing can manufacture apparent predictive success ([data-dredging review](https://doi.org/10.3390/data9060054); [multiple-comparisons discussion](https://doi.org/10.3390/data9080142)).
