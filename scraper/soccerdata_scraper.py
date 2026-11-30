"""Normalise soccerdata history into betting-gala enrichment CSVs.

This is an optional, offline-from-the-app CLI tool. It deliberately does not use
API-Football keys or alter model/betting logic. `soccerdata` is imported lazily so
the web app's unit tests do not need the scraper dependencies.

Two sources are supported:

* ``espn`` (default) — live match sheets with possession, shots, corners and cards.
  This uses soccerdata's schedule feed and cache, plus a small compatibility parser
  for ESPN's current summary JSON.
* ``understat`` — xG, non-penalty xG, PPDA, deep completions and expected points.
  Understat occasionally serves a maintenance page; the scraper fails clearly
  instead of caching a broken response.

Both write a separate CSV for validation. The model continues to fit on goals
only until a locked holdout evaluation proves a benefit.
"""
from __future__ import annotations

import argparse
import difflib
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = Path(__file__).resolve().parent / "config" / "teamname_replacements.json"
DEFAULT_OUTPUT = ROOT / "SCRAPED-DATA" / "enriched_matches.csv"
# The Docker image sets SOCCERDATA_DIR to a mounted cache path; prefer it when
# present so repeated container runs reuse the host-side cache.
DEFAULT_CACHE = Path(os.environ.get("SOCCERDATA_DIR") or ROOT / "storage" / "soccerdata")
DEFAULT_BASELINE = ROOT / "FOOTBALL-DATA"

# soccerdata canonical league key -> stable football-data.co.uk Div code.
CANONICAL_LEAGUES = {
    "ENG-Premier League": "E0",
    "ESP-La Liga": "SP1",
    "ITA-Serie A": "I1",
    "GER-Bundesliga": "D1",
    "FRA-Ligue 1": "F1",
}
LEAGUE_META = {
    "E0": ("England", "Premier League"),
    "SP1": ("Spain", "La Liga"),
    "I1": ("Italy", "Serie A"),
    "D1": ("Germany", "Bundesliga"),
    "F1": ("France", "Ligue 1"),
}
DEFAULT_LEAGUES = list(CANONICAL_LEAGUES)

# ESPN summary statistic name -> our Home*/Away* output suffix.
ESPN_STAT_MAP = {
    "possessionPct": "Possession",
    "totalShots": "Shots",
    "shotsOnTarget": "ShotsOnTarget",
    "blockedShots": "BlockedShots",
    "wonCorners": "Corners",
    "yellowCards": "YellowCards",
    "redCards": "RedCards",
    "foulsCommitted": "Fouls",
    "totalPasses": "Passes",
    "accuratePasses": "AccuratePasses",
    "passPct": "PassCompletion",
    "saves": "Saves",
}

UNDERSTAT_COLUMNS = [
    "HomeXG", "AwayXG", "HomeNPxG", "AwayNPxG", "HomePPDA", "AwayPPDA",
    "HomeDeepCompletions", "AwayDeepCompletions", "HomeExpectedPoints",
    "AwayExpectedPoints",
]
ESPN_COLUMNS = [
    f"{side}{name}" for name in ESPN_STAT_MAP.values() for side in ("Home", "Away")
]
OUTPUT_COLUMNS = [
    "Div", "Country", "League", "Season", "Date", "HomeTeam", "AwayTeam",
    "FTHG", "FTAG", "Source", "SourceGameId",
    *UNDERSTAT_COLUMNS,
    *ESPN_COLUMNS,
    "HasData", "HomeMapped", "AwayMapped",
]
FEATURE_COLUMNS = UNDERSTAT_COLUMNS + ESPN_COLUMNS
STAT_FIELDS = [
    "home_points", "away_points", "home_expected_points", "away_expected_points",
    "home_xg", "away_xg", "home_np_xg", "away_np_xg",
    "home_np_xg_difference", "away_np_xg_difference",
    "home_ppda", "away_ppda", "home_deep_completions", "away_deep_completions",
]
MATCH_KEY = ["Div", "Date", "HomeTeam", "AwayTeam"]


class ScraperSourceError(RuntimeError):
    """Raised when an upstream source returns data we cannot safely normalise."""


def _norm(value) -> str:
    """Same team-name normalisation idea as app.data._norm, without importing app."""
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", text.lower())


