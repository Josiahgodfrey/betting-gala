"""Kambi odds client: the single source of truth for bookmaker prices.

Kambi is the public offering CDN behind Unibet (and the original backend of the
`soccerapi` package). `soccerapi` 0.8.0 is no longer usable: it points at the retired
`eu-offering.kambicdn.org` host, parses only positional outcomes and assumes every
over/under line is 2.5. This module keeps soccerapi's idea (competition listView ->
per-match odds) but targets the current host and parses every full-time market by
stable criterion ids and outcome types, so line and side are never guessed.

Stdlib only (no pandas/numpy), no API key, nothing secret is sent or logged. Responses
are cached on disk and requests are paced politely; there is no daily quota.
"""
import difflib
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://eu1.offering-api.kambicdn.com/offering/v2018"
OPERATOR = "ub"          # Unibet
BOOK = "Unibet"
PARAMS = {"lang": "en_GB", "market": "GB"}
USER_AGENT = "Mozilla/5.0 (compatible; odds-client)"

# CSV league key (app.data Div) -> Kambi '<country>/<league>' termKey path. Verified
# against the live CDN; off-season leagues still resolve but list no events.
KAMBI_PATHS = {
    "E0": "england/premier_league", "E1": "england/the_championship",
    "E2": "england/league_one", "E3": "england/league_two", "EC": "england/national_league",
    "SC0": "scotland/scottish_premiership", "SC1": "scotland/championship",
    "SC2": "scotland/league_one", "SC3": "scotland/league_two",
    "D1": "germany/bundesliga", "D2": "germany/2__bundesliga",
    "I1": "italy/serie_a", "I2": "italy/serie_b",
    "SP1": "spain/la_liga", "SP2": "spain/la_liga_2",
    "F1": "france/ligue_1", "F2": "france/ligue_2",
    "N1": "netherlands/eredivisie", "B1": "belgium/jupiler_pro_league",
    "P1": "portugal/primeira_liga", "T1": "turkey/super_lig", "G1": "greece/super_league",
    "ARG:Liga Profesional": "argentina/liga_profesional_argentina",
    "AUT:Bundesliga": "austria/bundesliga",
    "BRA:Serie A": "brazil/brasileirao_serie_a",
    "CHN:Super League": "china/super_league",
    "DNK:Superliga": "denmark/superligaen",
    "FIN:Veikkausliiga": "finland/veikkausliiga",
    "IRL:Premier Division": "ireland/premier_division",
    "JPN:J1 League": "japan/j1-league",
    "MEX:Liga MX": "mexico/liga_mx",
    "NOR:Eliteserien": "norway/eliteserien",
    "POL:Ekstraklasa": "poland/ekstraklasa",
    "ROU:Superliga": "romania/liga_i",
    "RUS:Premier League": "russia/premier_league",
    "SWE:Allsvenskan": "sweden/allsvenskan",
    "SWZ:Super League": "switzerland/super_league",
    "USA:MLS": "usa/mls",
}

# Full-time markets only, keyed by Kambi criterion id (language independent). The
# English label is a fallback in case an id is ever re-issued.
CRITERIA = {
    1001159858: "result", 1001159922: "double", 1001642858: "btts",
    1001159926: "goals", 1001159897: "corners",
}
CRITERIA_LABELS = {"Full Time": "result", "Double Chance": "double",
                   "Both Teams To Score": "btts", "Total Goals": "goals",
                   "Total Corners": "corners"}
OUTCOME_KEYS = {
    "result": {"OT_ONE": "1", "OT_CROSS": "X", "OT_TWO": "2"},
    "double": {"OT_ONE_OR_CROSS": "1X", "OT_ONE_OR_TWO": "12", "OT_CROSS_OR_TWO": "X2"},
    "btts": {"OT_YES": "BTTS", "OT_NO": "NBTTS"},
}
LINE_PREFIX = {"goals": "", "corners": "C"}   # matches providers.LINES key format
SIDES = {"OT_OVER": "O", "OT_UNDER": "U"}

LIST_TTL = 600     # league event lists
EVENT_TTL = 600    # per-match prices; well inside the gate's 1-hour quote age
MIN_INTERVAL = 0.4  # seconds between network requests (no quota, but be polite)
MAX_KICKOFF_GAP = 90 * 60


class KambiError(Exception):
    """Kambi unreachable or returned something we cannot parse."""


# Letters NFKD does not decompose; without this 'Tromsø' would become 'troms'.
TRANSLIT = str.maketrans({"ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "ß": "ss", "đ": "d",
                          "Đ": "D", "ł": "l", "Ł": "L", "ı": "i", "þ": "th", "ð": "d"})


def _ascii(name):
    text = str(name or "").translate(TRANSLIT)
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def norm(name):
    return re.sub(r"[^a-z0-9]", "", _ascii(name))


def _tokens(name):
    return [t for t in re.split(r"[^a-z0-9]+", _ascii(name)) if t]


def name_score(a, b):
    """Similarity of two team names in [0, 1].

    Whole-word containment ('Ipswich' in 'Ipswich Town', 'Sociedad' in 'Real Sociedad')
    scores 0.9 because books add or drop 'FC', 'City', 'Town'. Substrings inside a word
    do not count, so 'Troms' never matches 'Stromsgodset'.
    """
    x, y = norm(a), norm(b)
    if not x or not y:
        return 0.0
    if x == y:
        return 1.0
    ta, tb = _tokens(a), _tokens(b)
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if short and len("".join(short)) >= 4 and all(t in long_ for t in short):
        return 0.9
    return difflib.SequenceMatcher(None, x, y).ratio()


