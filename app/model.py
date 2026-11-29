"""Time-decayed Dixon-Coles model + top-N slip generator + walk-forward backtest."""
import heapq
import math
import threading
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import gammaln

from .data import finalise, implied_probs, load_matches
from .evaluation import BACKTEST_ODDS_BUCKETS, bucket_label, ci_verdict

MAXG = 10
OUTCOMES = ["HOME", "DRAW", "AWAY"]


class DixonColes:
    """lambda = exp(att_home + def_away + home_adv); mu = exp(att_away + def_home).
    def > 0 means leakier defence. Matches weighted by exp(-xi * days_ago);
    ridge penalty stabilises teams with little data; rho fixes low-score dependence."""

    def __init__(self, xi=0.002, reg=1.0):
        self.xi, self.reg = xi, reg

    def fit(self, df, ref_date=None, hcol="FTHG", acol="FTAG", rho=True):
        self.teams = sorted(set(df.HomeTeam) | set(df.AwayTeam))
        self.idx = {t: i for i, t in enumerate(self.teams)}
        n = len(self.teams)
        hi = df.HomeTeam.map(self.idx).to_numpy()
        ai = df.AwayTeam.map(self.idx).to_numpy()
        x = df[hcol].to_numpy(float)
        y = df[acol].to_numpy(float)
        ref = ref_date if ref_date is not None else df.Date.max()
        days = np.clip((ref - df.Date).dt.days.to_numpy(float), 0, None)
        w = np.exp(-self.xi * days)
        m00, m01 = (x == 0) & (y == 0), (x == 0) & (y == 1)
        m10, m11 = (x == 1) & (y == 0), (x == 1) & (y == 1)
        const = gammaln(x + 1) + gammaln(y + 1)

        def unpack(p):
            a = p[:n] - p[:n].mean()
            return a, p[n:2 * n], p[2 * n], p[2 * n + 1]

        def nll(p):
            a, d, h, rho = unpack(p)
            lam = np.exp(a[hi] + d[ai] + h)
            mu = np.exp(a[ai] + d[hi])
            tau = np.ones_like(lam)
            tau[m00] = 1 - lam[m00] * mu[m00] * rho
            tau[m01] = 1 + lam[m01] * rho
            tau[m10] = 1 + mu[m10] * rho
            tau[m11] = 1 - rho
            tau = np.clip(tau, 1e-8, None)
            ll = np.log(tau) + x * np.log(lam) - lam + y * np.log(mu) - mu - const
            return -(w * ll).sum() + self.reg * (np.sum(a ** 2) + np.sum(d ** 2))

        p0 = np.zeros(2 * n + 2)
        p0[2 * n], p0[2 * n + 1] = 0.25, (-0.05 if rho else 0.0)
        bounds = [(-3, 3)] * (2 * n) + [(-0.5, 1.0), ((-0.3, 0.3) if rho else (0.0, 0.0))]
        # Football ratings do not need near-machine precision.  A modestly looser
        # tolerance keeps evaluation numbers stable while making a cold /top quick.
        res = minimize(nll, p0, method="L-BFGS-B", bounds=bounds,
                       options={"maxiter": 400, "ftol": 1e-7})
        self.att, self.dfn, self.home_adv, self.rho = unpack(res.x)
        # overdispersion (var = m + alpha*m^2), used by count markets such as corners/cards
        lam_f = np.exp(self.att[hi] + self.dfn[ai] + self.home_adv)
        mu_f = np.exp(self.att[ai] + self.dfn[hi])
        num = (w * ((x - lam_f) ** 2 - lam_f + (y - mu_f) ** 2 - mu_f)).sum()
        self.alpha = max(float(num / (w * (lam_f ** 2 + mu_f ** 2)).sum()), 0.0)
        return self

    def rates(self, home, away):
        i, j = self.idx[home], self.idx[away]
        return (math.exp(self.att[i] + self.dfn[j] + self.home_adv),
                math.exp(self.att[j] + self.dfn[i]))

    def total_dist(self, home, away, maxg=40):
        """pmf of home+away count (negative binomial per side, convolved)."""
        lam, mu = self.rates(home, away)
        t = np.convolve(_nb_pmf(lam, self.alpha, maxg), _nb_pmf(mu, self.alpha, maxg))
        return t / t.sum()

    def matrix(self, home, away):
        i, j = self.idx[home], self.idx[away]
        lam = math.exp(self.att[i] + self.dfn[j] + self.home_adv)
        mu = math.exp(self.att[j] + self.dfn[i])
        g = np.arange(MAXG + 1)
        px = np.exp(-lam + g * math.log(lam) - gammaln(g + 1))
        py = np.exp(-mu + g * math.log(mu) - gammaln(g + 1))
        M = np.outer(px, py)
        M[0, 0] *= max(1 - lam * mu * self.rho, 1e-8)
        M[0, 1] *= max(1 + lam * self.rho, 1e-8)
        M[1, 0] *= max(1 + mu * self.rho, 1e-8)
        M[1, 1] *= max(1 - self.rho, 1e-8)
        return M / M.sum(), lam, mu

    def probs(self, home, away):
        M, _, _ = self.matrix(home, away)
        return float(np.tril(M, -1).sum()), float(np.trace(M)), float(np.triu(M, 1).sum())