def load_team_replacements(path: Path | None = None) -> dict[str, str]:
    """Return source-team-name -> canonical-team-name mapping.

    The JSON file uses canonical names as keys and source variants as values,
    which is the format expected by soccerdata's teamname_replacements.json.
    """
    source = Path(path) if path else CONFIG_FILE
    data = json.loads(source.read_text(encoding="utf-8"))
    out: dict[str, str] = {}
    for canonical, variants in data.items():
        out[_norm(canonical)] = str(canonical)
        for variant in variants:
            out[_norm(variant)] = str(canonical)
    return out


def prepare_soccerdata_config(cache_dir: Path) -> Path:
    """Install/merge our team aliases into the project-controlled cache config.

    Must be called before importing soccerdata because it reads this file at
    import time. Existing user aliases are preserved.
    """
    cache_dir = Path(cache_dir)
    config_dir = cache_dir / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    destination = config_dir / "teamname_replacements.json"
    committed = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    merged: dict[str, list[str]] = {}
    if destination.exists():
        try:
            existing = json.loads(destination.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                for key, values in existing.items():
                    if isinstance(values, list):
                        merged[str(key)] = [str(v) for v in values]
        except (OSError, ValueError):
            pass
    for canonical, variants in committed.items():
        merged.setdefault(canonical, [])
        merged[canonical] = sorted(set(merged[canonical]) | set(variants))
    destination.write_text(json.dumps(merged, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return destination


def load_known_teams(data_dir: Path | None) -> dict[str, set[str]]:
    """Use the existing baked CSV/ZIP history to canonicalise scraped team names."""
    if not data_dir or not Path(data_dir).exists():
        return {}
    try:
        from app.data import load_matches  # lazy: keeps scraper tests dependency-light
        df = load_matches(data_dir, verbose=False)
    except Exception:
        return {}
    teams: dict[str, set[str]] = {}
    for div, group in df.groupby("Div"):
        teams[div] = set(group.HomeTeam.astype(str)) | set(group.AwayTeam.astype(str))
    return teams


def resolve_team(name, div: str, known: set[str], replacements: dict[str, str]):
    """Return (canonical_name, mapped_bool) for one scraped team name."""
    key = _norm(name)
    if not key:
        return "", False
    if key in replacements:
        return replacements[key], True
    known_by_key = {_norm(team): team for team in known if _norm(team)}
    if key in known_by_key:
        return known_by_key[key], True
    if known_by_key:
        close = difflib.get_close_matches(key, list(known_by_key), n=1, cutoff=0.82)
        if close:
            return known_by_key[close[0]], True
    return str(name).strip(), False


def _season_label(value) -> str:
    """soccerdata '2425' -> '2024/2025'; also accept full ranges."""
    if value is None:
        return ""
    text = str(value).strip()
    if re.fullmatch(r"\d{4}", text):
        start = 2000 + int(text[:2])
        end = 2000 + int(text[2:])
        if end <= start:
            end += 100
        return f"{start:04d}/{end:04d}"
    match = re.search(r"((?:19|20)\d{2})\D+((?:19|20)\d{2})", text)
    if match:
        return f"{int(match.group(1)):04d}/{int(match.group(2)):04d}"
    match = re.fullmatch(r"(\d{2})\D+(\d{2})", text)
    if match:
        start, end = 2000 + int(match.group(1)), 2000 + int(match.group(2))
        if end <= start:
            end += 100
        return f"{start:04d}/{end:04d}"
    return ""


def _frame(df: pd.DataFrame | None) -> pd.DataFrame:
    """Flatten soccerdata's MultiIndex DataFrames into ordinary columns."""
    if df is None or len(df) == 0:
        return pd.DataFrame()
    out = df.copy()
    if isinstance(out.index, pd.MultiIndex):
        for name in out.index.names:
            if name and name not in out.columns:
                out[name] = out.index.get_level_values(name)
        out = out.reset_index(drop=True)
    elif out.index.name and out.index.name not in out.columns:
        out = out.reset_index()
    return out


def _ensure_game_key(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    if "game" not in out.columns and {"date", "home_team", "away_team"} <= set(out.columns):
        out["game"] = (out["date"].astype(str) + "|" + out["home_team"].astype(str)
                       + "-" + out["away_team"].astype(str))
    return out


def _numeric(frame: pd.DataFrame, column: str) -> pd.Series:
    if column in frame.columns:
        return pd.to_numeric(frame[column], errors="coerce")
    return pd.Series(pd.NA, index=frame.index, dtype="Float64")


def _to_float(value) -> float | None:
    """Parse ESPN's display values such as '55.4', '1,204' or '55.4%'."""
    if value is None:
        return None
    text = str(value).strip().replace(",", "").replace("%", "")
    if not text or text in {"-", "—", "N/A"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _canonicalise_common(sched: pd.DataFrame, known_teams: dict[str, set[str]],
                         replacements: dict[str, str]) -> pd.DataFrame:
    """Add stable Div/Country/League, canonical teams, Date and Season."""
    out = sched.copy()
    out["Div"] = out["league"].map(CANONICAL_LEAGUES) if "league" in out.columns else None
    out = out[out.Div.notna()].copy()
    if out.empty:
        return out
    out["Div"] = out["Div"].astype(str)
    out["Country"] = out.Div.map({d: meta[0] for d, meta in LEAGUE_META.items()})
    out["League"] = out.Div.map({d: meta[1] for d, meta in LEAGUE_META.items()})

    home_names, away_names, home_mapped, away_mapped = [], [], [], []
    for home, away, div in zip(out.get("home_team", []), out.get("away_team", []), out.Div):
        h, hm = resolve_team(home, div, known_teams.get(div, set()), replacements)
        a, am = resolve_team(away, div, known_teams.get(div, set()), replacements)
        home_names.append(h)
        away_names.append(a)
        home_mapped.append(hm)
        away_mapped.append(am)
    out["HomeTeam"], out["AwayTeam"] = home_names, away_names
    out["HomeMapped"], out["AwayMapped"] = home_mapped, away_mapped
    out["Date"] = pd.to_datetime(out.get("date"), errors="coerce", utc=True).dt.strftime("%Y-%m-%d")
    out["Season"] = out.get("season", pd.Series("", index=out.index)).map(_season_label)
    return out


def _source_game_id(out: pd.DataFrame, source: str, column: str | None) -> pd.Series:
    if column and column in out.columns:
        values = out[column].astype("Int64").astype(str)
    elif "game" in out.columns:
        values = out["game"].astype(str)
    else:
        values = pd.Series("", index=out.index)
    return values.replace({"<NA>": "", "nan": ""})


def normalise_understat(
    schedule: pd.DataFrame | None,
    team_stats: pd.DataFrame | None = None,
    known_teams: dict[str, set[str]] | None = None,
    replacements: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Map Understat schedule/team stats into our stable match-level schema."""
    sched = _ensure_game_key(_frame(schedule))
    if sched.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    stats = _ensure_game_key(_frame(team_stats))
    available_stats = [c for c in STAT_FIELDS if c in stats.columns]
    if not stats.empty and available_stats:
        join_keys = [k for k in ["league", "season", "game"] if k in sched.columns and k in stats.columns]
        if not join_keys and "game" in sched.columns and "game" in stats.columns:
            join_keys = ["game"]
        if join_keys:
            kept = stats[join_keys + available_stats].drop_duplicates(join_keys)
            sched = sched.merge(kept, on=join_keys, how="left")

    out = _canonicalise_common(sched, known_teams or {}, replacements or load_team_replacements())
    if out.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    out["FTHG"] = _numeric(out, "home_goals")
    out["FTAG"] = _numeric(out, "away_goals")
    out["HomeXG"] = _numeric(out, "home_xg")
    out["AwayXG"] = _numeric(out, "away_xg")
    out["HomeNPxG"] = _numeric(out, "home_np_xg")
    out["AwayNPxG"] = _numeric(out, "away_np_xg")
    out["HomePPDA"] = _numeric(out, "home_ppda")
    out["AwayPPDA"] = _numeric(out, "away_ppda")
    out["HomeDeepCompletions"] = _numeric(out, "home_deep_completions")
    out["AwayDeepCompletions"] = _numeric(out, "away_deep_completions")
    out["HomeExpectedPoints"] = _numeric(out, "home_expected_points")
    out["AwayExpectedPoints"] = _numeric(out, "away_expected_points")
    for column in ESPN_COLUMNS:
        out[column] = pd.Series(pd.NA, index=out.index, dtype="Float64")

    if "has_data" in out.columns:
        out["HasData"] = out["has_data"].fillna(False).astype(bool)
    else:
        out["HasData"] = out[UNDERSTAT_COLUMNS].notna().any(axis=1)
    out["Source"] = "Understat"
    out["SourceGameId"] = _source_game_id(out, "Understat", "game_id")

    valid = (out.Date.notna() & out.HomeTeam.ne("") & out.AwayTeam.ne("")
             & out.FTHG.notna() & out.FTAG.notna())
    return deduplicate(out[valid].reindex(columns=OUTPUT_COLUMNS))


def parse_espn_summary(data: dict, game_id, schedule_row=None) -> dict | None:
    """Extract stable goals and team stats from ESPN's current summary JSON."""
    if not isinstance(data, dict):
        return None
    competition = (data.get("header", {}).get("competitions") or [{}])[0]
    status = competition.get("status", {}).get("type", {})
    if not status.get("completed", False):
        return None

    competitors = {c.get("homeAway"): c for c in competition.get("competitors", [])}
    home, away = competitors.get("home"), competitors.get("away")
    if not home or not away:
        return None
    home_goals, away_goals = _to_float(home.get("score")), _to_float(away.get("score"))
    if home_goals is None or away_goals is None:
        return None

    row: dict = {"game_id": game_id, "home_goals": home_goals, "away_goals": away_goals}
    team_stats = {}
    for team in (data.get("boxscore", {}).get("teams") or []):
        side = team.get("homeAway")
        if side in ("home", "away"):
            team_stats[side] = {
                stat.get("name"): stat.get("displayValue")
                for stat in (team.get("statistics") or [])
            }
    for side, prefix in (("home", "Home"), ("away", "Away")):
        stats = team_stats.get(side, {})
        for source, target in ESPN_STAT_MAP.items():
            row[f"{prefix}{target}"] = _to_float(stats.get(source))
    return row


def read_espn_summaries(reader, schedule: pd.DataFrame, cache_dir: Path,
                        no_store: bool = False) -> tuple[pd.DataFrame, int]:
    """Read and parse ESPN summaries through soccerdata's cached HTTP layer."""
    from soccerdata.espn import ESPN_API  # noqa: PLC0415 (lazy: optional dependency)

    rows, failed = [], 0
    for match in _frame(schedule).itertuples(index=False):
        game_id = getattr(match, "game_id", None)
        league_id = getattr(match, "league_id", None)
        if game_id is None or league_id is None:
            failed += 1
            continue
        url = f"{ESPN_API}/{league_id}/summary?event={game_id}"
        raw = reader.get(url, cache_dir / f"Summary_{game_id}.json")
        try:
            data = json.load(raw)
            row = parse_espn_summary(data, game_id, match)
            if row is not None:
                rows.append(row)
            else:
                failed += 1
        except (OSError, ValueError, TypeError):
            failed += 1
    columns = ["game_id", "home_goals", "away_goals", *ESPN_COLUMNS]
    return pd.DataFrame(rows, columns=columns), failed


def normalise_espn(
    schedule: pd.DataFrame | None,
    match_stats: pd.DataFrame | None = None,
    known_teams: dict[str, set[str]] | None = None,
    replacements: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Map ESPN schedule/summaries into our stable match-level schema."""
    sched = _ensure_game_key(_frame(schedule))
    if sched.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    stats = _frame(match_stats)
    if not stats.empty and "game_id" in stats.columns and "game_id" in sched.columns:
        kept = stats.drop_duplicates("game_id")
        sched = sched.merge(kept, on="game_id", how="left")
    else:
        for column in ["home_goals", "away_goals", *ESPN_COLUMNS]:
            if column not in sched.columns:
                sched[column] = pd.NA

    out = _canonicalise_common(sched, known_teams or {}, replacements or load_team_replacements())
    if out.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    out["FTHG"] = _numeric(out, "home_goals")
    out["FTAG"] = _numeric(out, "away_goals")
    for column in UNDERSTAT_COLUMNS:
        out[column] = pd.Series(pd.NA, index=out.index, dtype="Float64")
    for column in ESPN_COLUMNS:
        out[column] = _numeric(out, column)
    # ESPN sometimes returns a summary shell with every statistic set to zero.
    # That is missing data, not a real all-zero match; keep it out of validation.
    all_zero = out[ESPN_COLUMNS].fillna(0).eq(0).all(axis=1)
    out.loc[all_zero, ESPN_COLUMNS] = pd.NA
    out["HasData"] = out[ESPN_COLUMNS].notna().any(axis=1)
    out["Source"] = "ESPN"
    out["SourceGameId"] = _source_game_id(out, "ESPN", "game_id")

    valid = (out.Date.notna() & out.HomeTeam.ne("") & out.AwayTeam.ne("")
             & out.FTHG.notna() & out.FTAG.notna())
    return deduplicate(out[valid].reindex(columns=OUTPUT_COLUMNS))


def deduplicate(rows: pd.DataFrame) -> pd.DataFrame:
    """Deduplicate on match key, keeping the row with the richest feature profile."""
    if rows.empty:
        return rows.reindex(columns=OUTPUT_COLUMNS)
    work = rows.copy()
    work["_completeness"] = work[FEATURE_COLUMNS].notna().sum(axis=1)
    work["_has_data"] = work.HasData.fillna(False).astype(bool)
    work = work.sort_values(MATCH_KEY + ["_completeness", "_has_data"],
                            ascending=[True, True, True, True, False, False])
    work = work.drop_duplicates(MATCH_KEY, keep="first")
    work = work.drop(columns=["_completeness", "_has_data"])
    return work.sort_values(["Date", "Div"]).reset_index(drop=True).reindex(columns=OUTPUT_COLUMNS)


def parse_seasons(values) -> list[str]:
    """Convert CLI season inputs to soccerdata multi-year codes.

    '2024', '2024/2025' and '2425' all mean 2024/2025. 'all' expands every
    season from 2014/15 onward.
    """
    if values is None:
        values = ["all"]
    if isinstance(values, str):
        values = [values]
    out: list[str] = []
    current = datetime.now().year
    for raw in values:
        text = str(raw).strip().lower()
        if text in ("", "all", "*"):
            for end in range(2015, current + 2):
                out.append(f"{(end - 1) % 100:02d}{end % 100:02d}")
            continue
        if re.fullmatch(r"\d{2}", text):
            start = int(text)
            out.append(f"{start:02d}{(start + 1) % 100:02d}")
        elif re.fullmatch(r"\d{4}", text):
            number = int(text)
            if 1900 <= number <= current + 1:
                out.append(f"{number % 100:02d}{(number + 1) % 100:02d}")
            else:
                out.append(text)
        elif match := re.fullmatch(r"(20\d{2})[/-](20\d{2})", text):
            out.append(f"{int(match.group(1)) % 100:02d}{int(match.group(2)) % 100:02d}")
        elif match := re.fullmatch(r"(\d{2})[/-](\d{2})", text):
            out.append(f"{int(match.group(1)):02d}{int(match.group(2)):02d}")
        else:
            raise ValueError(f"Unrecognised season: {raw!r}")
    return sorted(set(out))


def write_output(rows: pd.DataFrame, path: Path) -> dict:
    """Write atomically and return a JSON-safe summary (never secrets)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = rows.reindex(columns=OUTPUT_COLUMNS)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent,
                                     prefix=f".{path.stem}-", suffix=".tmp", delete=False) as handle:
        temp_path = Path(handle.name)
        frame.to_csv(handle, index=False)
    temp_path.replace(path)
    home_unmapped = int((~frame.HomeMapped.fillna(False).astype(bool)).sum())
    away_unmapped = int((~frame.AwayMapped.fillna(False).astype(bool)).sum())
    return {
        "output": str(path),
        "rows": int(len(frame)),
        "leagues": sorted(frame.Div.unique().tolist()),
        "seasons": sorted(frame.Season.unique().tolist()),
        "unmapped_team_slots": home_unmapped + away_unmapped,
        "feature_columns": FEATURE_COLUMNS,
    }


def _prepare_reader(source: str, cache: Path, no_store: bool):
    """Set up soccerdata config and return its module after lazy import."""
    cache.mkdir(parents=True, exist_ok=True)
    prepare_soccerdata_config(cache)
    # soccerdata reads this at import time; keep its cache inside the project.
    os.environ["SOCCERDATA_DIR"] = str(cache)
    import soccerdata as sd  # noqa: PLC0415 (lazy: optional dependency)
    return sd


def scrape_espn(
    leagues=None,
    seasons=None,
    output: Path | None = None,
    cache_dir: Path | None = None,
    baseline_dir: Path | None = None,
    force_cache: bool = False,
    no_store: bool = False,
) -> dict:
    """Scrape ESPN match sheets via soccerdata and write the enrichment CSV."""
    cache = Path(cache_dir or DEFAULT_CACHE)
    sd = _prepare_reader("espn", cache, no_store)
    reader = sd.ESPN(
        leagues=list(leagues or DEFAULT_LEAGUES),
        seasons=parse_seasons(seasons),
        data_dir=cache / "data" / "ESPN",
        no_store=no_store,
    )
    schedule = reader.read_schedule(force_cache=force_cache)
    stats, failed = read_espn_summaries(reader, schedule, cache / "data" / "ESPN", no_store)
    known = load_known_teams(baseline_dir or DEFAULT_BASELINE)
    rows = normalise_espn(schedule, stats, known, load_team_replacements())
    summary = write_output(rows, Path(output or DEFAULT_OUTPUT))
    summary["source"] = "ESPN"
    summary["failed_summaries"] = failed
    return summary


def scrape_understat(
    leagues=None,
    seasons=None,
    output: Path | None = None,
    cache_dir: Path | None = None,
    baseline_dir: Path | None = None,
    force_cache: bool = False,
    no_store: bool = False,
) -> dict:
    """Scrape Understat via soccerdata and write the normalised enrichment CSV."""
    cache = Path(cache_dir or DEFAULT_CACHE)
    sd = _prepare_reader("understat", cache, no_store)
    from soccerdata.understat import UNDERSTAT_HEADERS  # noqa: PLC0415

    def is_json(payload: bytes) -> bool:
        try:
            json.loads(payload.decode("utf-8"))
            return True
        except (UnicodeDecodeError, ValueError):
            return False

    class ValidatedUnderstat(sd.Understat):
        """Reject maintenance/error pages before they poison the local cache."""

        def _request_api(self, url, filepath=None, no_cache=False):
            if filepath and filepath.exists() and not no_cache and not self.no_cache:
                payload = filepath.read_bytes()
                if is_json(payload):
                    return io.BytesIO(payload)
                filepath.unlink(missing_ok=True)
            response = self._session.get(url, headers=UNDERSTAT_HEADERS)
            response.raise_for_status()
            payload = response.content
            if not is_json(payload):
                raise ScraperSourceError(
                    "Understat returned a non-JSON page (maintenance or access block); "
                    "nothing was cached. Retry later or use --source espn."
                )
            if not self.no_store and filepath:
                filepath.parent.mkdir(parents=True, exist_ok=True)
                filepath.write_bytes(payload)
            return io.BytesIO(payload)

    # soccerdata derives league keys from cls.__name__, so keep the base name.
    ValidatedUnderstat.__name__ = "Understat"
    reader = ValidatedUnderstat(
        leagues=list(leagues or DEFAULT_LEAGUES),
        seasons=parse_seasons(seasons),
        data_dir=cache / "data" / "Understat",
        no_store=no_store,
    )
    schedule = reader.read_schedule(force_cache=force_cache)
    stats = reader.read_team_match_stats(force_cache=force_cache)
    known = load_known_teams(baseline_dir or DEFAULT_BASELINE)
    rows = normalise_understat(schedule, stats, known, load_team_replacements())
    summary = write_output(rows, Path(output or DEFAULT_OUTPUT))
    summary["source"] = "Understat"
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", choices=["espn", "understat"], default="espn",
                        help="upstream source (default: espn; understat adds xG when live)")
    parser.add_argument("--leagues", nargs="+", default=DEFAULT_LEAGUES,
                        help="soccerdata canonical league keys (default: big five)")
    parser.add_argument("--seasons", nargs="+", default=["all"],
                        help="e.g. 2024 2024/2025 2425 or all (default: all)")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--baseline-dir", type=Path, default=DEFAULT_BASELINE,
                        help="existing CSV/ZIP history used to canonicalise team names")
    parser.add_argument("--force-cache", action="store_true",
                        help="use cached data even for the current season")
    parser.add_argument("--no-store", action="store_true",
                        help="do not persist soccerdata's raw downloads")
    args = parser.parse_args(argv)
    scrape = scrape_espn if args.source == "espn" else scrape_understat
    try:
        summary = scrape(
            leagues=args.leagues,
            seasons=args.seasons,
            output=args.output,
            cache_dir=args.cache_dir,
            baseline_dir=args.baseline_dir,
            force_cache=args.force_cache,
            no_store=args.no_store,
        )
    except ScraperSourceError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
