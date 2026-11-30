"""Market data facade: Kambi fixtures/prices, optional API-Football fill-in.

Kambi (Unibet) supplies the fixture list and every live price the app shows and logs.
API-Football is optional and is only used for final-score enrichment and the two
quota-capped sharp checks that live elsewhere (/top's BET check and app/closer.py),
both measured against Pinnacle or a consensus. When its key is absent, cached payloads
are read from disk only and sharp checks fail closed; no key error reaches the UI.

Started/in-play Kambi events are treated as unavailable so logged prices stay pre-match.
"""
import json
import os
from datetime import datetime

from .kambi import BOOK, Kambi, KambiError, best_prices, event_state, parse_quotes, parse_time
from .providers import ProviderError


class MarketData:
    def __init__(self, api, kambi=None):
        self.api = api
        self.kambi = (kambi or getattr(api, "kambi", None)
                      or Kambi(os.environ.get("KAMBI_CACHE_DIR") or api.cache))

    # --- delegated to API-Football (fixtures, results, quota) -------------------
    def fixtures(self, day):
        return self.api.fixtures(day)

    def cache_age(self, key):
        return self.api.cache_age(key)

    @property
    def remaining(self):
        return self.api.remaining

    # --- fixture -> Kambi event mapping -----------------------------------------
    def _map_file(self, fixture_id):
        return self.kambi.cache / f"kambi_fxmap_{int(fixture_id)}.json"

    def _mapped_event(self, fixture_id):
        f = self._map_file(fixture_id)
        try:
            return json.loads(f.read_text(encoding="utf-8")).get("event_id")
        except (OSError, ValueError):
            return None

    def event_for(self, fx, mapping=None, force=False):
        """Kambi event id for a fixture, resolved once and remembered.

        Kambi-sourced fixtures already carry the event id, so no name/kickoff search
        (and no extra listView request) is needed for them.
        """
        if fx.get("source") == "kambi" and fx.get("id") is not None:
            return fx["id"]
        eid = self._mapped_event(fx["id"])
        if eid or not mapping:
            return eid
        ev = self.kambi.find_event(
            mapping["div"], [fx.get("home"), mapping.get("home")],
            [fx.get("away"), mapping.get("away")], parse_time(fx.get("date")), force)
        if ev:
            self._map_file(fx["id"]).write_text(json.dumps({
                "event_id": ev["id"], "kambi_home": ev["home"], "kambi_away": ev["away"],
                "mapped_at": datetime.now().isoformat(timespec="seconds")}), encoding="utf-8")
            return ev["id"]
        return None

    # --- prices -----------------------------------------------------------------
    def price(self, fx, mapping=None):
        """Quotes for one fixture: {'quotes', 'age', 'source', 'state'}.

        source is 'kambi', 'cache' (pre-switch API-Football odds on disk) or None when
        no price exists. A Kambi failure or a started event falls through to disk-only
        cached quotes; ProviderError is raised only when neither source has a price.
        """
        error = None
        try:
            eid = self.event_for(fx, mapping)
            payload = self.kambi.event(eid) if eid else None
            state = event_state(payload)
            if (state or "").upper() == "STARTED":
                quotes = []  # in-play prices are not pre-match execution prices
            else:
                quotes = parse_quotes(payload)
            if quotes:
                return {"quotes": quotes, "age": self.kambi.event_age(eid),
                        "source": "kambi", "state": state}
        except KambiError as e:
            error = e
        legacy = self.api.cached_quotes(fx["id"])
        if legacy:
            return {"quotes": legacy, "age": self.api.cache_age(f"odds_{fx['id']}"),
                    "source": "cache", "state": None}
        if error:
            raise ProviderError(str(error)) from error
        return {"quotes": [], "age": None, "source": None, "state": None}

    def odds(self, fx, mapping=None):
        """Best decimal price per market key: {key: odd}."""
        return best_prices(self.price(fx, mapping)["quotes"])


__all__ = ["MarketData", "BOOK"]