def _nb_pmf(m, alpha, maxg):
    g = np.arange(maxg + 1)
    if alpha < 1e-4:
        return np.exp(-m + g * math.log(m) - gammaln(g + 1))
    k = 1.0 / alpha
    return np.exp(gammaln(g + k) - gammaln(k) - gammaln(g + 1)
                  + k * math.log(k / (k + m)) + g * math.log(m / (k + m)))


GOAL_LINES = (0.5, 1.5, 2.5, 3.5)
GOAL_MARKETS = ([("1", "Home win", "Result"), ("X", "Draw", "Result"), ("2", "Away win", "Result"),
                 ("1X", "Home or draw", "Double chance"), ("X2", "Draw or away", "Double chance"),
                 ("12", "Home or away", "Double chance")]
                + [(f"{s}{l}", f"{'Over' if s == 'O' else 'Under'} {l} goals", "Goals")
                   for l in GOAL_LINES for s in "OU"]
                + [("BTTS", "Both teams score", "BTTS"), ("NBTTS", "Not both teams score", "BTTS")])


def goal_markets(M):
    """All goal-based market probabilities from a score matrix M[home_goals, away_goals]."""
    pH, pD, pA = float(np.tril(M, -1).sum()), float(np.trace(M)), float(np.triu(M, 1).sum())
    tg = np.bincount(np.add.outer(np.arange(M.shape[0]), np.arange(M.shape[1])).ravel(),
                     weights=M.ravel())
    out = {"1": pH, "X": pD, "2": pA, "1X": pH + pD, "X2": pD + pA, "12": pH + pA}
    for l in GOAL_LINES:
        o = float(tg[int(l + 0.5):].sum())
        out[f"O{l}"], out[f"U{l}"] = o, 1 - o
    b = float(M[1:, 1:].sum())
    out["BTTS"], out["NBTTS"] = b, 1 - b
    return out


def goal_outcomes(hg, ag):
    t = hg + ag
    out = {"1": hg > ag, "X": hg == ag, "2": hg < ag, "1X": hg >= ag, "X2": hg <= ag, "12": hg != ag}
    for l in GOAL_LINES:
        out[f"O{l}"], out[f"U{l}"] = t > l, t < l
    out["BTTS"] = bool(hg > 0 and ag > 0)
    out["NBTTS"] = not out["BTTS"]
    return out


def count_markets(tot, prefix):
    """Over/under lines around the expected total of a count (corners, cards)."""
    e = float((np.arange(len(tot)) * tot).sum())
    out = {}
    for k in range(max(0, int(e) - 2), int(e) + 3):
        o = float(tot[k + 1:].sum())
        out[f"{prefix}O{k + 0.5}"], out[f"{prefix}U{k + 0.5}"] = o, 1 - o
    return out, e


