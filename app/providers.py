"""Fixture providers.

Kambi (Unibet) is the primary source: it needs no key and supplies the fixture
list and every execution price. API-Football is an optional fill-in used only for
final-score enrichment and sharp multi-book quotes; its key is read from the
environment (or a local .env for development) and is never returned to templates
or logged. When that key is absent the app degrades honestly — cached results are
still used and fresh BETs fail closed as TRACK — instead of raising a page error.
"""
import difflib
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from .data import _norm
from .kambi import KAMBI_PATHS, Kambi, KambiError, parse_events, parse_time

BASE = "https://v3.football.api-sports.io"
ROOT = Path(__file__).resolve().parent.parent
LINE = re.compile(r"^(over|under)\s*([0-9]+(?:\.[0-9]+)?)$", re.I)

# Bet names whose values are fixed labels rather than "Over 2.5" style lines.
LABELS = {
    "Match Winner": {"Home": "1", "Draw": "X", "Away": "2"},
    "Double Chance": {"Home/Draw": "1X", "Home/Away": "12", "Draw/Away": "X2"},
    "Both Teams Score": {"Yes": "BTTS", "No": "NBTTS"},
}
# Bet names carrying an over/under line in the value text.
LINES = {"Goals Over/Under": "", "Corners Over Under": "C", "Cards Over/Under": "K"}

# API league names that mean the same competition as a CSV league key. Without
# these, country-only fallback can attach youth/lower divisions to the top-flight
# CSV and produce bets on the wrong competition.
LEAGUE_ALIASES = {
    # Small-league country files: API league name -> CSV league name.
    "ARG": {"ligaprofesionalargentina": "Liga Profesional"},
    "ROU": {"ligai": "Superliga"},
    "USA": {"majorleaguesoccer": "MLS"},
    # Main-league season archives: API league name -> CSV Div code.
    "E0": {"premierleague": "E0"},
    "E1": {"championship": "E1"},
    "E2": {"leagueone": "E2"},
    "E3": {"leaguetwo": "E3"},
    "EC": {"nationalleague": "EC", "conference": "EC"},
    "SC0": {"premiership": "SC0"},
    "SC1": {"championship": "SC1"},
    "SC2": {"leagueone": "SC2"},
    "SC3": {"leaguetwo": "SC3"},
    "D1": {"bundesliga": "D1"},
    "D2": {"2bundesliga": "D2"},
    "I1": {"seriea": "I1"},
    "I2": {"serieb": "I2"},
    "SP1": {"laliga": "SP1"},
    "SP2": {"segundadivision": "SP2"},
    "F1": {"ligue1": "F1"},
    "F2": {"ligue2": "F2"},
    "N1": {"eredivisie": "N1"},
    "B1": {"jupilerproleague": "B1"},
    "P1": {"primeiraliga": "P1"},
    "T1": {"superlig": "T1"},
    "G1": {"superleague1": "G1"},
}
# Team-name variants seen in API-Football but not in the CSV files. Keyed by CSV
# file prefix so "Rapid" cannot be confused with another country's club.
TEAM_ALIASES = {
    "AUT": {"wsgwattens": "Tirol"},
    "SWE": {"aikstockholm": "AIK"},
    "ROU": {"rapid": "FC Rapid Bucuresti"},
}


class ProviderError(Exception):
    """Provider unavailable, out of quota, or API returned an error."""


def _env_key(name):
    v = os.environ.get(name)
    if v:
        return v.strip().strip('"').strip("'")
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith("#") or "=" not in line:
                continue
            k, val = line.split("=", 1)
            if k.strip() == name:
                return val.strip().strip('"').strip("'")
    return ""


