"""Behaviour tests use synthetic fixtures, never submitted as live hotel outputs."""

import csv
import json
import math
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import config
from hotels import HotelService, nearby_hotels, validate_stay, write_hotel_outputs


BOUNDARIES = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "properties": {"community": "ALPHA", "area_num_1": "1"},
     "geometry": {"type": "Polygon", "coordinates": [[[-88, 41], [-87.6, 41], [-87.6, 42], [-88, 42], [-88, 41]]]}},
    {"type": "Feature", "properties": {"community": "BETA", "area_num_1": "2"},
     "geometry": {"type": "Polygon", "coordinates": [[[-87.6, 41], [-87, 41], [-87, 42], [-87.6, 42], [-87.6, 41]]]}}
]}


def future():
    return (datetime.now(ZoneInfo(config.APP_TIMEZONE)).date() + timedelta(days=30)).isoformat()


def envelope(data, **kwargs):
    return dict(data=data, retrieved_at="2026-12-01T12:00:00+00:00", from_cache=False,
                stale=False, age_seconds=1, source="xotelo", warning=None, **kwargs)


def inventory(key, lon=-87.61):
    return {"key": key, "name": "Test " + key, "geo": {"latitude": 41.8, "longitude": lon}}


class HotelTests(unittest.TestCase):
    def test_stay_validation_rejects_missing_and_invalid_fields(self):
        valid = (future(), 2, 2, 200)
        for index, bad in ((0, "not a date"), (0, "2001-01-01"), (1, True), (1, 0),
                           (2, 33), (2, 2.5), (3, float("nan")), (3, float("inf")), (3, 0)):
            args = list(valid)
            args[index] = bad
            with self.subTest(index=index, bad=bad), self.assertRaises(ValueError):
                validate_stay(*args)
        arrival, departure = validate_stay(*valid)
        self.assertEqual((departure - arrival).days, 2)

    def test_real_contract_cheapest_exclusion_null_tax_and_missing_quotes(self):
        calls = []
        def requester(service, url, **kwargs):
            params = kwargs["params"]
            calls.append((url, params))
            if url == config.XOTELO_LIST_URL:
                payload = {"error": None, "result": {"total_count": 3, "list": [inventory("a"), inventory("b", -87.59), inventory("c")]}}
            else:
                prices = {"a": [{"name": "Booking.com", "rate": 100, "tax": None}, {"name": "Agoda", "rate": 90, "tax": None}],
                          "b": [{"name": "Booking.com", "rate": 120, "tax": None}], "c": []}
                payload = {"error": None, "result": {"chk_in": params["chk_in"], "chk_out": params["chk_out"],
                                                     "currency": "USD", "rates": prices[params["hotel_key"]]}}
            kwargs["validate"](payload)
            return envelope(payload)
        result = HotelService(boundaries=BOUNDARIES, requester=requester).search(future(), 2, 3, 130, top5_ids=["ALPHA"], limit=3)
        self.assertEqual(result["cheapest"]["hotel_key"], "a")
        self.assertEqual(result["cheapest_outside_top5"]["hotel_key"], "b")
        self.assertEqual(result["cheapest"]["Agoda"], 90)
        self.assertEqual(result["cheapest"]["total_stay"], 180)
        self.assertIsNone(result["cheapest"]["prices_by_site"][0]["tax"])
        self.assertIsNone(result["hotels"][-1]["cheapest_nightly"])
        self.assertEqual(result["hotels"][-1]["price_status"], "no_rates")
        self.assertTrue(all(params["adults"] == 3 for url, params in calls if url == config.XOTELO_RATES_URL))

    def test_catalogue_rejects_outside_city_invalid_coordinates_and_duplicates(self):
        bad = inventory("bad")
        bad["geo"]["latitude"] = float("nan")
        def requester(*args, **kwargs):
            return envelope({"error": None, "result": {"total_count": 5,
                            "list": [inventory("a"), inventory("a"), inventory("out", -80), bad, inventory("b")]}})
        result = HotelService(boundaries=BOUNDARIES, requester=requester).catalogue(5)
        self.assertEqual([row["hotel_key"] for row in result["hotels"]], ["a", "b"])
        self.assertTrue(result["warnings"])

    def test_failure_circuit_uses_exact_cache_and_preserves_age(self):
        network_requests = []
        def requester(service, url, **kwargs):
            if url == config.XOTELO_LIST_URL:
                return envelope({"error": None, "result": {"total_count": 5, "list": [inventory(str(i)) for i in range(5)]}})
            if not kwargs["offline"]:
                network_requests.append(kwargs["params"])
                raise RuntimeError("service failed")
            result = envelope({"error": None, "result": {"rates": [{"name": "Cached site", "rate": 125}],
                                       "chk_in": kwargs["params"]["chk_in"], "chk_out": kwargs["params"]["chk_out"]}})
            result.update(from_cache=True, stale=True, age_seconds=7200)
            return result
        result = HotelService(boundaries=BOUNDARIES, requester=requester).search(future(), 2, 2, 200, limit=5, top5_ids=["BETA"])
        self.assertEqual(len(network_requests), config.HOTEL_MAX_CONSECUTIVE_ERRORS)
        self.assertEqual(len(result["hotels"]), 5)
        self.assertEqual(sum(row["price_status"] == "available" for row in result["hotels"]), 2)
        self.assertEqual(result["cheapest"]["age_seconds"], 7200)
        self.assertTrue(result["cheapest"]["from_cache"])

    def test_nearby_includes_unpriced_last_and_exports_two_anchors(self):
        hotels = [{"hotel_key": "a", "hotel": "A", "lat": 41.8, "lon": -87.61, "neighbourhood": "ALPHA", "cheapest_nightly": 100},
                  {"hotel_key": "b", "hotel": "B", "lat": 41.8001, "lon": -87.6101, "neighbourhood": "ALPHA", "cheapest_nightly": 80},
                  {"hotel_key": "c", "hotel": "C", "lat": 41.8002, "lon": -87.6102, "neighbourhood": "ALPHA", "cheapest_nightly": None},
                  {"hotel_key": "far", "hotel": "Far", "lat": 41.9, "lon": -87.7, "neighbourhood": "ALPHA", "cheapest_nightly": 40}]
        result = nearby_hotels(hotels, "a")
        self.assertEqual([row["hotel_key"] for row in result], ["b", "c"])
        self.assertGreater(result[0]["distance_km"], 0)
        with tempfile.TemporaryDirectory() as directory:
            write_hotel_outputs({"hotels": hotels, "sources": [], "warnings": [], "query": {}}, directory, ["a", "b"])
            with open(Path(directory) / "t4_nearby.csv") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual({row["selected_hotel_key"] for row in rows}, {"a", "b"})
            self.assertTrue((Path(directory) / "t4_provenance.json").exists())


if __name__ == "__main__":
    unittest.main()
