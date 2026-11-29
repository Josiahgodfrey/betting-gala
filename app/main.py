"""Run:  uvicorn app.main:app --reload   (from the project root)"""
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .betting import (DEFAULT_MIN_EDGE, DEFAULT_MIN_PRICE, should_bet,
                      stake_scenarios, suggested_stake_pct)
from .closer import collect_closes
from .evaluation import stratify_picks
from .model import GOAL_MARKETS, Engine, top_slips
from .pricing import CONSERVATIVE, conservative_fair, market_fair_probs
from .providers import ApiFootball, ProviderError, resolve_fixture
from .store import Store

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or (ROOT / "data"))
app = FastAPI(title="1X2 Predictor")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
engine = Engine(DATA_DIR)
provider = ApiFootball()
store = Store()
SYM = {0: "1", 1: "X", 2: "2"}
RANK_OPTIONS = [k for k, _, _ in GOAL_MARKETS]
OPTION_LABEL = {k: lab for k, lab, _ in GOAL_MARKETS}


def fmt_p(p):
    return f"{p * 100:.1f}%" if p >= 0.0005 else f"{p * 100:.2e}%"


templates.env.filters["pct"] = fmt_p


def page(request, **kw):
    ctx = {"catalog": engine.catalog(), "rows": [], "results": None, "slips": None,
           "coverage": None, "errors": [], "n_slips": 10, "bt": None, "bt_league": None,
           "w": 0.5}
    ctx.update(kw)
    return templates.TemplateResponse(request, "index.html", ctx)


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return page(request)


@app.post("/data/reload", response_class=HTMLResponse)
def data_reload(request: Request):
    """Re-read updated CSVs; no API calls and no environment values are exposed."""
    n = engine.reload()
    return page(request, errors=[
        f"Reloaded {n} played match rows from the CSV files. "
        "Fixtures without a score are ignored until the platform writes the result."])


def _odds(oh, od, oa):
    try:
        t = (float(oh), float(od), float(oa))
    except (TypeError, ValueError):
        return None
    return t if all(x > 1.0 for x in t) else None


@app.post("/predict", response_class=HTMLResponse)
def predict(request: Request,
            league: list[str] = Form(default=[]),
            home: list[str] = Form(default=[]),
            away: list[str] = Form(default=[]),
            oh: list[str] = Form(default=[]),
            od: list[str] = Form(default=[]),
            oa: list[str] = Form(default=[]),
            n_slips: int = Form(10),
            w: float = Form(0.5)):
    n = len(league)
    pad = lambda x: (x + [""] * n)[:n]
    rows = [{"league": l, "home": h, "away": a, "oh": x, "od": y, "oa": z}
            for l, h, a, x, y, z in zip(league, home, away, pad(oh), pad(od), pad(oa))]
    w = min(max(w, 0.0), 1.0)
    results, errors = [], []
    for r in rows:
        if r["home"] == r["away"]:
            errors.append(f'{r["home"]}: home and away are the same team')
            continue
        try:
            results.append(engine.predict(r["league"], r["home"], r["away"],
                                          _odds(r["oh"], r["od"], r["oa"]), w))
        except Exception as e:
            errors.append(f'{r["home"]} vs {r["away"]}: {e}')
    n_slips = min(max(n_slips, 1), 200)
    raw = top_slips([r["p"] for r in results], n_slips)
    slips = [{"p": p, "picks": [SYM[k] for k in ix]} for p, ix in raw]
    coverage = sum(s["p"] for s in slips) if slips else None
    return page(request, rows=rows, results=results, slips=slips, coverage=coverage,
                errors=errors, n_slips=n_slips, w=w)


@app.get("/backtest", response_class=HTMLResponse)
def backtest(request: Request, league: str):
    bt = engine.backtest(league)
    return page(request, bt=bt, bt_league=league)


@app.get("/fixtures", response_class=HTMLResponse)
def fixtures(request: Request, date: str = ""):
    """Fetch a day's fixtures from API-Football and map them to the CSV model."""
    day = date or datetime.now().strftime("%Y-%m-%d")
    items, error, catalog = [], None, engine.catalog()
    try:
        for fx in provider.fixtures(day):
            m = resolve_fixture(catalog, fx)
            fx["div"] = m["div"] if m else ""
            fx["model_home"] = m["home"] if m else ""
            fx["model_away"] = m["away"] if m else ""
            fx["map_score"] = round(m["score"], 2) if m else 0.0
            items.append(fx)
    except ProviderError as e:
        error = str(e)
    mapped = sum(1 for f in items if f["div"])
    return templates.TemplateResponse(request, "fixtures.html", {
        "catalog": catalog, "items": items, "day": day, "error": error,
        "mapped": mapped, "n_slips": 10, "w": 0.5})


