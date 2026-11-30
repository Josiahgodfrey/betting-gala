"""MarketData facade: Kambi prices, fixture mapping, pre-switch cache fallback.

Needs the app's dependencies (providers imports pandas), so run it in the image like
tests/test_providers.py.
"""
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.kambi import Kambi, KambiError
from app.odds import MarketData
from app.providers import ProviderError
try:
    from test_kambi import EVENT          # unittest discover -s tests
except ImportError:  # pragma: no cover
    from tests.test_kambi import EVENT    # python -m unittest tests/test_odds.py

FX = {"id": 555, "date": "2026-12-01T20:00:00+00:00", "home": "Coventry",
      "away": "Ipswich", "league": "Premier League", "country": "England"}
MAP = {"div": "E0", "home": "Coventry", "away": "Ipswich"}
LIST = {"events": [{"event": {"id": 7, "homeName": "Coventry City", "awayName": "Ipswich Town",
                              "start": "2026-12-01T20:00:00Z", "state": "NOT_STARTED"}}]}


class FakeApi:
    """Only what MarketData uses; any network call would be a test failure."""

    def __init__(self, cache):
        self.cache = Path(cache)

    def cached_quotes(self, fixture_id):
        f = self.cache / f"legacy_{fixture_id}.json"
        return json.loads(f.read_text()) if f.exists() else []

    def cache_age(self, key):
        return 5000.0

    remaining = 90


class MarketDataTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.calls = []
        self.payloads = {"listView": LIST, "betoffer": EVENT}

        def fetch(url):
            self.calls.append(url)
            for k, v in self.payloads.items():
                if k in url:
                    return v
            return None

        self.api = FakeApi(self.dir.name)
        self.md = MarketData(self.api, Kambi(self.dir.name, fetch=fetch, min_interval=0))

    def tearDown(self):
        self.dir.cleanup()

    def test_mapping_is_remembered(self):
        self.md.price(FX, MAP)
        self.assertEqual(self.md.event_for(FX), 7)  # no league lookup needed again

    def test_prices_come_from_kambi(self):
        priced = self.md.price(FX, MAP)
        self.assertEqual(priced["source"], "kambi")
        self.assertLess(priced["age"], 60)
        self.assertEqual(self.md.odds(FX, MAP)["O2.5"], 1.68)

    def test_pre_switch_cache_is_used_only_when_kambi_has_nothing(self):
        self.payloads = {}  # Kambi lists nothing (e.g. a past day)
        (Path(self.dir.name) / "legacy_555.json").write_text(
            json.dumps([{"book": "Bet365", "key": "1", "price": 2.0}]))
        priced = self.md.price(FX, MAP)
        self.assertEqual(priced["source"], "cache")
        self.assertEqual(priced["age"], 5000.0)   # old quotes stay stale for the gate

    def test_no_price_at_all(self):
        self.payloads = {}
        priced = self.md.price(FX, MAP)
        self.assertEqual((priced["quotes"], priced["source"]), ([], None))

    def test_kambi_outage_falls_back_to_disk_cache(self):
        # An unreachable Kambi must degrade to cached quotes, never call the API for odds.
        (Path(self.dir.name) / "kambi_fxmap_555.json").write_text(json.dumps({"event_id": 7}))
        (Path(self.dir.name) / "legacy_555.json").write_text(
            json.dumps([{"book": "Bet365", "key": "1", "price": 2.0}]))

        def broken(url):
            raise KambiError("offline")

        self.md.kambi._fetch = broken
        priced = self.md.price(FX, MAP)
        self.assertEqual(priced["source"], "cache")
        self.assertEqual(priced["age"], 5000.0)  # stale for the BET gate
        self.assertEqual(priced["quotes"][0]["price"], 2.0)

    def test_kambi_outage_without_cache_still_raises(self):
        (Path(self.dir.name) / "kambi_fxmap_555.json").write_text(json.dumps({"event_id": 7}))

        def broken(url):
            raise KambiError("offline")

        self.md.kambi._fetch = broken
        with self.assertRaises(ProviderError):
            self.md.price(FX, MAP)

    def test_started_event_is_not_used_as_a_prematch_price(self):
        started = copy.deepcopy(EVENT)
        started["events"][0]["state"] = "STARTED"
        self.payloads = {"listView": LIST, "betoffer": started}
        (Path(self.dir.name) / "legacy_555.json").write_text(
            json.dumps([{"book": "Bet365", "key": "1", "price": 2.0}]))
        priced = self.md.price(FX, MAP)
        self.assertEqual(priced["source"], "cache")
        self.assertEqual(priced["quotes"][0]["price"], 2.0)

    def test_explicit_kambi_cache_dir_is_honoured(self):
        with tempfile.TemporaryDirectory() as other, \
                patch.dict(os.environ, {"KAMBI_CACHE_DIR": other}):
            md = MarketData(self.api)  # no kambi argument -> default client
            self.assertEqual(md.kambi.cache, Path(other))


if __name__ == "__main__":
    unittest.main()