def top_slips(probs, n):
    """k-best full-slip combinations by joint probability.
    probs: list of (pH, pD, pA). Returns [(joint_prob, [outcome_idx per match]), ...]."""
    M = len(probs)
    if M == 0:
        return []
    order = [sorted(range(3), key=lambda k: -p[k]) for p in probs]

    def logp(ix):
        return sum(math.log(max(probs[m][order[m][i]], 1e-12)) for m, i in enumerate(ix))

    start = (0,) * M
    heap, seen, out = [(-logp(start), start)], {start}, []
    while heap and len(out) < n:
        nl, ix = heapq.heappop(heap)
        out.append((math.exp(-nl), [order[m][i] for m, i in enumerate(ix)]))
        for m in range(M):
            if ix[m] < 2:
                nxt = ix[:m] + (ix[m] + 1,) + ix[m + 1:]
                if nxt not in seen:
                    seen.add(nxt)
                    heapq.heappush(heap, (-logp(nxt), nxt))
    return out


def blend(p_model, p_mkt, w):
    """Log-linear pooling of model and market probabilities (w = market weight)."""
    q = np.power(np.clip(p_model, 1e-9, None), 1 - w) * np.power(np.clip(p_mkt, 1e-9, None), w)
    return q / q.sum(axis=-1, keepdims=True)


def bootstrap_ci(stat, n, draws=2000, seed=42):
    """Percentile 95% interval by resampling test matches with replacement.

    Match-level resampling is simple and reproducible but treats adjacent forecasts
    as independent; treat the interval as a lower bound on true uncertainty.
    """
    rng = np.random.default_rng(seed)
    idx = np.arange(n)
    vals = np.empty(draws)
    for b in range(draws):
        vals[b] = stat(rng.choice(idx, n, replace=True))
    vals = vals[~np.isnan(vals)]
    if not len(vals):
        return None
    return [float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975))]