@app.post("/fixtures/predict", response_class=HTMLResponse)
def fixtures_predict(request: Request,
                     date: str = Form(...),
                     fid: list[int] = Form(default=[]),
                     n_slips: int = Form(10),
                     w: float = Form(0.5)):
    """Predict selected live fixtures using live bookmaker odds where available."""
    rows, results, errors = [], [], []
    catalog = engine.catalog()
    try:
        by_id = {f["id"]: f for f in provider.fixtures(date)}
    except ProviderError as e:
        by_id, error = {}, str(e)
        errors.append(error)
    w = min(max(w, 0.0), 1.0)
    for fixture_id in fid[:50]:  # keep inside the free daily quota
        fx = by_id.get(fixture_id)
        if not fx:
            errors.append(f"Fixture {fixture_id} is not in the cached list for {date}")
            continue
        m = resolve_fixture(catalog, fx)
        if not m or m["score"] < 0.55:
            errors.append(f'{fx["home"]} vs {fx["away"]}: no reliable team mapping')
            continue
        try:
            odds_map = provider.odds(fixture_id)
        except ProviderError as e:
            odds_map = {}
            errors.append(f'{fx["home"]} vs {fx["away"]}: {e}')
        trio = (odds_map.get("1"), odds_map.get("X"), odds_map.get("2"))
        odds = trio if all(x and x > 1.0 for x in trio) else None
        rows.append({"league": m["div"], "home": m["home"], "away": m["away"],
                     "oh": odds[0] if odds else "", "od": odds[1] if odds else "",
                     "oa": odds[2] if odds else ""})
        try:
            results.append(engine.predict(m["div"], m["home"], m["away"], odds, w))
        except Exception as e:
            errors.append(f'{fx["home"]} vs {fx["away"]}: {e}')
    n_slips = min(max(n_slips, 1), 200)
    raw = top_slips([r["p"] for r in results], n_slips)
    slips = [{"p": p, "picks": [SYM[k] for k in ix]} for p, ix in raw]
    coverage = sum(s["p"] for s in slips) if slips else None
    return page(request, rows=rows, results=results, slips=slips, coverage=coverage,
                errors=errors, n_slips=n_slips, w=w)


@app.get("/top", response_class=HTMLResponse)
def top_picks(request: Request, date: str = "", max_n: int = 40,
              min_fair: float = 1.15, min_edge: float = DEFAULT_MIN_EDGE,
              min_price: float = DEFAULT_MIN_PRICE, bankroll: float = 1000,
              rank_by: str = "edge"):
    """Shortlist by model probability, rank by edge, then apply the BET/TRACK gate."""
    day = date or datetime.now().strftime("%Y-%m-%d")
    max_n = min(max(max_n, 1), 50)
    # Skip near-certainties (e.g. Over 0.5 at ~1.02) that would dominate every match.
    min_fair = min(max(min_fair, 1.01), 3.0)
    min_edge = min(max(min_edge, -0.5), 0.5)
    min_price = min(max(min_price, 1.01), 5.0)
    bankroll = min(max(bankroll, 100), 1_000_000)
    rank_by = "probability" if rank_by.lower() in ("probability", "prob", "p") else "edge"
    catalog, errors, candidates, rows = engine.catalog(), [], [], []
    unpriced = 0
    seen_fixtures = set()
    try:
        fixtures = provider.fixtures(day)
    except ProviderError as e:
        fixtures = []
        errors.append(str(e))
    for fx in fixtures:
        m = resolve_fixture(catalog, fx)
        if not m:
            continue
        try:
            mk = engine.predict(m["div"], m["home"], m["away"])["markets"]
        except Exception as e:
            errors.append(f'{fx["home"]} vs {fx["away"]}: {e}')
            continue
        eligible = [k for k in RANK_OPTIONS if mk[k] > 1e-9 and 1 / mk[k] >= min_fair]
        if not eligible:
            continue
        key = max(eligible, key=lambda k: mk[k])
        candidates.append({"fx": fx, "m": m, "key": key, "p": mk[key]})
    # Shortlist by model probability so odds are fetched only for these matches.
    candidates.sort(key=lambda c: (-c["p"], c["fx"]["time"]))
    methods = ("multiplicative", CONSERVATIVE)
    for c in candidates[:max_n]:
        fx, m, key, p = c["fx"], c["m"], c["key"], c["p"]
        price, book, quotes = None, None, []
        fair_by_method = {}
        try:
            quotes = provider.quotes(fx["id"])
            best = {}
            for q in quotes:
                if q["price"] > best.get(q["key"], 0):
                    best[q["key"]] = q["price"]
            price = best.get(key)
            matched = [q for q in quotes if q["key"] == key and q["price"] == price]
            book = matched[0]["book"] if matched else None
            fair_by_method = {mth: market_fair_probs(best, mth) for mth in methods}
        except ProviderError as e:
            if "daily limit" in str(e).lower():
                unpriced += 1  # cached fixtures are usable; missing quotes just cannot BET
            else:
                errors.append(f'{fx["home"]} vs {fx["away"]}: {e}')
        fair_p = conservative_fair(fair_by_method, key)
        base_p = fair_by_method.get("multiplicative", {}).get(key, {}).get("p")
        margin = fair_by_method.get("multiplicative", {}).get(key, {}).get("overround")
        edge = p - fair_p if fair_p is not None else None
        is_bet, reasons = should_bet(
            edge=edge, price=price, quote_age=provider.cache_age(f"odds_{fx['id']}"),
            min_edge=min_edge, min_price=min_price,
            seen=seen_fixtures, fixture_id=fx["id"])
        no_bet = not is_bet
        row = {"league": m["div"], "home": m["home"], "away": m["away"],
               "time": fx["time"], "key": key, "label": OPTION_LABEL[key],
               "p": p, "price": price, "fair": 1 / p if p > 1e-9 else None,
               "ev": p * price - 1 if price and price > 1.0 else None,
               "edge": edge, "market_p": fair_p, "base_p": base_p,
               "book": book, "margin": margin, "no_bet": no_bet,
               "reason": "; ".join(reasons), "id": fx["id"]}
        row["stake"] = suggested_stake_pct(row)
        rows.append(row)
        # /top only ever writes 'latest'; 'close' is reserved for the forced
        # near-kickoff pull in app/closer.py so CLV has a credible reference.
        store.record_snapshot(day, fx["id"], key, "pick", price, book,
                              p, fair_p, base_p, margin, quotes)
        store.record_snapshot(day, fx["id"], key, "latest", price, book,
                              p, fair_p, base_p, margin, quotes)
        if price is not None:
            store.record_pick(day, fx["id"], m["div"], m["home"], m["away"], key,
                              price, book, p, fair_p, edge, no_bet, row["reason"])
    store.refresh_results(fixtures)
    if rank_by == "edge":
        rows.sort(key=lambda r: (r["no_bet"], r["edge"] is None,
                                 -(r["edge"] if r["edge"] is not None else 0), -r["p"]))
    return templates.TemplateResponse(request, "top.html", {
        "catalog": catalog, "rows": rows, "day": day, "max_n": max_n,
        "min_fair": min_fair, "min_edge": min_edge, "min_price": min_price,
        "bankroll": bankroll, "rank_by": rank_by,
        "scenarios": stake_scenarios(rows, bankroll),
        "errors": errors, "unpriced": unpriced, "available": len(candidates)})


