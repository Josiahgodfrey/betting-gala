"""Load football-data.co.uk files from data/ into one clean DataFrame.

Sources:
  * ordinary CSVs for the smaller leagues (ARG.csv, BRA.csv, ...), one file per
    country/league, with their own 'League'/'Country' columns;
  * seasonal ZIPs for the main leagues (09-10.zip ... 26-27.zip), each holding
    the standard per-division CSVs (E0.csv, SP1.csv, ...).

Output columns: Div, Country, League, Season, Date, HomeTeam, AwayTeam, FTHG, FTAG,
oH/oD/oA (closing 1X2 odds), oO25/oU25 (closing over/under 2.5 odds), HC/AC (corners),
HK/AK (cards); NaN where unavailable. Div = '<file>:<league>' for country files, the
Div code (E0, SP1 ...) for main-league files. Season is derived from the ZIP name for
main-league files, so the same Div key spans seasons and ratings carry forward.
"""
import io
import re
import unicodedata
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

# 'other leagues' schema (ARG.csv, BRA.csv ...) -> internal; main-league schema also accepted
RENAME = {"Home": "HomeTeam", "Away": "AwayTeam", "HG": "FTHG", "AG": "FTAG"}
# closing-odds column triples in order of preference (first complete triple per row wins)
ODDS = [("AvgCH", "AvgCD", "AvgCA"), ("PSCH", "PSCD", "PSCA"), ("MaxCH", "MaxCD", "MaxCA"),
        ("B365CH", "B365CD", "B365CA"), ("AvgH", "AvgD", "AvgA"), ("PSH", "PSD", "PSA"),
        ("B365H", "B365D", "B365A")]
# competitions that share the same clubs -> one rating pool
MERGE = {("ARG", "Copa De La Liga Profesional"): "Liga Profesional"}
# non-trivial spelling variants (case/punctuation variants are handled automatically)
ALIASES = {("ROU", "Din. Bucuresti"): "Dinamo Bucuresti", ("SWE", "Oster"): "Osters"}
# over/under 2.5 closing-odds pairs (main-league files), first complete pair per row wins
OU_ODDS = [("AvgC>2.5", "AvgC<2.5"), ("PC>2.5", "PC<2.5"), ("MaxC>2.5", "MaxC<2.5"),
           ("B365C>2.5", "B365C<2.5"), ("Avg>2.5", "Avg<2.5"), ("P>2.5", "P<2.5"),
           ("B365>2.5", "B365<2.5"), ("BbAv>2.5", "BbAv<2.5")]
EXTRA = ["HC", "AC", "HY", "AY", "HR", "AR"]  # corners / cards (main-league files only)
LEAGUE_NAMES = {"E0": "England Premier League", "E1": "England Championship", "E2": "England League One",
                "E3": "England League Two", "EC": "England Conference", "SC0": "Scotland Premiership",
                "D1": "Germany Bundesliga", "D2": "Germany 2. Bundesliga", "I1": "Italy Serie A",
                "I2": "Italy Serie B", "SP1": "Spain La Liga", "SP2": "Spain La Liga 2",
                "F1": "France Ligue 1", "F2": "France Ligue 2", "N1": "Netherlands Eredivisie",
                "B1": "Belgium Pro League", "P1": "Portugal Primeira Liga", "T1": "Turkey Super Lig",
                "G1": "Greece Super League"}
SEASON_RE = re.compile(r"(\d{2,4})\s*[-_]\s*(\d{2,4})")
MIN_LEAGUE_MATCHES = 100
MAX_GOALS = 15
COLS = ["Div", "Country", "League", "Season", "Date", "HomeTeam", "AwayTeam",
        "FTHG", "FTAG", "oH", "oD", "oA", "oO25", "oU25", "HC", "AC", "HK", "AK"]


def _norm(s):
    if not s:
        return ""  # feeds sometimes send null names; never crash a page over one row
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def _season_from_zip(name):
    """'09-10.zip' -> '2009/2010'; unrecognised names get no season label."""
    m = SEASON_RE.search(Path(name).stem)
    if not m:
        return ""

    def year(text):
        n = int(text)
        return 2000 + n if n < 100 else n

    return f"{year(m.group(1)):04d}/{year(m.group(2)):04d}"