def backtest(g, test_days=180, step_days=30, min_train=300):
    """Walk-forward: refit every step_days on past data only, predict the next block."""
    end = g.Date.max()
    cur = end - timedelta(days=test_days)
    rows, blk = [], 0
    while cur <= end:
        nxt = cur + timedelta(days=step_days)
        train = g[g.Date < cur]
        train = train[train.Date >= cur - timedelta(days=4 * 365)]
        test = g[(g.Date >= cur) & (g.Date < nxt)]
        if len(train) >= min_train and len(test):
            m = DixonColes().fit(train, ref_date=pd.Timestamp(cur))
            for r in test.itertuples():
                if r.HomeTeam in m.idx and r.AwayTeam in m.idx:
                    M, _, _ = m.matrix(r.HomeTeam, r.AwayTeam)
                    mk = goal_markets(M)
                    p = (mk["1"], mk["X"], mk["2"])
                    act = 0 if r.FTHG > r.FTAG else (1 if r.FTHG == r.FTAG else 2)
                    rows.append((p, act, (r.oH, r.oD, r.oA), mk, goal_outcomes(r.FTHG, r.FTAG),
                                 (r.oO25, r.oU25), blk, r.Date))
        blk += 1
        cur = nxt
    if not rows:
        return None
    P = np.array([r[0] for r in rows])
    A = np.array([r[1] for r in rows])
    BLK = np.array([r[6] for r in rows])
    DATES = np.array([r[7] for r in rows], dtype=object)
    # Locked holdout: final block(s) covering at least 30 test matches.
    hold_days = step_days
    while ((DATES >= end - pd.Timedelta(days=hold_days)).sum() < 30
           and hold_days < test_days):
        hold_days += step_days
    hold_all = DATES >= end - pd.Timedelta(days=hold_days)
    pick = P.argmax(1)
    conf = P.max(1)
    hit = pick == A
    freq = np.bincount(A, minlength=3) / len(A)
    O = np.array([r[2] for r in rows], float)
    has = ~np.isnan(O).any(1)
    out = {
        "n": len(A),
        "accuracy": float(hit.mean()),
        "log_loss": float(-np.log(np.clip(P[np.arange(len(A)), A], 1e-12, None)).mean()),
        "baseline_log_loss": float(-np.log(freq[A]).mean()),
        "always_home_acc": float((A == 0).mean()),
        "buckets": [],
    }
    nll = -np.log(np.clip(P[np.arange(len(A)), A], 1e-12, None))
    base_nll = -np.log(freq[A])
    out["accuracy_ci"] = bootstrap_ci(lambda s: float(hit[s].mean()), len(A))
    out["log_loss_ci"] = bootstrap_ci(lambda s: float(nll[s].mean()), len(A))
    out["skill_ci"] = bootstrap_ci(lambda s: float((base_nll - nll)[s].mean()), len(A))
    out["ci_method"] = "match-level percentile bootstrap, 2000 draws, seed 42"
    for t in (0.40, 0.50, 0.55, 0.60, 0.65, 0.70):
        m = conf >= t
        out["buckets"].append({"min_conf": t, "n": int(m.sum()),
                               "hit_rate": float(hit[m].mean()) if m.any() else None})
    out["market"] = None
    if has.sum() >= 50:  # compare with bookmaker closing odds (overround removed) on the same matches
        Q, Pm, Am = implied_probs(O[has]), P[has], A[has]
        ix = np.arange(len(Am))

        def ll(X, target):
            rows_x = np.arange(len(X))
            return float(-np.log(np.clip(X[rows_x, target], 1e-12, None)).mean())

        grid = [{"w": w, "log_loss": ll(blend(Pm, Q, w), Am)}
                for w in (0.0, 0.25, 0.5, 0.75, 1.0)]
        # Select the blend weight on all but the final (locked) block, never on the holdout.
        fit = ~hold_all[has]
        fit_grid = ([{"w": w, "log_loss": ll(blend(Pm[fit], Q[fit], w), Am[fit])}
                     for w in (0.0, 0.25, 0.5, 0.75, 1.0)] if fit.any() else grid)
        best_w = min(fit_grid, key=lambda b: b["log_loss"])["w"]
        hold = hold_all[has]
        out["market"] = {"n": int(has.sum()), "accuracy": float((Q.argmax(1) == Am).mean()),
                         "model_accuracy": float((Pm.argmax(1) == Am).mean()),
                         "log_loss": ll(Q, Am), "model_log_loss": ll(Pm, Am), "blend": grid,
                         "best_w": best_w,
                         "holdout_log_loss": (ll(blend(Pm[hold], Q[hold], best_w), Am[hold])
                                              if hold.any() else None),
                         "holdout_n": int(hold.sum())}
    # --- per-market calibration table
    keys = [k for k, _, _ in GOAL_MARKETS]
    PM = np.array([[r[3][k] for k in keys] for r in rows])
    AC = np.array([[r[4][k] for k in keys] for r in rows], bool)
    table = []
    for j, (k, label, _) in enumerate(GOAL_MARKETS):
        p, a = np.clip(PM[:, j], 1e-9, 1 - 1e-9), AC[:, j]
        base = float(np.clip(a.mean(), 1e-9, 1 - 1e-9))
        row = {"key": k, "label": label, "base": float(a.mean()), "mean_p": float(p.mean()),
               "ll": float(-(a * np.log(p) + (~a) * np.log(1 - p)).mean()),
               "naive_ll": float(-(base * np.log(base) + (1 - base) * np.log(1 - base))), "hi": []}
        for t in (0.7, 0.8, 0.9):
            mm = p >= t
            row["hi"].append({"t": t, "n": int(mm.sum()), "hit": float(a[mm].mean()) if mm.any() else None})
        table.append(row)
    out["markets_table"] = table

    # --- ROI of value betting at closing odds (flat 1 unit; model probs vs odds)
    def roi(P_, O_, A_):
        """Per-outcome returns with 95% match-bootstrap CI and odds-weighted yield."""
        ret = O_ * A_ - 1.0
        weight = 1.0 / np.clip(O_, 1.01, None)  # implied probability of the price paid

        def bet_mask(probs, prices, thr):
            return (probs * prices - 1.0) >= thr

        res = []
        for t in (-9.0, 0.0, 0.05, 0.10):   # -9 = bet every outcome (baseline: pays the margin)
            bet = bet_mask(P_, O_, t)
            n = int(bet.sum())
            ci = None
            if n:
                ci = bootstrap_ci(lambda s: (lambda b: float(ret[s][b].mean()) if b.any() else np.nan)(
                    bet_mask(P_[s], O_[s], t)), len(P_))
            res.append({
                "thr": t, "n": n,
                "hit": float(A_[bet].mean()) if n else None,
                "roi": float(ret[bet].mean()) if n else None,
                "roi_ci": ci,
                "yield": (float((ret[bet] * weight[bet]).sum() / weight[bet].sum())
                          if n else None),
            })
        return res

    out["roi"] = {"1X2": None, "OU25": None}
    out["primary_threshold"] = 0.05
    if has.sum() >= 50:
        out["roi"]["1X2"] = roi(P[has], O[has], np.eye(3)[A[has]].astype(bool))
        # Calibration by price bucket at the odds actually available in the CSV.
        Qb, Pb, Ob, Ab = implied_probs(O[has]), P[has], O[has], np.eye(3)[A[has]].astype(bool)
        ix = np.arange(len(Ab))
        chosen, modelp, mktp, won = Pb.argmax(1), Pb[ix, Pb.argmax(1)], Qb[ix, Pb.argmax(1)], Ab[ix, Pb.argmax(1)]
        price = Ob[ix, chosen]
        ret = price * won - 1.0
        buckets = []
        for lo, hi in ((1.0, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 5.0), (5.0, float("inf"))):
            m = (price >= lo) & (price < hi)
            buckets.append({"lo": lo, "hi": hi, "n": int(m.sum()),
                            "avg_odds": float(price[m].mean()) if m.any() else None,
                            "model_p": float(modelp[m].mean()) if m.any() else None,
                            "market_p": float(mktp[m].mean()) if m.any() else None,
                            "hit": float(won[m].mean()) if m.any() else None,
                            "roi": float(ret[m].mean()) if m.any() else None})
        out["odds_buckets"] = buckets
    OU = np.array([r[5] for r in rows], float)
    hou = ~np.isnan(OU).any(1)
    P2 = A2 = None
    if hou.sum() >= 50:
        jo = keys.index("O2.5")
        P2 = np.c_[PM[:, jo], 1 - PM[:, jo]][hou]
        A2 = np.c_[AC[:, jo], ~AC[:, jo]][hou]
        out["roi"]["OU25"] = roi(P2, OU[hou], A2)

    # --- stratified value betting: one best-EV selection per match, fixed 5% edge.
    # League is the selector on the page; here we split the selected league by market
    # and closing-price bucket.  Every stratum carries N and an honest verdict.
    def stratified(P_, O_, A_, market):
        ix = np.arange(len(A_))
        chosen = np.argmax(P_ * O_, axis=1)
        price = O_[ix, chosen]
        won = A_[ix, chosen]
        ret = price * won - 1.0
        bet = (P_[ix, chosen] * price - 1.0) >= 0.05
        rows = []
        for lo, hi in BACKTEST_ODDS_BUCKETS:
            m = bet & (price >= lo) & (price < hi)
            n = int(m.sum())
            ci = (bootstrap_ci(
                lambda s: (float(ret[s][m[s]].mean()) if m[s].any() else np.nan),
                len(P_), draws=1000) if n else None)
            rows.append({
                "market": market, "lo": lo, "hi": hi,
                "range": bucket_label(lo, hi), "n": n,
                "hit": float(won[m].mean()) if n else None,
                "roi": float(ret[m].mean()) if n else None,
                "roi_ci": ci, "verdict": ci_verdict(n, ci),
            })
        return rows

    out["strata"] = []
    out["strata_threshold"] = 0.05
    if has.sum() >= 50:
        out["strata"] += stratified(P[has], O[has], np.eye(3)[A[has]].astype(bool), "1X2")
    if P2 is not None:
        out["strata"] += stratified(P2, OU[hou], A2, "Over/Under 2.5")

    primary = next((r for r in (out["roi"]["1X2"] or []) if r["thr"] == 0.05), None)
    if primary and primary["roi_ci"]:
        lo, hi = primary["roi_ci"]
        out["verdict"] = ("positive (CI excludes 0)" if lo > 0 else
                          "negative (CI excludes 0)" if hi < 0 else "inconclusive (CI includes 0)")
    else:
        out["verdict"] = "inconclusive (insufficient priced bets)"

    # The final chronological block is a locked holdout: thresholds are fixed in advance
    # and the market-blend weight is selected on earlier blocks only (see out["market"]).
    hold = hold_all
    hroi = None
    if has.sum() >= 50 and (has & hold).any():
        sel, b = has & hold, None
        b = (P[sel] * O[sel] - 1.0) >= 0.05
        if b.any():
            hroi = float(((O[sel] * np.eye(3)[A[sel]].astype(bool) - 1.0)[b]).mean())
    out["locked_holdout"] = {
        "enabled": bool(hold.any() and (~hold).any()), "days": hold_days, "n": int(hold.sum()),
        "accuracy": float(hit[hold].mean()) if hold.any() else None,
        "log_loss": float(nll[hold].mean()) if hold.any() else None,
        "roi": hroi,
        "note": f"Final {hold_days}-day window; blend weight fit on earlier matches, thresholds fixed a priori.",
    }
    return out


