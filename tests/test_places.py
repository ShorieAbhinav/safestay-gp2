"""Synthetic unit fixtures exercise joins and ranking, not submission results."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
from cache import CacheUnavailableError
from places import PlacesService, _category_preferences, overpass_query, rank_places, write_places_outputs
from test_hotels import BOUNDARIES, envelope


def attraction(identifier="node/1", name="Museum", area="ALPHA", lon=-87.61):
    return {"osm_id": identifier, "attraction": name, "category": "museum", "lat": 41.8, "lon": lon,
            "neighbourhood": area, "has_wikipedia_or_wikidata": True, "retrieved_at": "2026-12-01T12:00:00+00:00"}


def hotel(identifier, price, area="ALPHA", lon=-87.61):
    return {"hotel_key": identifier, "hotel": identifier, "lat": 41.8, "lon": lon, "neighbourhood": area,
            "cheapest_nightly": price, "check_in": "2027-03-12", "check_out": "2027-03-14", "guests": 2,
            "currency": "USD", "retrieved_at": "2026-12-01T12:00:00+00:00", "from_cache": True}


class PlaceTests(unittest.TestCase):
    def test_short_preference_phrases_and_theme_park_specificity(self):
        self.assertEqual(_category_preferences(["art museums", "I like galleries"]), ({"museum", "gallery"}, set()))
        self.assertEqual(_category_preferences(["theme parks"]), ({"theme_park"}, set()))
        self.assertEqual(_category_preferences(["parking nearby"]), (set(), set()))
        self.assertEqual(_category_preferences(["parks", "avoid museums"]), ({"park"}, {"museum"}))

    def test_cached_fallback_does_not_repeat_a_failed_primary_request(self):
        calls = []
        fallback = config.OVERPASS_FALLBACK_URLS[0]
        def requester(service, url, **kwargs):
            calls.append((url, kwargs.get("offline")))
            if url == config.OVERPASS_URL:
                raise CacheUnavailableError("No cached primary response")
            return envelope({"elements": [{"type": "node", "id": 1, "lat": 41.8, "lon": -87.61,
                                            "tags": {"name": "Museum", "tourism": "museum"}}]})
        service = PlacesService(boundaries=BOUNDARIES, requester=requester)
        self.assertEqual(service.attractions()[0]["osm_source"], fallback)
        self.assertEqual(calls, [(config.OVERPASS_URL, True), (fallback, True)])

    def test_query_includes_all_required_categories_named_parks_and_centre(self):
        query = overpass_query(BOUNDARIES)
        for kind in config.TOURISM_TYPES:
            self.assertIn(kind, query)
        self.assertIn('["leisure"="park"]["name"]', query)
        self.assertIn("out center", query)

    def test_retrieval_handles_way_centres_and_deduplicates_without_guessing(self):
        payload = {"elements": [
            {"type": "node", "id": 1, "lat": 41.8, "lon": -87.61, "tags": {"name": "Museum", "tourism": "museum", "wikidata": "Q1"}},
            {"type": "way", "id": 2, "center": {"lat": 41.80001, "lon": -87.61001}, "tags": {"name": "Museum", "tourism": "museum", "wikipedia": "en:Museum"}},
            {"type": "relation", "id": 3, "center": {"lat": 41.8, "lon": -87.59}, "tags": {"name": "Park", "leisure": "park"}},
            {"type": "node", "id": 4, "lat": 41.8, "lon": -80, "tags": {"name": "Outside", "tourism": "museum"}},
            {"type": "node", "id": 5, "lat": 41.8, "lon": -87.61, "tags": {"tourism": "museum"}},
        ]}
        def requester(*args, **kwargs):
            kwargs["validate"](payload)
            return envelope(payload)
        service = PlacesService(boundaries=BOUNDARIES, requester=requester)
        rows = service.attractions()
        self.assertEqual(len(rows), 2)
        museum = next(row for row in rows if row["attraction"] == "Museum")
        self.assertEqual(len(museum["osm_objects"]), 2)
        self.assertTrue(museum["has_wikipedia_or_wikidata"])
        self.assertEqual(next(row for row in rows if row["attraction"] == "Park")["coordinate_basis"], "OSM bounding-box centre")

    def test_price_context_affordability_median_and_incident_join(self):
        places = [attraction(), attraction("node/2", "Other", "BETA", -87.59)]
        hotels = [hotel("low", 80), hotel("medium", 120), hotel("high", 300), hotel("unavailable", None), hotel("other", 110, "BETA", -87.59)]
        result = rank_places(places, hotels, [{"neighbourhood": "ALPHA", "month_avg": 50}, {"neighbourhood": "BETA", "month_avg": 150}], 7, 150)
        alpha = next(row for row in result["neighbourhoods"] if row["neighbourhood"] == "ALPHA")
        self.assertEqual(alpha["hotels_within_budget"], 2)
        self.assertEqual(alpha["median_nightly"], 100)
        museum = next(row for row in result["attractions"] if row["neighbourhood"] == "ALPHA")
        self.assertEqual(museum["month_avg"], 50)
        self.assertEqual(museum["hotels_within_1km"], 4)
        self.assertEqual(museum["cheapest_nearby_nightly"], 80)
        self.assertEqual(museum["hotel_check_in"], "2027-03-12")
        self.assertTrue(any("dates differ" in warning for warning in result["warnings"]))

    def test_missing_data_is_not_zero_or_a_stay_recommendation(self):
        places = [attraction(), attraction("node/2", "Unknown", "MISSING", -87.59)]
        result = rank_places(places, [], [{"neighbourhood": "ALPHA", "month_avg": 50}], 3, None)
        self.assertEqual(len(result["top_attractions"]), 1)
        self.assertEqual(result["top_neighbourhoods"], [])
        unknown = next(row for row in result["attractions"] if row["neighbourhood"] == "MISSING")
        self.assertIsNone(unknown["score"])
        self.assertIsNone(unknown["hotels_within_1km"])
        self.assertIsNone(unknown["month_avg"])

    def test_incoherent_hotel_searches_cannot_be_compared(self):
        hotels = [hotel("a", 100), hotel("b", 120)]
        hotels[1]["guests"] = 4
        with self.assertRaises(ValueError):
            rank_places([attraction()], hotels, [{"neighbourhood": "ALPHA", "month_avg": 50}], 3, 200)

    def test_preference_and_unsupported_summary_number(self):
        museum = attraction()
        park = attraction("way/2", "Park")
        park["category"] = "park"
        result = rank_places([museum, park], [hotel("a", 100)], [{"neighbourhood": "ALPHA", "month_avg": 50}], 3, 200, ["parks"])
        self.assertEqual([row["attraction"] for row in result["top_attractions"]], ["Park"])
        with tempfile.TemporaryDirectory() as directory:
            paths = write_places_outputs(result, directory, summary_callback=lambda data: "It costs 999999 dollars.")
            text = paths[2].read_text()
            self.assertIn("withheld", text)
            self.assertNotIn("999999", text)


if __name__ == "__main__":
    unittest.main()