def parse_time(value):
    """ISO timestamp -> aware UTC datetime, or None."""
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_events(payload):
    """listView JSON -> [{id, home, away, start, state}] for real matches only."""
    out = []
    for item in (payload or {}).get("events", []):
        ev = item.get("event", {})
        if not ev.get("homeName") or not ev.get("awayName"):
            continue  # outrights / specials have no home/away
        out.append({"id": ev.get("id"), "home": ev["homeName"], "away": ev["awayName"],
                    "start": ev.get("start"), "state": ev.get("state")})
    return out


def parse_quotes(payload, book=BOOK):
    """betoffer/event JSON -> [{book, key, price}] in the app's market-key format.

    Only OPEN outcomes of non-suspended full-time offers are returned; prices are
    Kambi's integer odds / 1000 and lines are Kambi's integer line / 1000.
    """
    out = []
    for bo in (payload or {}).get("betOffers", []):
        crit = bo.get("criterion", {})
        kind = CRITERIA.get(crit.get("id")) or CRITERIA_LABELS.get(crit.get("englishLabel"))
        if not kind or bo.get("suspended"):
            continue
        for o in bo.get("outcomes", []):
            if o.get("status", "OPEN") != "OPEN" or not o.get("odds"):
                continue
            price = o["odds"] / 1000.0
            if not 1.01 <= price < 1000:
                continue
            if kind in OUTCOME_KEYS:
                key = OUTCOME_KEYS[kind].get(o.get("type"))
            else:
                side, line = SIDES.get(o.get("type")), o.get("line")
                key = (f"{LINE_PREFIX[kind]}{side}{line / 1000.0:g}"
                       if side and line is not None else None)
            if key:
                out.append({"book": book, "key": key, "price": price})
    return out


def event_state(payload):
    evs = (payload or {}).get("events") or [{}]
    return evs[0].get("state")


def best_prices(quotes):
    best = {}
    for q in quotes or []:
        if q["price"] > best.get(q["key"], 0):
            best[q["key"]] = q["price"]
    return best


def match_event(events, home_names, away_names, kickoff=None,
                max_gap=MAX_KICKOFF_GAP):
    """Pick the Kambi event for one fixture, or None when no candidate is convincing.

    home_names / away_names hold every spelling we know (API-Football and CSV). The
    kickoff must agree within `max_gap`; a near-exact kickoff lets weaker names pass,
    because two different fixtures of one league rarely start at the same minute.
    """
    best, best_score = None, 0.0
    for ev in events:
        gap = None
        if kickoff is not None:
            start = parse_time(ev.get("start"))
            if start is None:
                continue
            gap = abs((start - kickoff).total_seconds())
            if gap > max_gap:
                continue
        h = max(name_score(ev["home"], n) for n in home_names)
        a = max(name_score(ev["away"], n) for n in away_names)
        score = (h + a) / 2
        strict = h >= 0.6 and a >= 0.6
        timed = gap is not None and gap <= 600 and score >= 0.55 and min(h, a) >= 0.35
        if (strict or timed) and score > best_score:
            best, best_score = ev, score
    return best


class Kambi:
    """Cached, paced HTTP client for the Kambi offering API."""

    def __init__(self, cache_dir, operator=OPERATOR, fetch=None, min_interval=MIN_INTERVAL):
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.operator = operator
        self._fetch = fetch or self._http
        self._min_interval = min_interval
        self._last = 0.0
        self._lock = threading.Lock()

    # --- transport -------------------------------------------------------------
    def _http(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise KambiError(f"Kambi HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise KambiError(f"Kambi request failed: {type(e).__name__}") from e

    def _file(self, key):
        return self.cache / f"kambi_{re.sub(r'[^A-Za-z0-9_.-]', '_', key)}.json"

    def age(self, key):
        f = self._file(key)
        return max(0.0, time.time() - f.stat().st_mtime) if f.exists() else None

    def _get(self, path, key, ttl, force=False):
        f = self._file(key)
        if not force and f.exists() and time.time() - f.stat().st_mtime < ttl:
            try:
                return json.loads(f.read_text(encoding="utf-8")).get("data")
            except (OSError, ValueError):
                pass
        url = f"{BASE}/{self.operator}/{path}?{urllib.parse.urlencode(PARAMS)}"
        with self._lock:
            wait = self._min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            data = self._fetch(url)
        # A 404 (league not offered / event gone) is cached as None, so it is not retried
        # on every page view.
        f.write_text(json.dumps({"data": data}), encoding="utf-8")
        return data

    # --- public API -------------------------------------------------------------
    def league_events(self, div, force=False):
        path = KAMBI_PATHS.get(div)
        if not path:
            return []
        data = self._get(f"listView/football/{path}/all/matches.json",
                         f"list_{path}", LIST_TTL, force)
        return parse_events(data)

    def event(self, event_id, force=False):
        """Raw per-match payload (all bet offers), or None when Kambi dropped it."""
        return self._get(f"betoffer/event/{int(event_id)}.json", f"event_{int(event_id)}",
                         EVENT_TTL, force)

    def event_age(self, event_id):
        return self.age(f"event_{int(event_id)}")

    def find_event(self, div, home_names, away_names, kickoff=None, force=False):
        return match_event(self.league_events(div, force), home_names, away_names, kickoff)
