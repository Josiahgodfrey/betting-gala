# Bet Selection, Bankroll Management, Staking, and Honest Performance Evaluation in Quantitative Sports Betting

## Kelly criterion and fractional Kelly: formula, why full Kelly is risky in practice, how to handle uncertainty in probability estimates, and alternatives (fixed stake, flat stake as % of bankroll)

### Takeaway
The Kelly criterion maximizes long-run logarithmic wealth growth when edge and odds are known, but full Kelly is usually too aggressive for real sports betting because probability estimates are noisy and drawdowns are severe; practitioners typically use fractional Kelly or simpler flat-percentage staking with explicit bankroll and risk limits.

### Cited Findings
- The Kelly criterion sizes a bet to maximize the long-term expected value of the logarithm of wealth, equivalent to maximizing long-term expected geometric growth rate; it was described by John L. Kelly Jr. in 1956. — [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion); [Kelly, J. L. (1956), "A New Interpretation of Information Rate", Bell System Technical Journal](https://www.princeton.edu/~wbialek/rome/refs/kelly_56.pdf)
- For a binary bet with win probability `p`, loss probability `q = 1-p`, gain fraction `g` on win, and loss fraction `l` on loss, the Kelly fraction is `f* = p/l - q/g`. For a standard wager where the full stake is lost (`l = 1`) and decimal odds net return is `b = g`, this becomes `f* = (bp - q) / b = (p(b+1) - 1) / b`. — [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion); [Thorp, E. O. (1997), "The Kelly criterion in blackjack, sports betting, and the stock market"](https://www.eecs.harvard.edu/cs286r/courses/fall12/papers/Thorpe_KellyCriterion2007.pdf)
- The Kelly criterion is only valid for fully known outcome probabilities, which is almost never the case with investments or sports betting; risk-averse strategies invest less than the full Kelly fraction. — [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion)
- Gamblers commonly use fractional Kelly (half Kelly, quarter Kelly) to reduce chance of ruin, reduce volatility, and account for model error; this trades lower volatility for slower growth. Betting more than Kelly increases risk of ruin. — [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion); [MacLean, Thorp, Ziemba (2010), "Good and bad properties of the Kelly criterion"](https://www.stat.berkeley.edu/~aldous/157/Papers/Good_Bad_Kelly.pdf)
- In a coin-bet experiment with a 60% edge, the Kelly-optimal bet was 20% of bankroll, but actual participants behaved far from optimally; 28% went bust and only 21% reached the cap, illustrating behavioral difficulty of aggressive optimal staking. — [Haghani & Dewey (2016), "Rational Decision-Making under Uncertainty: Observed Betting Patterns on a Biased Coin"](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2856963)
- Thorp's analysis of Kelly in gambling and markets emphasizes estimation error and practical limits; he notes that parameter uncertainty and estimation errors can make growth-optimal portfolios perform very differently ex post than ex ante, and that investing less than Kelly is an approach to counteract unknown risk. — [Thorp (1997)](https://www.eecs.harvard.edu/cs286r/courses/fall12/papers/Thorpe_KellyCriterion2007.pdf); [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion)
- For stock-like continuous returns, an approximate Kelly fraction is `f* = (μ - r) / σ^2`, where `μ` is expected return, `r` is risk-free rate, and `σ^2` is variance; Thorp and Rotando estimated a Kelly fraction of 117% for the S&P 500, while noting downside tail risk as a reason to reduce from naive estimates (e.g., half-Kelly). — [Thorp & Rotando (1992), "The Kelly criterion and the Stock Market"](https://www.edwardothorp.com/wp-content/uploads/2016/11/TheKellyCriterionAndTheStockMarket.pdf); [Turlakov (2017), "Leverage and Uncertainty"](https://doi.org/10.21314/JOIS.2017.087)
- Samuelson criticized Kelly-style log-growth maximization on risk-tolerance grounds: maximizing log wealth can imply losses unacceptable to some investors; conventional expected-utility theory may prescribe different sizing. — [Samuelson (1979), "Why we should not make mean log of wealth big though years to act are long"](https://web.archive.org/web/20070317074641/http://www-stat.wharton.upenn.edu/~steele/Courses/434/434Context/Kelly%20Resources/Samuelson1979.pdf); [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion)
- Kelly supporters often argue for fractional Kelly (`k * f*`, with `0 < k < 1`) to reduce volatility and protect against non-deterministic errors in edge calculations; overestimating true win probability causes the computed Kelly fraction to diverge from optimal and increases risk of ruin. — [Thorp (2008), "The Kelly Criterion: Part I", Wilmott](https://en.wikipedia.org/wiki/Kelly_criterion#CITEREFThorp2008); [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion)

### Inferences
- For this app, raw Kelly should not be presented as a default "recommended stake" unless the app also surfaces probability uncertainty, bankroll assumptions, and a fractional-Kelly cap. A safer UI is: show estimated edge/EV, then show optional staking scenarios (flat 0.5%-1% bankroll, quarter/half Kelly) with clear downside warnings.
- Because the app's model did not beat closing odds on 1X2 in backtests, the practical edge estimate `p - implied_p` is not validated; under that condition, any Kelly stake derived from model probability is likely overconfident and should be suppressed or labeled as hypothetical.
- A simple alternative for product implementation is fixed-fraction staking: `stake = bankroll * s`, where `s` is a small constant (e.g., 0.25%-1%) and only applied when EV passes a threshold. This is less growth-optimal but robust to estimation error and easier for users to understand.

### Gaps
- I did not find a high-quality, freely accessible source in this session that gives a single consensus fractional-Kelly value for sports betting; practice varies (quarter/half Kelly are common heuristics, but context-dependent). — No directly fetched authoritative consensus source beyond general references.
- I did not find a definitive, source-backed method for adjusting Kelly using model calibration error/posterior uncertainty specific to football 1X2 models in this session. — Missing targeted academic/practitioner source.

## How do professionals decide when NOT to bet? Edge thresholds, margin/vig, minimum odds, maximum stake per event, and avoiding correlated bets/parlays

### Takeaway
A disciplined no-bet rule is as important as bet selection: do not bet when estimated edge is absent or smaller than uncertainty/vig, when odds are too poor or limits/stakes are imprudent, or when bets are correlated in ways that concentrate risk.

### Cited Findings
- In the Kelly framework, an edge requires `f* > 0`; equivalently for binary odds, the expected growth condition depends on both win-loss probability ratio and reward-to-risk ratio. If there is no edge, the optimal Kelly stake is zero. — [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion)
- The Kelly formula assumes known probabilities; when probabilities are uncertain or misestimated, the calculated stake can be wrong and overbetting increases risk of ruin. — [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion); [MacLean, Thorp, Ziemba (2010)](https://www.stat.berkeley.edu/~aldous/157/Papers/Good_Bad_Kelly.pdf)
- Expected value in betting is the probability-weighted average outcome; positive EV does not guarantee short-term profit and requires accurate probabilities. In bookmaker markets, vig/overround means prices generally embed margin against bettors. — [Expected value - Wikipedia](https://en.wikipedia.org/wiki/Expected_value); [Vigorish - Wikipedia](https://en.wikipedia.org/wiki/Vigorish)
- Correlated outcomes violate the independence assumptions behind naive staking across multiple bets; Kelly generalizations for multiple mutually exclusive outcomes exist, but simultaneous/correlated bets require joint treatment rather than treating each as an independent full-Kelly opportunity. — [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion)
- Responsible gambling guidance emphasizes setting limits, not chasing losses, and only gambling with money one can afford to lose; licensed/regulated environments and consumer protections are part of safer gambling. — [UK Gambling Commission - Safer gambling](https://www.gamblingcommission.gov.uk/public-and-players/safer-gambling); [National Council on Problem Gambling - Responsible Gambling](https://www.ncpgambling.org/help-treatment/responsible-play/)

### Inferences
- For the app, a "bet/no-bet" gate should be explicit: `bet = model_edge - market_margin - uncertainty_buffer > 0`. If the model does not beat closing odds in backtest, the default gate should be "no bet" or "track only."
- The app should avoid ranking by raw model probability alone on `/top` for betting decisions. A high-probability favorite can be negative EV after vig. Ranking should at minimum include price/EV, edge confidence, and liquidity/limits caveats.
- Parlays/accumulators multiply bookmaker margin and create correlation/variance pitfalls; an educational prediction app should warn that EV-positive single legs do not imply a positive-EV parlay, and should not present parlays as bankroll-growth tools.
- Maximum stake per event should be capped by both bankroll fraction and a hard absolute exposure limit; correlated events (same match, same team, same player, related markets) should share a common risk budget.

### Gaps
- I did not locate a definitive, source-backed professional standard for minimum edge threshold (e.g., 1%, 2%, 3%) applicable to football 1X2 markets; thresholds are strategy- and model-uncertainty-dependent. — Missing authoritative threshold source.
- I did not find a citable licensed-market rule of thumb for max stake per event across jurisdictions; limits vary by bookmaker, jurisdiction, and user risk profile. — Missing jurisdiction-specific/regulatory source.

## Why is ROI over a small sample unreliable? How many bets are needed, and how should confidence intervals / statistical significance be reported?

### Takeaway
Sports-betting ROI is extremely noisy because outcomes are high-variance and partly binary; small samples can look skillful or terrible by chance. Apps should report sample size, uncertainty intervals, and avoid presenting short-run ROI as proof of edge.

### Cited Findings
- A small number of bets has high variance; in Kelly-criterion discussions and related gambling experiments, short-run outcomes can deviate substantially from expectation, and risk of ruin increases with overbetting. — [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion); [Haghani & Dewey (2016)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2856963)
- Statistical significance testing is affected by multiple comparisons: when many hypotheses/tests are run, false positives become more likely unless corrected; family-wise error rate and false discovery rate are standard control frameworks. — [Multiple comparisons problem - Wikipedia](https://en.wikipedia.org/wiki/Multiple_comparisons_problem)
- Data dredging/p-hacking/selective reporting can produce apparently significant results by trying many analyses and reporting favorable ones; optional stopping and post-hoc choices inflate false positives. — [Data dredging - Wikipedia](https://en.wikipedia.org/wiki/Data_dredging)
- Brier score is a proper scoring rule for probabilistic predictions; it measures mean squared error between predicted probabilities and outcomes and can be decomposed into reliability, resolution, and uncertainty. Lower is better. — [Brier score - Wikipedia](https://en.wikipedia.org/wiki/Brier_score)
- Calibration means predicted probabilities correspond to observed frequencies; well-calibrated forecasts are those where events predicted at probability X occur about X% of the time. — [Calibration (statistics) - Wikipedia](https://en.wikipedia.org/wiki/Calibration_(statistics))
- Walk-forward validation in betting should be evaluated on out-of-sample periods; Statometrics' worked example shows that 1.25% ROI over 1,637 bets at draw prices is "well within what luck alone produces" and the honest conclusion is "possibly a small edge, not proven." — [Walk-Forward Validation - Statometrics Academy](https://www.statometrics.com/academy/models/walk-forward-validation)

### Inferences
- For 1X2 football bets at typical odds, variance is high enough that hundreds of bets are usually insufficient to distinguish skill from luck; thousands may be needed depending on edge size, odds distribution, and stake sizing. The app should show ROI alongside `N`, odds-weighted yield, and a confidence interval rather than a single ROI number.
- A practical reporting format for the app: `ROI = profit/staked`, `N bets`, `95% CI`, `p-value or Bayesian posterior` for edge > 0, plus calibration/log loss. If CI crosses zero, label as "inconclusive."
- The app should warn that filtering to "top picks" or rerunning strategies until ROI looks good creates multiple-comparisons/data-dredging bias. Any strategy selection should be evaluated on untouched out-of-sample data.

### Gaps
- I did not fetch a dedicated sports-betting sample-size calculator or closed-form formula for required N given edge/odds variance in this session; I can only provide the general inference that N must be large and report uncertainty. — Missing specific sample-size formula/source.
- I did not find a canonical confidence-interval method endorsed specifically for sportsbook ROI (bootstrap vs normal approximation vs Bayesian) in fetched sources. — Missing method comparison source.

## Closing line value as a performance metric: definition, interpretation, and limitations

### Takeaway
Closing line value (CLV) compares the price you took to the closing price; consistently beating an efficient closing line is a strong signal of pricing skill, but it is a proxy, not guaranteed profit, and has market- and implementation-specific limitations.

### Cited Findings
- The closing line is commonly treated as a strong benchmark because it incorporates late information and market activity; in walk-forward/backtest contexts, using closing prices you could not have taken is a backtest bias. — [Walk-Forward Validation - Statometrics Academy](https://www.statometrics.com/academy/models/walk-forward-validation)
- Expected value and market prices depend on odds; bookmaker margin/vig affects whether a price is truly favorable. — [Expected value - Wikipedia](https://en.wikipedia.org/wiki/Expected_value); [Vigorish - Wikipedia](https://en.wikipedia.org/wiki/Vigorish)
- Data dredging and selection bias can make strategies look good; evaluation should use pre-specified rules and out-of-sample tests. — [Data dredging - Wikipedia](https://en.wikipedia.org/wiki/Data_dredging)

### Inferences
- For the app, CLV should be calculated as the difference between the model/taken implied probability or odds and the no-vig closing implied probability/odds at a consistent timestamp. Report both average CLV and percent of bets beating close, with sample size.
- Given the app "did not beat closing odds on 1X2 in backtests," CLV is the key diagnostic to surface prominently. If CLV is negative or near zero after vig, the app should not imply betting edge.
- CLV is especially useful for small/medium samples where ROI is noisy, but it can be misleading if closing lines are not efficient in a specific market, if limits are tiny, if you used stale/soft closes, or if you compare against the wrong market (e.g., including vig inconsistently).

### Gaps
- I was unable to fetch full CLV explainer pages during this session (websearch returned HTTP 402; several direct fetches failed), so I lack directly quoted, source-backed definitions/formulas from a primary CLV-focused betting reference. — Missing fetched CLV-specific source.
- I did not find a citable source quantifying how predictive CLV is of long-term ROI across football 1X2 markets. — Missing empirical CLV validation source.

## Proper backtesting methodology: walk-forward validation, point-in-time odds and features, avoiding lookahead/data leakage, out-of-sample testing, calibration curves, log loss vs accuracy, and multiple-comparisons/overfitting to a dataset

### Takeaway
A credible betting backtest must simulate decisions as they would have been made live: point-in-time data, no leakage, walk-forward/out-of-sample evaluation, proper scoring rules, and safeguards against multiple testing and overfitting.

### Cited Findings
- Walk-forward validation trains on past data only, tests on the next period, then rolls forward; it prevents using future information and gives a more realistic live-performance estimate. Ordinary random cross-validation is inappropriate when time/order matters. — [Walk-Forward Validation - Statometrics Academy](https://www.statometrics.com/academy/models/walk-forward-validation)
- Walk-forward can still miss other backtest biases: using closing prices you could not have taken, ignoring commission, or survivorship in data. Features must be calculated only from information available at bet time. A final untouched holdout should be kept if many tweaks are made. — [Walk-Forward Validation - Statometrics Academy](https://www.statometrics.com/academy/models/walk-forward-validation)
- Data dredging/p-hacking arises from testing many hypotheses or making post-hoc choices and reporting favorable results; optional stopping, post-hoc grouping, and selective reporting inflate false positives. Remedies include out-of-sample tests, preregistration/recording tests, and multiple-testing corrections. — [Data dredging - Wikipedia](https://en.wikipedia.org/wiki/Data_dredging)
- Multiple comparisons increase family-wise false-positive risk; corrections include Bonferroni/Holm and false-discovery-rate procedures. Large-scale testing requires explicit control/awareness. — [Multiple comparisons problem - Wikipedia](https://en.wikipedia.org/wiki/Multiple_comparisons_problem)
- Brier score is a proper scoring rule for probabilistic predictions; lower is better. It can be decomposed into reliability/calibration, resolution, and uncertainty. — [Brier score - Wikipedia](https://en.wikipedia.org/wiki/Brier_score)
- Calibration assesses whether predicted probabilities match observed frequencies; calibration metrics and reliability curves are used to evaluate probability quality. — [Calibration (statistics) - Wikipedia](https://en.wikipedia.org/wiki/Calibration_(statistics))

### Inferences
- For the app's CSV-based walk-forward backtest, the minimum audit checklist should be: timestamped odds/features, decision time before kickoff, no post-match feature updates, no closing odds used as execution price unless explicitly modeling close execution, commission/vig included, settlement rules consistent, and train/test splits by time.
- Report at least: Brier score/log loss, calibration curve/reliability bins, accuracy (secondary), ROI at executable odds and at close, CLV, sample size, and confidence intervals. Accuracy is insufficient for betting because it ignores probability quality and price.
- The app should separate "model quality" from "betting edge": a model can be well-calibrated yet unprofitable after vig; conversely, a high-accuracy model can be poorly calibrated and overbet favorites.
- Multiple-comparisons control is needed when tuning thresholds/markets/leagues. Keep a locked holdout season/period and log every strategy variant tested.

### Gaps
- I did not fetch a dedicated source comparing log loss vs Brier score vs accuracy specifically for sports betting market decisions; I used general proper-scoring-rule sources. — Missing sports-betting-specific scoring-rule comparison source.
- I did not find a fetched, detailed point-in-time odds storage schema/reference implementation in this session. — Missing implementation reference source.

## Common cognitive and operational errors: chasing losses, overconfidence in high hit-rate picks, ignoring price, record-keeping, and tax/legal considerations in licensed betting

### Takeaway
Most betting failures are behavioral or operational rather than mathematical: users chase losses, confuse hit rate with value, ignore price/vig, keep poor records, and overlook legal/tax/responsible-gambling constraints. A prediction app should make these risks visible by default.

### Cited Findings
- Overbetting relative to true edge increases risk of ruin; fractional Kelly is commonly used to reduce volatility and account for estimation error. — [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion); [MacLean, Thorp, Ziemba (2010)](https://www.stat.berkeley.edu/~aldous/157/Papers/Good_Bad_Kelly.pdf)
- Haghani & Dewey's coin-betting experiment showed participants made poor sizing decisions even with a known edge, including betting everything and going bust. — [Haghani & Dewey (2016)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2856963)
- Responsible gambling guidance advises setting limits, not chasing losses, understanding odds, and gambling only with affordable funds. In Great Britain, licensed operators and consumer protections are regulated by the Gambling Commission. — [UK Gambling Commission - Safer gambling](https://www.gamblingcommission.gov.uk/public-and-players/safer-gambling); [National Council on Problem Gambling - Responsible Gambling](https://www.ncpgambling.org/help-treatment/responsible-play/)
- Data dredging/selective reporting can create false confidence in strategies; proper evaluation requires safeguards against post-hoc selection. — [Data dredging - Wikipedia](https://en.wikipedia.org/wiki/Data_dredging)

### Inferences
- The app should treat "high hit rate" picks cautiously: in 1X2 markets, favorites can have high win probability but negative EV at short odds. Display implied probability, model probability, edge, and price together.
- A bet log is an operational necessity, not an optional feature: it should record timestamp, market, odds taken, close odds, stake, bankroll at time, model probability, edge, result, CLV, and notes. Without this, users cannot audit performance or detect leakage/selection bias.
- The app should include responsible-gambling and legal/tax caveats: use only licensed operators where legal; age/location restrictions apply; betting involves risk of loss; tax treatment varies by jurisdiction and user circumstances and may require professional advice.

### Gaps
- I did not collect jurisdiction-specific tax guidance for sports betting winnings/losses in this session; tax rules vary widely and should not be generalized. — Missing jurisdiction-specific tax sources.
- I did not fetch a dedicated behavioral-economics source on loss chasing in sports betting beyond responsible-gambling guidance. — Missing behavioral research source.

### Source Index
- [Kelly, J. L. (1956). A New Interpretation of Information Rate](https://www.princeton.edu/~wbialek/rome/refs/kelly_56.pdf)
- [Thorp, E. O. (1997). The Kelly criterion in blackjack, sports betting, and the stock market](https://www.eecs.harvard.edu/cs286r/courses/fall12/papers/Thorpe_KellyCriterion2007.pdf)
- [Thorp, E. O. & Rotando, L. M. (1992). The Kelly criterion and the Stock Market](https://www.edwardothorp.com/wp-content/uploads/2016/11/TheKellyCriterionAndTheStockMarket.pdf)
- [MacLean, Thorp, Ziemba (2010). Good and bad properties of the Kelly criterion](https://www.stat.berkeley.edu/~aldous/157/Papers/Good_Bad_Kelly.pdf)
- [Haghani & Dewey (2016). Rational Decision-Making under Uncertainty: Observed Betting Patterns on a Biased Coin](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2856963)
- [Samuelson (1979). Why we should not make mean log of wealth big though years to act are long (archived)](https://web.archive.org/web/20070317074641/http://www-stat.wharton.upenn.edu/~steele/Courses/434/434Context/Kelly%20Resources/Samuelson1979.pdf)
- [Turlakov (2017). Leverage and Uncertainty](https://doi.org/10.21314/JOIS.2017.087)
- [Kelly criterion - Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion)
- [Brier score - Wikipedia](https://en.wikipedia.org/wiki/Brier_score)
- [Calibration (statistics) - Wikipedia](https://en.wikipedia.org/wiki/Calibration_(statistics))
- [Multiple comparisons problem - Wikipedia](https://en.wikipedia.org/wiki/Multiple_comparisons_problem)
- [Data dredging - Wikipedia](https://en.wikipedia.org/wiki/Data_dredging)
- [Expected value - Wikipedia](https://en.wikipedia.org/wiki/Expected_value)
- [Vigorish - Wikipedia](https://en.wikipedia.org/wiki/Vigorish)
- [Walk-Forward Validation - Statometrics Academy](https://www.statometrics.com/academy/models/walk-forward-validation)
- [UK Gambling Commission - Safer gambling](https://www.gamblingcommission.gov.uk/public-and-players/safer-gambling)
- [National Council on Problem Gambling - Responsible Gambling](https://www.ncpgambling.org/help-treatment/responsible-play/)
- [DuckDuckGo search results consulted for CLV/backtesting discovery (search pages)](https://html.duckduckgo.com/html/?q=closing+line+value+CLV+sports+betting+sharp+benchmark)