class ApiFootball:
    def __init__(self, cache_dir=None, max_daily=90):
        self.key = _env_key("API_FOOTBALL_KEY")
        self.cache = Path(cache_dir or os.environ.get("CACHE_DIR") or (ROOT / "cache"))
        self.cache.mkdir(parents=True, exist_ok=True)
        self.max_daily = max_daily
        self.counter = self.cache / "api_football_calls.json"
        self._last_request = 0.0  # free plan allows 10 requests/minute

    @property
    def enabled(self):
        return bool(self.key)

    def _throttle(self):
        wait = 6.5 - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def _calls(self):
        today = datetime.now().strftime("%Y-%m-%d")
        try:
            d = json.loads(self.counter.read_text(encoding="utf-8"))
            if d.get("date") != today:
                d = {"date": today, "count": 0}
        except (OSError, ValueError):
            d = {"date": today, "count": 0}
        return d

    def _reserve(self):
        d = self._calls()
        if d["count"] >= self.max_daily:
            raise ProviderError(f"API-Football daily limit reached ({self.max_daily} calls). "
                                "Cached data is still available; try again tomorrow.")
        d["count"] += 1
        self.counter.write_text(json.dumps(d), encoding="utf-8")

    @property
    def remaining(self):
        """API calls left today under our internal (stricter) cap."""
        return max(0, self.max_daily - self._calls()["count"])

    def _limit_path(self):
        return self.cache / "api_football_limit.json"

    def _mark_limit(self):
        """Remember today's real provider limit so we stop making doomed calls."""
        self._limit_path().write_text(
            json.dumps({"date": datetime.now().strftime("%Y-%m-%d"), "limited": True}),
            encoding="utf-8")

    def _limit_active(self):
        try:
            d = json.loads(self._limit_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return d.get("limited") is True and d.get("date") == datetime.now().strftime("%Y-%m-%d")

    def _cached(self, cache_file):
        try:
            return json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _get(self, path, params, key, ttl, force=False):
        cache_file = self.cache / f"{key}.json"
        if (not force and cache_file.exists()
                and datetime.now().timestamp() - cache_file.stat().st_mtime < ttl):
            cached = self._cached(cache_file)
            if cached is not None:
                return cached
        # The provider's real quota can be lower than our internal guard (other
        # tools share the key). Once it says the day is exhausted, serve stale
        # cached data for ordinary reads, but never for a forced close pull.
        if self._limit_active():
            if not force:
                cached = self._cached(cache_file)
                if cached is not None:
                    return cached
            raise ProviderError("API-Football daily limit reached; "
                                "no fresh cached data for this request")
        if not self.enabled:
            raise ProviderError("API_FOOTBALL_KEY is not set")
        url = BASE + path + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"x-rapidapi-key": self.key,
                                                   "Accept": "application/json"})
        data = None
        for attempt in range(4):
            self._throttle()
            self._reserve()
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = json.load(r)
                break
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 3:
                    # The free-plan window is 60s even when Retry-After says 1.
                    self._last_request = time.monotonic()
                    time.sleep(65.0 if attempt >= 1 else 62.0)
                    continue
                raise ProviderError(f"API-Football HTTP {e.code}") from e
            except (urllib.error.URLError, TimeoutError, ValueError) as e:
                raise ProviderError(f"API-Football request failed: {type(e).__name__}") from e
        if data is None:
            raise ProviderError("API-Football request failed after retries")
        if data.get("errors"):
            err = data["errors"]
            err = err[0] if isinstance(err, list) else str(err)
            text = str(err).lower()
            if "limit" in text and ("day" in text or "requests" in text):
                self._mark_limit()
                if not force:
                    cached = self._cached(cache_file)
                    if cached is not None:
                        return cached
            raise ProviderError(f"API-Football: {err}")
        cache_file.write_text(json.dumps(data), encoding="utf-8")
        return data

    def cache_age(self, key):
        """Age in seconds of a cached payload, or None when it is absent."""
        f = self.cache / f"{key}.json"
        if not f.exists():
            return None
        return max(0.0, time.time() - f.stat().st_mtime)

    def fixtures(self, day):
        """All fixtures for YYYY-MM-DD, normalised to simple dicts."""
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day or ""):
            raise ProviderError("Date must be YYYY-MM-DD")
        raw = self._get("/fixtures", {"date": day}, f"fixtures_{day}", ttl=900)
        return self._normalise_fixtures(raw)

    def cached_fixtures(self, day):
        """Fixtures from a payload already on disk; never makes a request."""
        raw = self._cached(self.cache / f"fixtures_{day}.json")
        return self._normalise_fixtures(raw) if raw else []

    @staticmethod
    def _normalise_fixtures(raw):
        out = []
        for r in (raw or {}).get("response", []):
            fx, lg, tm = r["fixture"], r["league"], r["teams"]
            started = fx.get("date")
            try:
                time = datetime.fromisoformat(str(started).replace("Z", "+00:00")).strftime("%H:%M")
            except (TypeError, ValueError):
                time = ""
            out.append({
                "id": fx["id"], "date": started,
                "time": time,
                "status": (fx.get("status") or {}).get("short", ""),
                "home_goals": (fx.get("score") or {}).get("fulltime", {}).get("home"),
                "away_goals": (fx.get("score") or {}).get("fulltime", {}).get("away"),
                "league": lg["name"], "country": lg["country"], "league_id": lg["id"],
                "home": tm["home"]["name"], "away": tm["away"]["name"],
                "source": "api-football",
            })
        return sorted(out, key=lambda f: (f["time"], f["league"]))

    @staticmethod
    def _market_key(name, text):
        if name in LABELS:
            return LABELS[name].get(text)
        if name in LINES:
            m = LINE.match(text)
            if m:
                side = "O" if m.group(1).lower() == "over" else "U"
                return f"{LINES[name]}{side}{float(m.group(2)):g}"
        return None

    def quotes(self, fixture_id, force=False):
        """Every bookmaker quote as [{book, key, price}, ...] for pricing analysis.

        Uses the same cached payload as odds(), so exposing book identity costs
        no extra API requests. `force=True` bypasses the cache for near-close pulls.
        """
        raw = self._get("/odds", {"fixture": fixture_id}, f"odds_{fixture_id}",
                        ttl=3600, force=force)
        return self._parse_quotes(raw)

    def cached_quotes(self, fixture_id):
        """Quotes from an odds payload already on disk; never makes a request.

        Live prices now come from Kambi (app/odds.py). Odds cached before that switch
        stay readable so past days and logged picks keep their prices.
        """
        raw = self._cached(self.cache / f"odds_{fixture_id}.json")
        return self._parse_quotes(raw) if raw else []

    def _parse_quotes(self, raw):
        out = []
        for b in (raw.get("response") or [{}])[0].get("bookmakers", []):
            book = b.get("name", "") or "unknown"
            for bet in b.get("bets", []):
                for v in bet.get("values", []):
                    text, odd = str(v.get("value", "")).strip(), v.get("odd")
                    try:
                        price = float(odd)
                    except (TypeError, ValueError):
                        continue
                    if not 1.01 <= price < 1000:
                        continue
                    key = self._market_key(bet["name"], text)
                    if key:
                        out.append({"book": book, "key": key, "price": price})
        return out

    def odds(self, fixture_id):
        """Best decimal price per market key across bookmakers: {key: odd}."""
        best = {}
        for q in self.quotes(fixture_id):
            if q["price"] > best.get(q["key"], 0):
                best[q["key"]] = q["price"]
        return best