@app.get("/match", response_class=HTMLResponse)
def match(request: Request, league: str = "", home: str = "", away: str = ""):
    """Value finder: every market for one match; enter bookmaker odds to see the expected value."""
    qp, groups, error = request.query_params, [], None
    if league and home and away:
        try:
            if home == away:
                raise ValueError("home and away are the same team")
            for r in engine.menu(league, home, away):
                raw = qp.get("o_" + r["key"], "")
                try:
                    o = float(raw)
                except ValueError:
                    o = 0.0
                r["odds"] = raw
                r["ev"] = r["p"] * o - 1 if o > 1.0 else None
                if not groups or groups[-1][0] != r["group"]:
                    groups.append((r["group"], []))
                groups[-1][1].append(r)
        except Exception as e:
            error, groups = str(e), []
    return templates.TemplateResponse(request, "match.html", {
        "catalog": engine.catalog(), "groups": groups, "error": error,
        "sel": {"league": league, "home": home, "away": away}})


@app.get("/picks", response_class=HTMLResponse)
def picks_log(request: Request, errors: list[str] | None = None, include_track: bool = False):
    """Review logged picks, settlement, CLV and strata (no API calls here)."""
    errors = list(errors or [])
    rows = store.picks_with_clv()
    return templates.TemplateResponse(request, "picks.html", {
        "catalog": engine.catalog(), "rows": rows,
        "summary": store.summary(bets_only=True),
        "summary_all": store.summary(bets_only=False),
        "strata": stratify_picks(rows, bets_only=not include_track),
        "include_track": include_track, "errors": errors})


@app.post("/picks/refresh", response_class=HTMLResponse)
def picks_refresh(request: Request):
    """Re-fetch cached fixture lists for unresolved days and settle finished picks."""
    errors, refreshed = [], 0
    days = sorted({r["day"] for r in store.picks_with_clv() if r["won"] is None})[-7:]
    for day in days:
        try:
            refreshed += store.refresh_results(provider.fixtures(day))
        except ProviderError as e:
            errors.append(f"{day}: {e}")
    return picks_log(request, errors=errors + ([f"Settled {refreshed} pick(s)."] if refreshed else []))


@app.post("/snapshots/collect", response_class=HTMLResponse)
def snapshots_collect(request: Request, max_calls: int = 10, retry: bool = False):
    """Force fresh odds for BET rows near kickoff (never more than the daily cap)."""
    max_calls = min(max(max_calls, 1), 30)
    result = collect_closes(store, provider, max_calls=max_calls, retry=retry)
    msg = (f"Close pull: {result['calls']}/{result['budget']} call(s), "
           f"{result['stored']} snapshot(s), {result['skipped']} skipped.")
    return picks_log(request, errors=[msg] + result["errors"])


def _close_loop():
    while True:
        try:
            collect_closes(store, provider, max_calls=10)
        except Exception:  # the collector must never take down the web app
            pass
        time.sleep(600)


@app.on_event("startup")
def _start_close_collector():
    if os.environ.get("CLOSE_COLLECTOR", "").lower() in ("1", "true", "yes"):
        threading.Thread(target=_close_loop, daemon=True,
                         name="close-collector").start()