def backtest_counts(g, kind, test_days=365, step_days=60, min_train=300):
    """Walk-forward sanity check of the corners/cards model on the line nearest the expectation.
    No bookmaker odds exist for these markets in the data, so this measures accuracy, not profit."""
    hc, ac = ("HC", "AC") if kind == "corners" else ("HK", "AK")
    g = g.dropna(subset=[hc, ac])
    if len(g) < min_train + 100:
        return None
    end = g.Date.max()
    cur = end - timedelta(days=test_days)
    rec = []
    while cur <= end:
        nxt = cur + timedelta(days=step_days)
        train = g[(g.Date < cur) & (g.Date >= cur - timedelta(days=4 * 365))]
        test = g[(g.Date >= cur) & (g.Date < nxt)]
        if len(train) >= min_train and len(test):
            m = DixonColes().fit(train, ref_date=pd.Timestamp(cur), hcol=hc, acol=ac, rho=False)
            for r in test.itertuples():
                if r.HomeTeam in m.idx and r.AwayTeam in m.idx:
                    tot = m.total_dist(r.HomeTeam, r.AwayTeam)
                    e = float((np.arange(len(tot)) * tot).sum())
                    k = int(e)
                    actual = getattr(r, hc) + getattr(r, ac)
                    rec.append((float(tot[k + 1:].sum()), actual > k + 0.5, e, actual))
        cur = nxt
    if len(rec) < 50:
        return None
    p = np.clip(np.array([r[0] for r in rec]), 1e-9, 1 - 1e-9)
    a = np.array([r[1] for r in rec], bool)
    e = np.array([r[2] for r in rec])
    t = np.array([r[3] for r in rec], float)
    pick_ok = (p > 0.5) == a
    conf = np.maximum(p, 1 - p)
    base = float(np.clip(a.mean(), 1e-9, 1 - 1e-9))
    return {"n": len(rec), "mean_exp": float(e.mean()), "mean_act": float(t.mean()), "mae": float(np.abs(e - t).mean()),
            "accuracy": float(pick_ok.mean()), "over_rate": float(a.mean()),
            "ll": float(-(a * np.log(p) + (~a) * np.log(1 - p)).mean()),
            "naive_ll": float(-(base * np.log(base) + (1 - base) * np.log(1 - base))),
            "hi": [{"t": c, "n": int((conf >= c).sum()),
                    "hit": float(pick_ok[conf >= c].mean()) if (conf >= c).any() else None}
                   for c in (0.55, 0.60, 0.65)]}