def _read_bytes(raw):
    """Read a football-data CSV from bytes, tolerating BOM and latin-1 files."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return pd.read_csv(io.StringIO(text))


def _read(path):
    return _read_bytes(Path(path).read_bytes())


def _pick(df, groups, names):
    """First complete odds group per row -> DataFrame[names] (NaN where none is usable)."""
    out = pd.DataFrame(np.nan, index=df.index, columns=names)
    for cols in groups:
        if not set(cols) <= set(df.columns):
            continue
        t = df[list(cols)].apply(pd.to_numeric, errors="coerce")
        ok = out[names[0]].isna() & t.notna().all(axis=1) & (t > 1.0).all(axis=1)
        out.loc[ok, names] = t[ok].to_numpy()
    return out


def _canonicalise(df):
    """Unify team-name variants per league: explicit aliases, then case/punctuation variants."""
    for dv, idx in df.groupby("Div").groups.items():
        pre = dv.split(":")[0]
        for c in ("HomeTeam", "AwayTeam"):
            df.loc[idx, c] = [ALIASES.get((pre, t), t) for t in df.loc[idx, c]]
        names = pd.concat([df.loc[idx, "HomeTeam"], df.loc[idx, "AwayTeam"]])
        canon = names.groupby(names.map(_norm)).agg(lambda x: x.value_counts().index[0])
        for c in ("HomeTeam", "AwayTeam"):
            df.loc[idx, c] = df.loc[idx, c].map(lambda t: canon[_norm(t)])
    return df


def _clean_df(df, stem, source_name, season=None):
    """Normalise one source table; source_name is for logs, stem sets the small-league key."""
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    df = df.rename(columns=RENAME)
    need = {"Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"}
    if not need <= set(df.columns):
        return None, {"file": source_name, "error": f"missing columns {sorted(need - set(df.columns))}"}
    rep = {"file": source_name, "rows": len(df)}
    main = "League" not in df.columns and "Div" in df.columns   # main-league schema: league key = Div
    if main:
        df["League"] = df["Div"].astype(str).str.strip().map(lambda d: LEAGUE_NAMES.get(d, d))
        df["Country"] = ""
    else:
        df["League"] = (df["League"] if "League" in df.columns else stem).astype(str).str.strip()
        df["Country"] = df["Country"].astype(str).str.strip() if "Country" in df.columns else stem
    if season:
        df["Season"] = season
    else:
        df["Season"] = df["Season"].astype(str).str.strip() if "Season" in df.columns else ""
    df["League"] = [MERGE.get((stem, l), l) for l in df.League]
    key = df["Div"].astype(str).str.strip() if main else stem + ":" + df.League
    odds = _pick(df, ODDS, ["oH", "oD", "oA"])
    ou = _pick(df, OU_ODDS, ["oO25", "oU25"])
    ex = pd.DataFrame({c: (pd.to_numeric(df[c], errors="coerce") if c in df.columns else np.nan)
                       for c in EXTRA}, index=df.index)
    df = pd.concat([df[["Country", "League", "Season", "Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"]],
                    odds, ou, ex], axis=1)
    df["Div"] = key

    df["Date"] = pd.to_datetime(df["Date"], dayfirst=True, format="mixed", errors="coerce")
    for c in ("FTHG", "FTAG"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    bad_date = df.Date.isna()
    no_score = df.FTHG.isna() | df.FTAG.isna()          # unplayed fixtures / missing scores
    weird = ((df.FTHG % 1 != 0) | (df.FTAG % 1 != 0) | (df.FTHG < 0) | (df.FTAG < 0)
             | (df.FTHG > MAX_GOALS) | (df.FTAG > MAX_GOALS))
    keep = ~(bad_date | no_score | weird.fillna(False))
    rep.update(bad_date=int(bad_date.sum()), unplayed=int((no_score & ~bad_date).sum()),
               weird_scores=int((weird & ~no_score).sum()))
    df = df[keep].copy()
    df["FTHG"], df["FTAG"] = df.FTHG.astype(int), df.FTAG.astype(int)
    for c in ("HomeTeam", "AwayTeam"):
        df[c] = df[c].astype(str).str.replace(r"\s+", " ", regex=True).str.strip()
    df["HK"] = df.HY + df.HR.fillna(0)   # cards = yellows + reds
    df["AK"] = df.AY + df.AR.fillna(0)
    df = df.drop(columns=["HY", "AY", "HR", "AR"])
    rep["kept"] = len(df)
    return df, rep


def _clean_file(path):
    return _clean_df(_read(path), path.stem.upper(), path.name)


def _clean_zip(path):
    """Read every season CSV in one archive, with a single aggregate load report."""
    season = _season_from_zip(path.name)
    frames, rows, kept, problems = [], 0, 0, []
    with zipfile.ZipFile(path) as z:
        members = [n for n in z.namelist() if n.lower().endswith(".csv")]
        for name in members:
            try:
                df, rep = _clean_df(_read_bytes(z.read(name)),
                                    Path(name).stem.upper(), f"{path.name}!{name}", season)
                rows += rep.get("rows", 0)
                if df is None:
                    problems.append(rep)
                else:
                    frames.append(df)
                    kept += rep["kept"]
            except Exception as e:
                problems.append({"file": f"{path.name}!{name}", "error": str(e)})
    report = {"file": path.name, "season": season, "files": len(members),
              "rows": rows, "kept": kept}
    if problems:
        report["errors"] = problems[:3]
    return frames, report


def finalise(frames):
    """Canonicalise, deduplicate and drop undersized leagues from combined frames."""
    if not frames:
        return pd.DataFrame(columns=COLS)
    out = _canonicalise(pd.concat(frames, ignore_index=True))
    out = out.drop_duplicates(["Div", "Date", "HomeTeam", "AwayTeam"])
    sizes = out.groupby("Div").size()
    out = out[out.Div.isin(sizes[sizes >= MIN_LEAGUE_MATCHES].index)]
    return out.sort_values("Date").reset_index(drop=True)


def load_matches(data_dir, verbose=True, include_zips=True):
    """Load all sources (or just plain CSVs when include_zips=False).

    Main-league archives are static history; a daily reload only needs to re-read
    the plain CSVs that the platform updates with played results.
    """
    frames, reports = [], []
    root = Path(data_dir)
    for f in sorted(root.glob("*.csv")):
        try:
            df, rep = _clean_file(f)
        except Exception as e:  # never let one bad file take the app down
            df, rep = None, {"file": f.name, "error": str(e)}
        reports.append(rep)
        if df is not None:
            frames.append(df)
    if include_zips:
        for z in sorted(root.glob("*.zip")):
            try:
                season_frames, rep = _clean_zip(z)
            except Exception as e:
                season_frames, rep = [], {"file": z.name, "error": str(e)}
            reports.append(rep)
            frames.extend(season_frames)
    out = finalise(frames)
    if verbose:
        for r in reports:
            print("[data]", r)
    out.attrs["reports"] = reports
    return out


def implied_probs(o):
    """Overround-free probabilities from decimal odds array (n,3)."""
    inv = 1.0 / np.asarray(o, float)
    return inv / inv.sum(axis=1, keepdims=True)
