"""Persistent pick and odds-snapshot log for closing-line-value analysis.

Every /top run records the quoted prices it actually saw, the model probability
and the devigged fair probability.  A later snapshot (preferentially captured
after kickoff) supplies the closing reference.  Nothing here makes an API call:
all data comes from responses the app already fetched.
"""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRE = ("NS", "TBD", "POSTP")
DC = {"1X": ("1", "X"), "X2": ("X", "2"), "12": ("1", "2")}
LINE = re.compile(r"^([OU])(\d+(?:\.\d+)?)$")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def market_won(key, hg, ag):
    """Whether a goal market won, or None when the score is unavailable."""
    if hg is None or ag is None:
        return None
    result = "1" if hg > ag else ("X" if hg == ag else "2")
    if key in ("1", "X", "2"):
        return result == key
    if key in DC:
        return result in DC[key]
    if key in ("BTTS", "NBTTS"):
        btts = hg > 0 and ag > 0
        return btts if key == "BTTS" else not btts
    m = LINE.match(key)
    if m:
        goals = hg + ag
        line = float(m.group(2))
        if goals == line:
            return None  # push: no win, no loss
        return goals > line if m.group(1) == "O" else goals < line
    return None


class Store:
    def __init__(self, directory=None):
        self.dir = Path(directory or os.environ.get("STORE_DIR") or (ROOT / "storage"))
        self.dir.mkdir(parents=True, exist_ok=True)
        self.db = self.dir / "picks.sqlite3"
        self._init()

    @contextmanager
    def _conn(self):
        c = sqlite3.connect(self.db, timeout=15)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def _init(self):
        with self._conn() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS snapshots (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              fixture_id INTEGER NOT NULL,
              day TEXT NOT NULL,
              market_key TEXT NOT NULL,
              phase TEXT NOT NULL,
              price REAL, book TEXT,
              model_p REAL, fair_p REAL, base_p REAL, overround REAL,
              captured_at TEXT NOT NULL,
              quotes TEXT,
              UNIQUE(fixture_id, market_key, phase)
            );
            CREATE TABLE IF NOT EXISTS picks (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              day TEXT NOT NULL,
              fixture_id INTEGER NOT NULL,
              league TEXT, home TEXT, away TEXT,
              market_key TEXT NOT NULL,
              price REAL NOT NULL, book TEXT,
              model_p REAL, fair_p REAL, edge REAL,
              no_bet INTEGER NOT NULL DEFAULT 0,
              status TEXT NOT NULL DEFAULT 'open',
              won INTEGER,
              created_at TEXT NOT NULL,
              UNIQUE(day, fixture_id, market_key)
            );
            CREATE TABLE IF NOT EXISTS close_attempts (
              fixture_id INTEGER NOT NULL,
              day TEXT NOT NULL,
              attempted_at TEXT NOT NULL,
              status TEXT NOT NULL,
              detail TEXT,
              UNIQUE(fixture_id, day)
            );
            CREATE INDEX IF NOT EXISTS idx_close_attempts_at ON close_attempts(attempted_at);
            CREATE INDEX IF NOT EXISTS idx_picks_day ON picks(day);
            -- Bets the user actually placed, chosen from the logged picks. The pick row
            -- stays immutable; stake and the price really obtained live here.
            CREATE TABLE IF NOT EXISTS my_bets (
              pick_id INTEGER PRIMARY KEY REFERENCES picks(id),
              stake REAL NOT NULL DEFAULT 1,
              price REAL,
              placed_at TEXT NOT NULL
            );
            """)
            cols = {r[1] for r in c.execute("PRAGMA table_info(picks)")}
            if "reason" not in cols:
                c.execute("ALTER TABLE picks ADD COLUMN reason TEXT")

    def record_snapshot(self, day, fixture_id, market_key, phase, price, book,
                        model_p, fair_p, base_p, overround, quotes):
        """Store a price snapshot. 'pick' is immutable; 'close' is only set once."""
        with self._conn() as c:
            if phase in ("pick", "close"):
                c.execute("""INSERT OR IGNORE INTO snapshots
                    (fixture_id, day, market_key, phase, price, book, model_p, fair_p,
                     base_p, overround, captured_at, quotes)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (fixture_id, day, market_key, phase, price, book, model_p,
                           fair_p, base_p, overround, _now(),
                           json.dumps(quotes or [])))
            else:
                c.execute("""INSERT INTO snapshots
                    (fixture_id, day, market_key, phase, price, book, model_p, fair_p,
                     base_p, overround, captured_at, quotes)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(fixture_id, market_key, phase) DO UPDATE SET
                      price=excluded.price, book=excluded.book,
                      fair_p=excluded.fair_p, base_p=excluded.base_p,
                      overround=excluded.overround, captured_at=excluded.captured_at,
                      quotes=excluded.quotes""",
                          (fixture_id, day, market_key, phase, price, book, model_p,
                           fair_p, base_p, overround, _now(),
                           json.dumps(quotes or [])))

    def record_pick(self, day, fixture_id, league, home, away, market_key,
                    price, book, model_p, fair_p, edge, no_bet, reason=None):
        with self._conn() as c:
            c.execute("""INSERT OR IGNORE INTO picks
                (day, fixture_id, league, home, away, market_key, price, book,
                 model_p, fair_p, edge, no_bet, reason, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (day, fixture_id, league, home, away, market_key, price, book,
                       model_p, fair_p, edge, int(bool(no_bet)), reason or "", _now()))

    def bet_fixtures(self, day):
        """Fixture ids already logged as BET for a day (the daily BET cap counts these)."""
        with self._conn() as c:
            return {r[0] for r in c.execute(
                "SELECT DISTINCT fixture_id FROM picks WHERE day=? AND no_bet=0", (day,))}

    def close_candidates(self, lo_day, hi_day):
        """BET rows in the date window that still lack a collector-sourced close."""
        sql = """
        SELECT pk.day, pk.fixture_id, pk.market_key, pk.model_p
        FROM picks pk
        WHERE pk.no_bet=0 AND pk.day BETWEEN ? AND ?
          AND NOT EXISTS (
            SELECT 1 FROM snapshots s
            WHERE s.fixture_id=pk.fixture_id AND s.market_key=pk.market_key
              AND s.phase='close')
        ORDER BY pk.day, pk.fixture_id
        """
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql, (lo_day, hi_day))]

    def close_attempted(self, fixture_id, day):
        with self._conn() as c:
            return c.execute("SELECT 1 FROM close_attempts WHERE fixture_id=? AND day=?",
                             (fixture_id, day)).fetchone() is not None

    def close_calls_today(self, day):
        with self._conn() as c:
            return c.execute("SELECT COUNT(*) FROM close_attempts WHERE attempted_at LIKE ?",
                             (day + "%",)).fetchone()[0]

    def record_close_attempt(self, fixture_id, day, status, detail=""):
        with self._conn() as c:
            c.execute("""INSERT INTO close_attempts
                (fixture_id, day, attempted_at, status, detail)
                VALUES (?,?,?,?,?)
                ON CONFLICT(fixture_id, day) DO UPDATE SET
                  attempted_at=excluded.attempted_at, status=excluded.status,
                  detail=excluded.detail""",
                      (fixture_id, day, _now(), status, (detail or "")[:300]))

    def refresh_results(self, fixtures):
        """Update open picks from already-fetched fixture data (no API calls here)."""
        changed = 0
        with self._conn() as c:
            open_ids = {r[0] for r in c.execute("SELECT DISTINCT fixture_id FROM picks WHERE won IS NULL")}
            for fx in fixtures:
                if fx.get("id") not in open_ids:
                    continue
                status = fx.get("status", "")
                hg, ag = fx.get("home_goals"), fx.get("away_goals")
                if status not in ("FT", "AET", "PEN") or hg is None or ag is None:
                    continue
                rows = c.execute("SELECT id, market_key FROM picks WHERE fixture_id=? AND won IS NULL",
                                 (fx["id"],)).fetchall()
                for r in rows:
                    won = market_won(r["market_key"], hg, ag)
                    if won is None:
                        continue
                    c.execute("UPDATE picks SET status='settled', won=? WHERE id=?", (int(won), r["id"]))
                    changed += 1
        return changed

    def picks_with_clv(self):
        """All picks joined to their taken and latest/closing price snapshots."""
        sql = """
        SELECT pk.*, p.price AS taken_price, p.book AS taken_book,
               p.captured_at AS taken_at, p.fair_p AS taken_fair_p,
               COALESCE(cl.price, la.price) AS ref_price,
               CASE WHEN cl.price IS NOT NULL THEN 'close' ELSE 'latest' END AS ref_phase,
               COALESCE(cl.fair_p, la.fair_p) AS ref_fair_p,
               COALESCE(cl.captured_at, la.captured_at) AS ref_at
        FROM picks pk
        LEFT JOIN snapshots p  ON p.fixture_id=pk.fixture_id  AND p.market_key=pk.market_key AND p.phase='pick'
        LEFT JOIN snapshots cl ON cl.fixture_id=pk.fixture_id AND cl.market_key=pk.market_key AND cl.phase='close'
        LEFT JOIN snapshots la ON la.fixture_id=pk.fixture_id AND la.market_key=pk.market_key AND la.phase='latest'
        ORDER BY pk.day DESC, pk.id DESC
        """
        with self._conn() as c:
            rows = [dict(r) for r in c.execute(sql)]
        # Positive CLV = you beat the close: the price you took is longer than the
        # reference, and the reference's no-vig probability for your side is higher
        # than it was when you took it (the market moved toward your pick).
        for r in rows:
            taken, ref = r.get("taken_price"), r.get("ref_price")
            r["odds_clv"] = taken / ref - 1.0 if taken and ref else None
            r["novig_clv"] = (r["ref_fair_p"] - r["taken_fair_p"]
                              if r.get("taken_fair_p") is not None and r.get("ref_fair_p") is not None
                              else None)
        return rows

    def summary(self, bets_only=True):
        rows = [r for r in self.picks_with_clv()
                if (not bets_only or not r["no_bet"]) and r["won"] is not None]
        n = len(rows)
        wins = sum(1 for r in rows if r["won"])
        roi = (sum((r["price"] * r["won"]) - 1 for r in rows) / n) if n else None
        clv = [r["odds_clv"] for r in rows if r["odds_clv"] is not None]
        noc = [r["novig_clv"] for r in rows if r["novig_clv"] is not None]
        return {
            "n": n, "wins": wins,
            "hit_rate": wins / n if n else None,
            "roi": roi,
            "odds_clv": sum(clv) / len(clv) if clv else None,
            "novig_clv": sum(noc) / len(noc) if noc else None,
            "beat_close": sum(1 for x in clv if x > 0) / len(clv) if clv else None,
        }

    # --- the user's own bets -----------------------------------------------------
    def set_my_bets(self, day, selections):
        """Replace the placed-bet set for one day.

        selections: {pick_id: (stake, price_or_None)}. Settled picks are locked: they
        can be neither added nor removed nor edited, so results cannot be chosen in
        hindsight. Returns counts {added, updated, removed, locked}.
        """
        out = {"added": 0, "updated": 0, "removed": 0, "locked": 0}
        with self._conn() as c:
            picks = {r["id"]: r["won"] for r in c.execute(
                "SELECT id, won FROM picks WHERE day=?", (day,))}
            existing = {r[0] for r in c.execute(
                "SELECT mb.pick_id FROM my_bets mb JOIN picks p ON p.id=mb.pick_id WHERE p.day=?",
                (day,))}
            settled = {pid for pid, won in picks.items() if won is not None}
            for pid in existing - set(selections):
                if pid in settled:
                    out["locked"] += 1
                    continue
                c.execute("DELETE FROM my_bets WHERE pick_id=?", (pid,))
                out["removed"] += 1
            for pid, (stake, price) in selections.items():
                if pid not in picks:
                    continue  # not a pick of this day
                if pid in settled:
                    # Any attempt to reselect an already-settled pick is refused and
                    # reported, even when it was already in the saved set.
                    out["locked"] += 1
                    continue
                if pid in existing:
                    c.execute("UPDATE my_bets SET stake=?, price=? WHERE pick_id=?",
                              (stake, price, pid))
                    out["updated"] += 1
                else:
                    c.execute("INSERT INTO my_bets (pick_id, stake, price, placed_at) VALUES (?,?,?,?)",
                              (pid, stake, price, _now()))
                    out["added"] += 1
        return out

    def my_bets(self):
        """Placed bets joined to their pick, CLV and result, with P/L in stake units."""
        with self._conn() as c:
            mine = {r["pick_id"]: dict(r) for r in c.execute("SELECT * FROM my_bets")}
        rows = []
        for r in self.picks_with_clv():
            mb = mine.get(r["id"])
            if not mb:
                continue
            price = mb["price"] or r["price"]
            stake = mb["stake"]
            row = dict(r, stake=stake, my_price=price, placed_at=mb["placed_at"])
            row["pnl"] = (None if r["won"] is None
                          else stake * (price - 1.0) if r["won"] else -stake)
            # CLV of the price you actually got against the same reference.
            row["my_clv"] = price / r["ref_price"] - 1.0 if r.get("ref_price") else None
            rows.append(row)
        return rows


def summarise_bets(rows):
    """Stake-weighted results for a list of my_bets() rows."""
    settled = [r for r in rows if r["pnl"] is not None]
    staked = sum(r["stake"] for r in settled)
    pnl = sum(r["pnl"] for r in settled)
    clv = [r["my_clv"] for r in rows if r.get("my_clv") is not None]
    return {
        "n": len(rows), "settled": len(settled), "open": len(rows) - len(settled),
        "wins": sum(1 for r in settled if r["won"]),
        "hit_rate": (sum(1 for r in settled if r["won"]) / len(settled)) if settled else None,
        "staked": staked, "pnl": pnl if settled else None,
        "roi": pnl / staked if staked else None,
        "clv": sum(clv) / len(clv) if clv else None, "clv_n": len(clv),
        "track": sum(1 for r in rows if r["no_bet"]),
    }