COUNTRY_NAMES = {
    "ARG": "Argentina", "AUT": "Austria", "BRA": "Brazil", "CHN": "China",
    "DNK": "Denmark", "FIN": "Finland", "IRL": "Ireland", "JPN": "Japan",
    "MEX": "Mexico", "NOR": "Norway", "POL": "Poland", "ROU": "Romania",
    "RUS": "Russia", "SWE": "Sweden", "SWZ": "Switzerland", "USA": "USA",
    "E0": "England", "E1": "England", "E2": "England", "E3": "England", "EC": "England",
    "SC0": "Scotland", "SC1": "Scotland", "SC2": "Scotland", "SC3": "Scotland",
    "D1": "Germany", "D2": "Germany", "I1": "Italy", "I2": "Italy",
    "SP1": "Spain", "SP2": "Spain", "F1": "France", "F2": "France",
    "N1": "Netherlands", "B1": "Belgium", "P1": "Portugal", "T1": "Turkey", "G1": "Greece",
}
KAMBI_STATE = {
    "NOT_STARTED": "NS", "STARTED": "LIVE", "ENDED": "FT",
    "POSTPONED": "POSTP", "CANCELLED": "CANC",
}


def _kambi_meta(div):
    """Display labels for a Kambi listView league keyed by the CSV Div code."""
    prefix, csv_league = _div_parts(div)
    league = csv_league.replace("_", " ").title()
    return COUNTRY_NAMES.get(prefix, prefix.title()), league