class Engine:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.df = load_matches(self.data_dir)
        self.models = {}
        self.lock = threading.Lock()

    def reload(self):
        """Re-read only the mutable CSVs; keep the loaded seasonal ZIP history."""
        with self.lock:
            static = (self.df[~self.df.Div.str.contains(":", regex=False)]
                      .copy() if len(self.df) else self.df.iloc[0:0].copy())
            fresh = load_matches(self.data_dir, include_zips=False)
            self.df = finalise([static, fresh])
            self.models.clear()
        return len(self.df)

    def catalog(self):
        out = {}
        for lg, g in self.df.groupby("Div"):
            recent = g[g.Date >= g.Date.max() - pd.Timedelta(days=400)]
            teams = sorted(set(recent.HomeTeam) | set(recent.AwayTeam))
            seasons = sorted({s for s in g.Season.dropna().astype(str) if s})
            last = g.Date.max()
            out[lg] = {"name": f"{g.Country.iloc[0]} {g.League.iloc[0]}".strip(), "teams": teams,
                       "matches": len(g), "seasons": len(seasons),
                       "last_season": seasons[-1] if seasons else "",
                       "last": last.strftime("%Y-%m-%d"),
                       "stale_days": int((pd.Timestamp.today().normalize() - last).days),
                       "odds_cov": float(g.oH.notna().mean()),
                       "corners": bool(g.HC.notna().mean() > 0.5), "ou_odds": bool(g.oO25.notna().mean() > 0.3)}
        return out

    def league_df(self, lg):
        g = self.df[self.df.Div == lg]
        return g[g.Date >= g.Date.max() - pd.Timedelta(days=4 * 365)]

    def model(self, lg):
        with self.lock:
            if lg not in self.models:
                self.models[lg] = DixonColes().fit(self.league_df(lg))
            return self.models[lg]

    def predict(self, lg, home, away, odds=None, w=0.5):
        """odds: optional (oH, oD, oA) decimal odds for this match; blended with weight w."""
        m = self.model(lg)
        if home not in m.idx or away not in m.idx:
            raise ValueError(f"unknown team in {lg}")
        M, lam, mu = m.matrix(home, away)
        pm = np.array([np.tril(M, -1).sum(), np.trace(M), np.triu(M, 1).sum()])
        p, mk = pm, None
        if odds is not None:
            mk = implied_probs(np.array([odds], float))[0]
            p = blend(pm, mk, w)
        k = int(np.argmax(p))
        return {"league": lg, "home": home, "away": away, "p": tuple(map(float, p)),
                "p_model": tuple(map(float, pm)), "mkt": mk is not None,
                "pick": OUTCOMES[k], "conf": float(p[k]), "xg": (lam, mu),
                "markets": goal_markets(M)}

    def count_model(self, lg, kind):
        """Corners/cards model for a league, or None when the data has too few rows."""
        key = (lg, kind)
        with self.lock:
            if key not in self.models:
                hc, ac = ("HC", "AC") if kind == "corners" else ("HK", "AK")
                g = self.league_df(lg).dropna(subset=[hc, ac])
                self.models[key] = (DixonColes().fit(g, hcol=hc, acol=ac, rho=False)
                                    if len(g) >= 300 else None)
            return self.models[key]

    def menu(self, lg, home, away):
        """Every market we can price for one match: [{key,label,group,p,fair}]."""
        m = self.model(lg)
        if home not in m.idx or away not in m.idx:
            raise ValueError(f"unknown team in {lg}")
        M, _, _ = m.matrix(home, away)
        gm = goal_markets(M)
        rows = [{"key": k, "label": lab, "group": grp, "p": gm[k]} for k, lab, grp in GOAL_MARKETS]
        for kind, pre, noun, grp in (("corners", "C", "corners", "Corners"), ("cards", "K", "cards", "Cards")):
            cm = self.count_model(lg, kind)
            if cm is None or home not in cm.idx or away not in cm.idx:
                continue
            mk, e = count_markets(cm.total_dist(home, away), pre)
            for k, p in mk.items():
                rows.append({"key": k, "label": f"{'Over' if k[len(pre)] == 'O' else 'Under'} {k[len(pre) + 1:]} {noun}",
                             "group": f"{grp} (expected {e:.1f})", "p": p})
        for r in rows:
            r["fair"] = 1 / r["p"] if r["p"] > 1e-6 else None
        return rows

    def backtest(self, lg):
        g = self.df[self.df.Div == lg]
        bt = backtest(g)
        if bt is not None:
            bt["league"] = lg
            bt["counts"] = {}
            for kind in ("corners", "cards"):
                r = backtest_counts(g, kind)
                if r is not None:
                    bt["counts"][kind] = r
        return bt
