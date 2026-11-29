"""Unit tests for safe API-fixture -> CSV-model mapping.
Run inside the image: python -m unittest tests/test_providers.py
"""
import json
import tempfile
import unittest
from pathlib import Path

from app.providers import (ApiFootball, LEAGUE_ALIASES, ProviderError,
                           TEAM_ALIASES, _match_team, resolve_fixture)


CATALOG = {
    "AUT:Bundesliga": {"name": "Austria - Bundesliga", "teams": ["Tirol", "Sturm Graz"]},
    "SWE:Allsvenskan": {"name": "Sweden - Allsvenskan", "teams": ["AIK", "Kalmar"]},
    "ROU:Superliga": {"name": "Romania - Superliga", "teams": ["FC Rapid Bucuresti", "Botosani"]},
    "ARG:Liga Profesional": {"name": "Argentina - Liga Profesional", "teams": ["River Plate", "Boca Juniors"]},
    "USA:MLS": {"name": "USA - MLS", "teams": ["Inter Miami", "Columbus Crew"]},
    "E0": {"name": "England Premier League", "teams": ["Man City", "Aston Villa"]},
    "E1": {"name": "England Championship", "teams": ["Hull", "Coventry"]},
    "SP1": {"name": "Spain La Liga", "teams": ["Barcelona", "Girona"]},
    "SC0": {"name": "Scotland Premiership", "teams": ["Celtic", "Rangers"]},
    "SC1": {"name": "Scotland Championship", "teams": ["Hearts", "Hibernian"]},
}


def fx(country, league, home, away):
    return {"country": country, "league": league, "home": home, "away": away}


class FixtureMappingTests(unittest.TestCase):
    def test_exact_league_name_maps(self):
        m = resolve_fixture(CATALOG, fx("Austria", "Bundesliga", "Sturm Graz", "Tirol"))
        self.assertEqual(m["div"], "AUT:Bundesliga")
        self.assertEqual((m["home"], m["away"]), ("Sturm Graz", "Tirol"))

    def test_known_league_aliases_map(self):
        for country, league, div, home, away, expected in [
            ("Romania", "Liga I", "ROU:Superliga", "Rapid", "Botosani", "FC Rapid Bucuresti"),
            ("Argentina", "Liga Profesional Argentina", "ARG:Liga Profesional",
             "River Plate", "Boca Juniors", "River Plate"),
            ("USA", "Major League Soccer", "USA:MLS", "Inter Miami", "Columbus Crew", "Inter Miami"),
        ]:
            with self.subTest(league=league):
                m = resolve_fixture(CATALOG, fx(country, league, home, away))
                self.assertIsNotNone(m)
                self.assertEqual(m["div"], div)
                self.assertEqual(m["home"], expected)

    def test_alias_tables_are_scoped_to_csv_keys(self):
        self.assertEqual(_match_team("WSG Wattens", ["Tirol"])[0], None)
        self.assertEqual(_match_team("WSG Wattens", ["Tirol"], "AUT")[0], "Tirol")
        self.assertIn("wsgwattens", TEAM_ALIASES["AUT"])
        self.assertIn("ligai", LEAGUE_ALIASES["ROU"])

    def test_team_alias_recovers_real_top_flight_club(self):
        # "AIK Stockholm" is the API name for the CSV club "AIK".
        self.assertEqual(
            _match_team("AIK Stockholm", ["AIK", "Kalmar"], "SWE"),
            ("AIK", 1.0),
        )
        m = resolve_fixture(CATALOG, fx("Sweden", "Allsvenskan", "AIK Stockholm", "Kalmar"))
        self.assertEqual(m["div"], "SWE:Allsvenskan")
        self.assertEqual(m["home"], "AIK")

    def test_youth_and_lower_divisions_are_rejected(self):
        for league in ["Liga MX U21", "Central Youth League", "Youth Championship",
                       "III Liga - Group 1", "Primera Nacional", "Copa Argentina",
                       "J2 League", "Serie B"]:
            with self.subTest(league=league):
                self.assertIsNone(resolve_fixture(
                    CATALOG, fx("Argentina", league, "River Plate", "Boca Juniors")))

    def test_main_league_keys_without_colon_map_by_api_name(self):
        m = resolve_fixture(CATALOG, fx("England", "Premier League", "Aston Villa", "Man City"))
        self.assertEqual(m["div"], "E0")
        m = resolve_fixture(CATALOG, fx("Spain", "La Liga", "Girona", "Barcelona"))
        self.assertEqual(m["div"], "SP1")
        self.assertIsNone(resolve_fixture(
            CATALOG, fx("England", "Premier League 2 Division One", "Aston Villa", "Man City")))

    def test_same_league_name_is_scoped_by_country(self):
        self.assertEqual(resolve_fixture(
            CATALOG, fx("England", "Championship", "Hull", "Coventry"))["div"], "E1")
        self.assertEqual(resolve_fixture(
            CATALOG, fx("Scotland", "Championship", "Hearts", "Hibernian"))["div"], "SC1")

    def test_unknown_country_and_ambiguous_teams_are_rejected(self):
        self.assertIsNone(resolve_fixture(
            CATALOG, fx("Elsewhere", "Bundesliga", "Tirol", "Sturm Graz")))
        self.assertIsNone(resolve_fixture(
            CATALOG, fx("Austria", "Bundesliga", "Tirol", "Tirol")))


class ProviderLimitTests(unittest.TestCase):
    def test_limit_marker_serves_stale_cache_for_normal_reads(self):
        with tempfile.TemporaryDirectory() as d:
            api = ApiFootball(cache_dir=d)
            payload = {"response": [{"fixture": {"id": 7}}]}
            (Path(d) / "fixtures_test.json").write_text(json.dumps(payload), encoding="utf-8")
            api._mark_limit()
            self.assertTrue(api._limit_active())
            self.assertEqual(api._get("/fixtures", {}, "fixtures_test", 900), payload)
            # A forced near-close pull must never reuse a stale quote.
            with self.assertRaises(ProviderError):
                api._get("/odds", {}, "fixtures_test", 900, force=True)

    def test_limit_marker_without_cache_raises(self):
        with tempfile.TemporaryDirectory() as d:
            api = ApiFootball(cache_dir=d)
            api._mark_limit()
            with self.assertRaisesRegex(ProviderError, "daily limit"):
                api._get("/odds", {}, "missing", 900)


if __name__ == "__main__":
    unittest.main()
