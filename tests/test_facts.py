"""Focused orchestration checks for month-only Task 8 reference-price context."""
from copy import deepcopy
import pandas as pd
import pytest

import facts


@pytest.fixture
def reference_context(monkeypatch):
    rows = [dict(hotel_key="a", hotel="Fixture A", lat=0, lon=0, neighbourhood="A",
                 cheapest_nightly=80, cheapest_site="Fixture site", total_stay=160,
                 check_in="2027-03-12", check_out="2027-03-14", guests=2,
                 currency="USD", retrieved_at="2026-12-02T10:00:00+00:00",
                 from_cache=True, stale=False, prices_by_site=[], price_status="available"),
            dict(hotel_key="b", hotel="Fixture B", lat=0, lon=0.001, neighbourhood="B",
                 cheapest_nightly=180, cheapest_site="Fixture site", total_stay=360,
                 check_in="2027-03-12", check_out="2027-03-14", guests=2,
                 currency="USD", retrieved_at="2026-12-02T10:00:00+00:00",
                 from_cache=True, stale=False, prices_by_site=[], price_status="available")]
    context = {"hotels": rows, "query": {"month": 3, "check_in": "2027-03-12",
               "check_out": "2027-03-14", "guests": 2, "nights": 2, "rooms": 1,
               "max_price_per_night": 350, "currency": "USD"},
               "sources": [], "warnings": [], "cheapest": rows[0], "cheapest_outside_top5": None}
    monthly = pd.DataFrame([{"neighbourhood": name, "month_avg": count, "persons_avg": 2,
        "property_avg": 5, "overall_avg": count, "share_pct": 50, "seasonal_ratio": 1}
        for name, count in [("A", 10), ("B", 20)]])
    monkeypatch.setattr(facts, "outlook", lambda month: monthly)
    monkeypatch.setattr(facts, "load_saved_hotels", lambda month: deepcopy(context) if month == 3 else None)
    class Places:
        warnings = []
        def __init__(self, **kwargs):
            pass
        def attractions(self):
            return [{"osm_id": "node/1", "attraction": "Fixture museum", "category": "museum",
                     "lat": 0, "lon": 0, "neighbourhood": "A", "has_wikipedia_or_wikidata": False,
                     "retrieved_at": "2026-12-02T09:00:00+00:00"}]
    monkeypatch.setattr(facts, "PlacesService", Places)
    return context


def fields(**changes):
    result = {"city": "Chicago", "month": 3, "max_price_per_night": 100,
              "check_in": None, "nights": None, "guests": None, "preferences": ["museums"]}
    result.update(changes)
    return result


def test_neighbourhood_reference_quotes_keep_exact_dates_and_reapply_budget(monkeypatch, reference_context):
    monkeypatch.setattr(facts, "HotelService", lambda **kwargs: pytest.fail("Reference request fetched new rates"))
    result = facts.run_tasks("neighbourhoods", fields(), offline=True)
    assert result["facts"]["reference_quote_context"] is True
    assert result["facts"]["hotel_query"]["check_in"] == "2027-03-12"
    assert result["facts"]["hotel_query"]["max_price_per_night"] == 100
    assert result["facts"]["top_neighbourhoods"][0]["median_nightly"] == 80
    assert any("only to those dates" in note for note in result["facts"]["limitations"])
    assert reference_context["query"]["max_price_per_night"] == 350


def test_no_matching_month_reference_requests_exact_stay(monkeypatch, reference_context):
    monkeypatch.setattr(facts, "HotelService", lambda **kwargs: pytest.fail("No specified stay fetched rates"))
    with pytest.raises(ValueError, match="exact future check-in"):
        facts.run_tasks("neighbourhoods", fields(month=7), offline=True)


def test_specific_neighbourhood_stay_uses_matching_search(monkeypatch, reference_context):
    captured = []
    class Hotels:
        def __init__(self, **kwargs):
            captured.append(kwargs)
        def search(self, *args, **kwargs):
            captured.append((args, kwargs))
            return deepcopy(reference_context)
    monkeypatch.setattr(facts, "HotelService", Hotels)
    result = facts.run_tasks("neighbourhoods", fields(check_in="2027-03-12", nights=2, guests=2), offline=True)
    assert captured[0]["offline"] is True
    assert captured[1][0] == ("2027-03-12", 2, 2, 100)
    assert "reference_quote_context" not in result["facts"]


def test_refresh_saved_prices_preserves_failed_refresh_staleness(reference_context):
    reference_context["hotels"][0]["stale"] = True
    result = facts.refresh_saved_prices(reference_context)
    assert result["hotels"][0]["stale"] is True and result["hotels"][0]["from_cache"] is True
