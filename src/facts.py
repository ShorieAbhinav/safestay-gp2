"""Task orchestration. Calculations come from data, never from model memory."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

import config
from assistant import safe_json
from best_months import best_months
from hotels import HotelService, hotel_frame, nearby_hotels
from outlook import outlook, top_lists
from places import PlacesService, rank_places


def _records(frame):
    return safe_json(frame.to_dict("records"))


def refresh_saved_prices(result):
    """A displayed saved result is cached even if its original acquisition was live."""
    result = safe_json(result)
    for hotel in result.get("hotels", []):
        hotel["from_cache"] = True
        timestamp = hotel.get("retrieved_at")
        if timestamp:
            try:
                received = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                if received.tzinfo is not None:
                    age = max(0.0, (datetime.now(timezone.utc) - received).total_seconds())
                    hotel["age_seconds"] = round(age, 1)
                    hotel["stale"] = bool(hotel.get("stale")) or age > config.PRICE_CACHE_TTL_SECONDS
            except ValueError:
                hotel["age_seconds"] = None
    by_key = {hotel["hotel_key"]: hotel for hotel in result.get("hotels", [])}
    for field in ("cheapest", "cheapest_outside_top5"):
        row = result.get(field)
        if row:
            result[field] = by_key.get(row.get("hotel_key"), row)
    return result


def load_saved_hotels(month=None):
    paths = [config.T4_HOTELS_FILE, *sorted(config.SCENARIO_DIR.glob("*/t4_hotels.csv"))]
    for path in paths:
        if not path.exists():
            continue
        manifest_path = path.parent / config.T4_PROVENANCE_NAME
        if not manifest_path.exists():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        query = manifest.get("query", {})
        if month is not None and query.get("month") != month:
            continue
        rows = _records(pd.read_csv(path))
        for row in rows:
            if isinstance(row.get("prices_by_site"), str):
                row["prices_by_site"] = json.loads(row["prices_by_site"])
        rows.sort(key=lambda row: (row.get("cheapest_nightly") is None,
                                   row.get("cheapest_nightly") or float("inf"), row["hotel_key"]))
        budget = query.get("max_price_per_night")
        within = [row for row in rows if row.get("cheapest_nightly") is not None and budget is not None and row["cheapest_nightly"] <= budget]
        excluded = set(query.get("excluded_top5", []))
        outside = [row for row in within if row.get("neighbourhood") and row["neighbourhood"] not in excluded]
        result = {"hotels": rows, "query": query, "sources": manifest.get("sources", []),
                  "warnings": manifest.get("warnings", []),
                  "cheapest": within[0] if within else None,
                  "cheapest_outside_top5": outside[0] if outside and excluded else None}
        result["warnings"] = list(result["warnings"]) + [
            "These are saved reference quotes for the dates and adult occupancy shown, not prices for unspecified travel dates."
        ]
        return refresh_saved_prices(result)
    return None


def _hotel_facts(row):
    return {key: row.get(key) for key in config.HOTEL_FACT_COLUMNS} if row else None


def run_tasks(intent, details, *, previous_hotels=None, offline=False, hotel_limit=None):
    month = details.get("month")
    facts = {"city": config.CITY, "request": details,
             "sources": {"incidents": config.SOURCE_INCIDENTS,
                         "temperatures": config.SOURCE_TEMPERATURE},
             "limitations": ["Reported incident counts are not an estimate of a visitor's personal risk.",
                             "Hotel comparisons cover fetched inventory only; taxes and mandatory fees may not be included."]}
    tables, hotel_result = {}, None
    if intent == "best_months":
        months = best_months()
        tables["Best months"] = _records(months)
        facts["best_months"] = _records(months.head(3).round(3))
        facts["scoring"] = {"comfort_target_f": config.COMFORT_TEMP_F, "weights": config.BEST_MONTHS_WEIGHTS,
                            "rule": "Min-max penalty for temperature distance and incident averages; lower score ranks first."}
        return {"facts": facts, "tables": tables}

    monthly = outlook(month)
    selected = top_lists(monthly)
    tables["Monthly outlook"] = _records(selected)
    facts["monthly_outlook"] = _records(selected)
    facts["month"] = month

    if intent in ("hotels", "nearby", "combined", "neighbourhoods"):
        excluded = monthly.nlargest(config.TOP_NEIGHBOURHOODS, "month_avg")["neighbourhood"].tolist()
        reference_stay = intent == "neighbourhoods" and all(
            details.get(field) is None for field in ("check_in", "nights", "guests"))
        if reference_stay:
            if previous_hotels and previous_hotels.get("query", {}).get("month") == month:
                hotel_result = refresh_saved_prices(previous_hotels)
            else:
                hotel_result = load_saved_hotels(month)
            if hotel_result is None:
                raise ValueError("There is no dated hotel example for that month. Please provide an exact future check-in date including the year, the number of nights, and the number of adult guests so I can compare neighbourhoods against real hotel quotes.")
            # Budget is an eligibility filter, not an API price parameter. Keep
            # exact stay/occupancy/receipt fields and recompute this user's filter.
            hotel_result = safe_json(hotel_result)
            hotel_result["query"]["max_price_per_night"] = details["max_price_per_night"]
            hotel_result["query"]["excluded_top5"] = excluded
            eligible = sorted((row for row in hotel_result["hotels"]
                if row.get("cheapest_nightly") is not None
                and row["cheapest_nightly"] <= details["max_price_per_night"]),
                key=lambda row: (row["cheapest_nightly"], row["hotel_key"]))
            outside = [row for row in eligible if row.get("neighbourhood")
                       and row["neighbourhood"] not in excluded]
            hotel_result["cheapest"] = eligible[0] if eligible else None
            hotel_result["cheapest_outside_top5"] = outside[0] if outside else None
            note = "Neighbourhood affordability uses the saved reference stay shown in hotel_query. Those quotes apply only to those dates and adult occupancy, not to an unspecified trip or the entire month. Give exact stay details for a different trip."
            facts["reference_quote_context"] = True
            facts["limitations"].append(note)
        else:
            hotel_result = HotelService(offline=offline).search(
                details["check_in"], details["nights"], details["guests"], details["max_price_per_night"],
                top5_ids=excluded, month=month, limit=hotel_limit or config.HOTEL_DEFAULT_LIMIT)
        tables["Hotels and booking-site prices"] = _records(hotel_frame(hotel_result["hotels"]))
        facts["hotel_query"] = hotel_result["query"]
        facts["cheapest_in_budget"] = _hotel_facts(hotel_result["cheapest"])
        facts["cheapest_outside_highest_incident_areas"] = _hotel_facts(hotel_result["cheapest_outside_top5"])
        facts["lowest_returned_quotes"] = [_hotel_facts(row) for row in hotel_result["hotels"][:config.TOP_NEIGHBOURHOODS]]
        facts["sources"]["hotels"] = hotel_result["sources"]
        facts["limitations"].extend(hotel_result["warnings"])
        if any("near " in p.lower() for p in details.get("preferences", [])):
            facts["limitations"].append("Named-landmark proximity is not automatically geocoded. The hotel table and selected-hotel distance comparison are available.")
        if intent == "nearby" and hotel_result["hotels"]:
            selected_hotel = hotel_result["cheapest"] or hotel_result["hotels"][0]
            # Resolve an explicitly named returned hotel; otherwise label the
            # cheapest returned option as the reference instead of pretending
            # that it was chosen by the user.
            for row in hotel_result["hotels"]:
                if any(row["hotel"].casefold() in preference.casefold() for preference in details.get("preferences", [])):
                    selected_hotel = row
                    break
            nearby = nearby_hotels(hotel_result["hotels"], selected_hotel["hotel_key"])
            tables["Nearby alternatives"] = _records(hotel_frame(nearby))
            facts["nearby_reference"] = _hotel_facts(selected_hotel)
            facts["nearby_radius_km"] = config.NEARBY_HOTEL_KM
            facts["nearby"] = [dict(_hotel_facts(row), distance_km=row["distance_km"]) for row in nearby[:config.TOP_ATTRACTIONS]]
            priced = [row for row in nearby if row.get("cheapest_nightly") is not None]
            reference_price = selected_hotel.get("cheapest_nightly")
            budget = details["max_price_per_night"]
            cheaper = [row for row in priced if reference_price is not None
                       and row["cheapest_nightly"] < reference_price]
            eligible = [row for row in cheaper if row["cheapest_nightly"] <= budget]
            cheapest = min(eligible, key=lambda row: (row["cheapest_nightly"], row["distance_km"])) if eligible else None
            facts["nearby_price_comparison"] = {
                "reference_nightly": reference_price, "max_price_per_night": budget,
                "returned_nearby_count": len(nearby), "priced_nearby_count": len(priced),
                "cheaper_count": len(cheaper), "cheaper_within_budget_count": len(eligible),
                "cheapest_cheaper_within_budget": dict(_hotel_facts(cheapest), distance_km=cheapest["distance_km"]) if cheapest else None,
            }
    elif intent == "places":
        if previous_hotels and previous_hotels.get("query", {}).get("month") == month:
            hotel_result = refresh_saved_prices(previous_hotels)
        else:
            hotel_result = load_saved_hotels(month)

    if intent in ("places", "combined", "neighbourhoods"):
        service = PlacesService(offline=offline)
        attractions = service.attractions()
        hotel_rows = hotel_result["hotels"] if hotel_result else []
        ranked = rank_places(attractions, hotel_rows, monthly, month, details.get("max_price_per_night"), details.get("preferences", []))
        tables["Top places"] = ranked["top_attractions"]
        tables["Top neighbourhoods"] = ranked["top_neighbourhoods"]
        facts["top_places"] = [{key: row.get(key) for key in config.ATTRACTION_FACT_COLUMNS} for row in ranked["top_attractions"]]
        facts["top_neighbourhoods"] = ranked["top_neighbourhoods"]
        facts["sources"]["places"] = ranked["sources"]
        facts["limitations"].extend(ranked["warnings"] + service.warnings)
        if hotel_result:
            facts["hotel_query"] = hotel_result["query"]
            facts["limitations"].extend(hotel_result["warnings"])
        if intent == "combined":
            months = best_months()
            tables["Best months"] = _records(months)
            facts["best_months"] = _records(months.head(3).round(3))
    return {"facts": safe_json(facts), "tables": safe_json(tables), "hotel_result": hotel_result}