def _same_fixture(a, b):
    """Kambi event and API-Football fixture refer to the same match."""
    if (_norm(str(a.get("home") or "")) != _norm(str(b.get("home") or ""))
            or _norm(str(a.get("away") or "")) != _norm(str(b.get("away") or ""))):
        return False
    ka, kb = parse_time(a.get("date")), parse_time(b.get("date"))
    return ka is not None and kb is not None and abs((ka - kb).total_seconds()) <= 6 * 3600


class KambiProvider:
    """Primary Kambi fixture feed with optional API-Football fill-in.

    Kambi supplies the day's event list and all execution prices. API-Football is
    queried only when its key is configured, and only to add final scores/status
    or to fetch multi-book sharp quotes. A missing key is never an error here:
    cached payloads are reused and sharp checks fail closed as TRACK.
    """

    def __init__(self, cache_dir=None, kambi=None, api=None):
        self.cache = Path(cache_dir or os.environ.get("CACHE_DIR") or (ROOT / "cache"))
        self.cache.mkdir(parents=True, exist_ok=True)
        self.kambi = kambi or Kambi(self.cache)
        self.api = api if api is not None else ApiFootball(cache_dir=self.cache)

    @property
    def enabled(self):
        return True  # Kambi needs no key

    @property
    def sharp_available(self):
        return bool(self.api and self.api.enabled)

    @property
    def remaining(self):
        return self.api.remaining if self.sharp_available else 10 ** 6

    def _api_map_file(self, event_id):
        return self.cache / f"hybrid_api_fx_{int(event_id)}.json"

    def _mapped_api_id(self, event_id):
        try:
            return json.loads(self._api_map_file(event_id).read_text(encoding="utf-8"))["api_fixture_id"]
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _write_api_map(self, event_id, api_fixture_id):
        self._api_map_file(event_id).write_text(
            json.dumps({"api_fixture_id": api_fixture_id}), encoding="utf-8")

    def _api_fixtures(self, day):
        """Cached API fixtures, refreshed only when a key is configured."""
        cached = self.api.cached_fixtures(day) if hasattr(self.api, "cached_fixtures") else []
        if not self.sharp_available:
            return cached
        try:
            return self.api.fixtures(day)
        except ProviderError:
            return cached  # quota/network failures must not hide Kambi fixtures

    def fixtures(self, day):
        """Normalised Kambi events for YYYY-MM-DD, enriched from API when possible."""
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day or ""):
            raise ProviderError("Date must be YYYY-MM-DD")
        out, failed = [], 0
        for div in KAMBI_PATHS:
            try:
                events = self.kambi.league_events(div)
            except KambiError:
                failed += 1
                continue
            country, league = _kambi_meta(div)
            for ev in events:
                start = parse_time(ev.get("start"))
                if start is None or start.strftime("%Y-%m-%d") != day:
                    continue
                # league_events() yields parse_events() rows: {id, home, away, start, state}
                if not ev.get("home") or not ev.get("away"):
                    continue
                out.append({
                    "id": ev.get("id"), "date": ev.get("start"),
                    "time": start.strftime("%H:%M"),
                    "status": KAMBI_STATE.get(str(ev.get("state", "")).upper(), "NS"),
                    "home_goals": None, "away_goals": None,  # scores come from API-Football
                    "league": league, "country": country, "league_id": div, "div": div,
                    "home": ev["home"], "away": ev["away"],
                    "source": "kambi",
                })
        api_fixtures = self._api_fixtures(day)
        for fx in out:
            api_fx = next((a for a in api_fixtures if _same_fixture(fx, a)), None)
            if not api_fx:
                continue
            fx["api_fixture_id"] = api_fx["id"]
            self._write_api_map(fx["id"], api_fx["id"])
            if api_fx.get("home_goals") is not None:
                fx["home_goals"], fx["away_goals"] = api_fx["home_goals"], api_fx["away_goals"]
            if api_fx.get("status"):
                fx["status"] = api_fx["status"]
        if not out and failed == len(KAMBI_PATHS) and not api_fixtures:
            raise ProviderError("Kambi fixture feed unavailable and no cached fixtures for this date")
        # Without a key, cached API payloads still serve dates Kambi no longer lists.
        if not out:
            return api_fixtures
        return sorted(out, key=lambda f: (f["time"], f["league"]))

    def quotes(self, fixture_id, force=False):
        """Sharp multi-book quotes when API-Football is configured; [] otherwise."""
        api_id = self._mapped_api_id(fixture_id) or fixture_id
        if not self.sharp_available:
            if force:
                raise ProviderError("Sharp reference unavailable: no API-Football key is configured")
            return self.api.cached_quotes(api_id) if hasattr(self.api, "cached_quotes") else []
        try:
            return self.api.quotes(api_id, force=force)
        except ProviderError:
            if force:
                raise
            return self.api.cached_quotes(api_id)

    def cached_quotes(self, fixture_id):
        api_id = self._mapped_api_id(fixture_id) or fixture_id
        return self.api.cached_quotes(api_id) if hasattr(self.api, "cached_quotes") else []

    def cache_age(self, key):
        if str(key).startswith("odds_"):
            raw_id = str(key)[5:]
            mapped = self._mapped_api_id(raw_id)
            if mapped:
                key = f"odds_{mapped}"
        return self.api.cache_age(key) if hasattr(self.api, "cache_age") else None


