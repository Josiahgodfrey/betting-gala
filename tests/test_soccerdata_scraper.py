"""Unit tests for the optional soccerdata scraper.

These tests deliberately do not import soccerdata: only the normalisation layer
is checked, so the web app's test suite stays independent of scraper extras.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from scraper.soccerdata_scraper import (
    CONFIG_FILE,
    ESPN_COLUMNS,
    OUTPUT_COLUMNS,
    load_team_replacements,
    normalise_espn,
    normalise_understat,
    parse_espn_summary,
    parse_seasons,
    prepare_soccerdata_config,
    write_output,
)


def _schedule(rows):
    return pd.DataFrame(rows, columns=[
        "league", "season", "game", "date", "home_team", "away_team",
        "home_goals", "away_goals", "home_xg", "away_xg", "has_data",
    ]).set_index(["league", "season", "game"])


def _stats(rows):
    return pd.DataFrame(rows, columns=[
        "league", "season", "game", "home_np_xg", "away_np_xg", "home_ppda",
        "away_ppda", "home_deep_completions", "away_deep_completions",
        "home_expected_points", "away_expected_points",
    ]).set_index(["league", "season", "game"])


def _espn_schedule(rows):
    return pd.DataFrame(rows, columns=[
        "league", "season", "game", "date", "home_team", "away_team",
        "game_id", "league_id",
    ]).set_index(["league", "season", "game"])


def _espn_stats(rows):
    return pd.DataFrame(rows, columns=["game_id", "home_goals", "away_goals", *ESPN_COLUMNS])


class SoccerdataScraperTests(unittest.TestCase):
    def setUp(self):
        self.replacements = load_team_replacements()
        self.known = {
            "E0": {"Man United", "Fulham", "Arsenal", "Man City", "Newcastle",
                   "Brighton", "Wolves", "Nott'm Forest"},
        }

    def test_normalises_league_season_teams_and_features(self):
        schedule = _schedule([
            ("ENG-Premier League", "2425", "g1", "2024-08-17 15:00:00",
             "Manchester United", "Fulham", 1, 0, 1.4, 0.7, True),
            ("ENG-Premier League", "2425", "g2", "2024-08-18 16:30:00",
             "Arsenal", "Man City", 2, 2, 2.1, 1.1, True),
        ])
        stats = _stats([
            ("ENG-Premier League", "2425", "g1", 1.2, 0.6, 8.1, 12.4, 11, 5, 1.8, 0.7),
            ("ENG-Premier League", "2425", "g2", 1.9, 1.0, 9.3, 10.2, 14, 9, 2.0, 1.4),
        ])
        out = normalise_understat(schedule, stats, self.known, self.replacements)

        self.assertEqual(list(out.columns), OUTPUT_COLUMNS)
        self.assertEqual(len(out), 2)
        first = out[out.HomeTeam == "Man United"].iloc[0]
        self.assertEqual(first.AwayTeam, "Fulham")
        self.assertEqual(first.Div, "E0")
        self.assertEqual(first.League, "Premier League")
        self.assertEqual(first.Season, "2024/2025")
        self.assertEqual(first.Date, "2024-08-17")
        self.assertEqual((first.FTHG, first.FTAG), (1, 0))
        self.assertAlmostEqual(first.HomeNPxG, 1.2)
        self.assertAlmostEqual(first.AwayPPDA, 12.4)
        self.assertTrue(first.HomeMapped)
        self.assertTrue(first.AwayMapped)

    def test_deduplicates_after_team_canonicalisation(self):
        schedule = _schedule([
            ("ENG-Premier League", "2425", "g1", "2024-08-17 15:00:00",
             "Man Utd", "Fulham", 1, 0, None, None, True),
            ("ENG-Premier League", "2425", "g1b", "2024-08-17 15:00:00",
             "Manchester United", "Fulham", 1, 0, 1.7, 0.5, True),
        ])
        stats = _stats([
            ("ENG-Premier League", "2425", "g1", None, None, None, None, None, None, None, None),
            ("ENG-Premier League", "2425", "g1b", 1.5, 0.4, 8.0, 13.0, 12, 4, 1.9, 0.6),
        ])
        out = normalise_understat(schedule, stats, self.known, self.replacements)
        self.assertEqual(len(out), 1)
        self.assertAlmostEqual(out.iloc[0].HomeXG, 1.7)
        self.assertEqual(out.iloc[0].HomeTeam, "Man United")

    def test_espn_summary_parser_is_side_order_independent(self):
        data = {
            "header": {"competitions": [{
                "status": {"type": {"completed": True}},
                "competitors": [
                    {"homeAway": "away", "score": "0"},
                    {"homeAway": "home", "score": "2"},
                ],
            }]},
            "boxscore": {"teams": [
                {"homeAway": "away", "statistics": [
                    {"name": "wonCorners", "displayValue": "4"},
                    {"name": "possessionPct", "displayValue": "44.6"},
                ]},
                {"homeAway": "home", "statistics": [
                    {"name": "wonCorners", "displayValue": "7"},
                    {"name": "possessionPct", "displayValue": "55.4%"},
                    {"name": "totalShots", "displayValue": "1,204"},
                ]},
            ]},
        }
        row = parse_espn_summary(data, 123)
        self.assertIsNotNone(row)
        self.assertEqual((row["home_goals"], row["away_goals"]), (2, 0))
        self.assertEqual(row["HomeCorners"], 7)
        self.assertEqual(row["AwayCorners"], 4)
        self.assertAlmostEqual(row["HomePossession"], 55.4)
        self.assertEqual(row["HomeShots"], 1204)
        self.assertIsNone(row["AwayShots"])

    def test_espn_summary_parser_skips_unfinished_matches(self):
        data = {"header": {"competitions": [{
            "status": {"type": {"completed": False}},
            "competitors": [{"homeAway": "home", "score": "0"},
                            {"homeAway": "away", "score": "0"}],
        }]}}
        self.assertIsNone(parse_espn_summary(data, 1))

    def test_normalises_espn_team_names_goals_and_match_stats(self):
        schedule = _espn_schedule([
            ("ENG-Premier League", "2425", "g1", "2024-08-17 15:00:00+00:00",
             "Manchester United", "Fulham", 704279, "eng.1"),
            ("ENG-Premier League", "2425", "g2", "2024-08-18 16:30:00+00:00",
             "Arsenal", "Wolverhampton Wanderers", 704281, "eng.1"),
        ])
        stats = _espn_stats([
            {"game_id": 704279, "home_goals": 1, "away_goals": 0,
             "HomePossession": 55.4, "AwayPossession": 44.6, "HomeShots": 14,
             "AwayShots": 10, "HomeCorners": 7, "AwayCorners": 8,
             "HomeYellowCards": 2, "AwayYellowCards": 3, "HomeFouls": 12,
             "AwayFouls": 10},
            {"game_id": 704281, "home_goals": 2, "away_goals": 2,
             "HomePossession": 60.0, "AwayPossession": 40.0, "HomeShots": 11,
             "AwayShots": 9, "HomeCorners": 5, "AwayCorners": 4},
        ])
        out = normalise_espn(schedule, stats, self.known, self.replacements)

        self.assertEqual(list(out.columns), OUTPUT_COLUMNS)
        self.assertEqual(len(out), 2)
        first = out[out.HomeTeam == "Man United"].iloc[0]
        self.assertEqual(first.AwayTeam, "Fulham")
        self.assertEqual(first.Source, "ESPN")
        self.assertEqual(first.SourceGameId, "704279")
        self.assertEqual(first.Season, "2024/2025")
        self.assertEqual((first.FTHG, first.FTAG), (1, 0))
        self.assertAlmostEqual(first.HomePossession, 55.4)
        self.assertEqual(first.HomeCorners, 7)
        self.assertTrue(first.HasData)
        second = out[out.HomeTeam == "Arsenal"].iloc[0]
        self.assertEqual(second.AwayTeam, "Wolves")
        self.assertTrue(second.AwayMapped)

    def test_espn_all_zero_stats_are_treated_as_missing(self):
        schedule = _espn_schedule([
            ("ENG-Premier League", "2425", "g1", "2024-08-17 15:00:00+00:00",
             "Everton", "Brighton & Hove Albion", 1, "eng.1"),
        ])
        zero_stats = {column: 0 for column in ESPN_COLUMNS}
        stats = _espn_stats([{"game_id": 1, "home_goals": 0, "away_goals": 3, **zero_stats}])
        out = normalise_espn(schedule, stats, self.known, self.replacements)
        self.assertEqual(len(out), 1)
        self.assertFalse(bool(out.iloc[0].HasData))
        self.assertTrue(pd.isna(out.iloc[0].HomePossession))
        self.assertEqual((out.iloc[0].FTHG, out.iloc[0].FTAG), (0, 3))

    def test_season_inputs(self):
        self.assertEqual(parse_seasons(["2024"]), ["2425"])
        self.assertEqual(parse_seasons(["2024/2025"]), ["2425"])
        self.assertEqual(parse_seasons(["2425"]), ["2425"])
        all_seasons = parse_seasons(["all"])
        self.assertIn("1415", all_seasons)
        self.assertIn("2526", all_seasons)
        self.assertEqual(all_seasons, sorted(set(all_seasons)))

    def test_config_merge_preserves_user_aliases(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d)
            config_dir = cache / "config"
            config_dir.mkdir()
            (config_dir / "teamname_replacements.json").write_text(
                json.dumps({"Custom FC": ["Home Custom"]}), encoding="utf-8")
            destination = prepare_soccerdata_config(cache)
            data = json.loads(destination.read_text(encoding="utf-8"))
        self.assertIn("Custom FC", data)
        self.assertIn("Manchester United", data["Man United"])
        self.assertIn("Nottingham Forest", data["Nott'm Forest"])
        self.assertTrue(CONFIG_FILE.exists())

    def test_output_never_contains_environment_secrets(self):
        secret = "API_FOOTBALL_KEY_SUPER_SECRET_VALUE_12345"
        os.environ["API_FOOTBALL_KEY"] = secret
        try:
            schedule = _schedule([
                ("ENG-Premier League", "2425", "g1", "2024-08-17 15:00:00",
                 "Manchester United", "Fulham", 1, 0, 1.4, 0.7, True),
            ])
            rows = normalise_understat(schedule, None, self.known, self.replacements)
            with tempfile.TemporaryDirectory() as d:
                path = Path(d) / "enriched_matches.csv"
                summary = write_output(rows, path)
                text = path.read_text(encoding="utf-8")
            self.assertNotIn(secret, text)
            self.assertEqual(summary["rows"], 1)
            self.assertEqual(summary["leagues"], ["E0"])
            self.assertFalse(any("KEY" in c.upper() for c in OUTPUT_COLUMNS))
        finally:
            os.environ.pop("API_FOOTBALL_KEY", None)


if __name__ == "__main__":
    unittest.main()