def _div_parts(div):
    """Small-league keys are 'ARG:Liga X'; main-league keys are bare codes like 'E0'."""
    return div.split(":", 1) if ":" in div else (div, div)


def _match_team(name, teams, prefix=None):
    """Fuzzy-match an API team to CSV names, with a small prefix-scoped alias table."""
    norm = _norm(name)
    if not norm:
        return None, 0.0
    alias = TEAM_ALIASES.get(prefix, {}).get(norm)
    if alias and alias in teams:
        return alias, 1.0
    candidates = difflib.get_close_matches(norm, [_norm(t) for t in teams], n=1, cutoff=0.55)
    if not candidates:
        return None, 0.0
    for t in teams:
        if _norm(t) == candidates[0]:
            return t, difflib.SequenceMatcher(None, norm, _norm(t)).ratio()
    return None, 0.0


def resolve_fixture(catalog, fx):
    """Map an API fixture onto the CSV model's league key and team names.

    Country narrows the candidates, but the API league name must also match the
    CSV league (directly or via a known alias). This prevents youth/lower-division
    fixtures from being attached to a country's top-flight model.
    """
    # Kambi events already carry the exact CSV Div from the league path, so no
    # country/league guessing is needed (and lower divisions cannot leak in).
    div = fx.get("div") if fx.get("div") in catalog else None
    if not div:
        country = (fx["country"] or "").lower()
        cands = [d for d, c in catalog.items() if country and c["name"].lower().startswith(country)]
        if not cands:
            return None
        league = _norm(fx["league"])
        for d in cands:
            prefix, csv_league = _div_parts(d)
            alias = LEAGUE_ALIASES.get(prefix, {}).get(league)
            if (alias and _norm(alias) == _norm(csv_league)) or league == _norm(csv_league):
                div = d
                break
    if not div:
        return None
    prefix, _ = _div_parts(div)
    teams = catalog[div]["teams"]
    home, hs = _match_team(fx["home"], teams, prefix)
    away, as_ = _match_team(fx["away"], teams, prefix)
    if not home or not away or home == away:
        return None
    return {"div": div, "home": home, "away": away, "score": min(hs, as_)}
