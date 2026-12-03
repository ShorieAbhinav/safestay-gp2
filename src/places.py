"""Task 8: OpenStreetMap attractions joined to incident and hotel facts."""

from __future__ import annotations

import argparse
import calendar
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

import pandas as pd

import config
from cache import CacheError, request_json
from geo import boundary_bbox, haversine_km, locate_neighbourhood, prepare_boundaries
from hotels import _age, _positive_number, load_boundaries


def _records(value):
    return value.to_dict("records") if isinstance(value, pd.DataFrame) else list(value or [])


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _scale(value, values, inverse=False):
    if value is None:
        return None
    numbers = [number for number in values if number is not None]
    if not numbers:
        return None
    lower, upper = min(numbers), max(numbers)
    result = (value - lower) / (upper - lower) if upper > lower else config.NORMALIZED_NEUTRAL_SCORE
    return 1 - result if inverse else result


def _category_preferences(preferences):
    included, excluded = set(), set()
    aliases = sorted(config.ATTRACTION_PREFERENCE_TYPES.items(), key=lambda pair: len(pair[0]), reverse=True)
    for preference in ([preferences] if isinstance(preferences, str) else preferences):
        text, occupied = str(preference).casefold(), []
        for phrase, category in aliases:
            pattern = r"(?<!\w)" + r"\s+".join(re.escape(word) for word in phrase.split()) + r"(?!\w)"
            for match in re.finditer(pattern, text):
                if any(match.start() < end and match.end() > start for start, end in occupied):
                    continue
                occupied.append(match.span())
                prefix = re.split(r"\bbut\b|;", text[:match.start()])[-1]
                starts_negative = bool(re.match(r"\s*(?:avoid|no|not|excluding|without)\b(?!\s+only\b)", prefix))
                negative = starts_negative or bool(re.search(r"\b(?:no|not|avoid|excluding|without)\s+$", prefix))
                (excluded if negative else included).add(category)
    return included, excluded


def overpass_query(boundaries):
    south, west, north, east = boundary_bbox(boundaries)
    box = f"{south},{west},{north},{east}"
    categories = "|".join(config.TOURISM_TYPES)
    return (f"[out:json][timeout:{config.OVERPASS_QUERY_TIMEOUT_SECONDS}];"
            f'(nwr["tourism"~"^({categories})$"]["name"]({box});'
            f'nwr["leisure"="park"]["name"]({box}););out center;')


def _validate_overpass(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
        raise ValueError("Overpass did not return an element list.")
    if payload.get("remark"):
        raise ValueError("Overpass returned a partial result or execution warning.")


class PlacesService:
    def __init__(self, cache_dir=None, boundaries=None, offline=False, requester=None, endpoint=None):
        self.cache_dir = cache_dir or config.CACHE_DIR
        self.boundaries = prepare_boundaries(boundaries) if boundaries is not None else None
        self.offline = offline
        self.requester = requester or request_json
        self.endpoint = endpoint
        self.boundary_source = None
        self.sources = []
        self.warnings = []

    def attractions(self, force_refresh=False):
        self.sources = []
        self.warnings = []
        if self.boundaries is None:
            envelope = load_boundaries(cache_dir=self.cache_dir, offline=self.offline, requester=self.requester)
            self.boundaries = prepare_boundaries(envelope["data"])
            self.boundary_source = {"source": "Chicago community boundaries", "url": config.BOUNDARIES_URL,
                                    "retrieved_at": envelope["retrieved_at"], "from_cache": envelope["from_cache"]}
        if self.boundary_source:
            self.sources.append(self.boundary_source)
        endpoints = (self.endpoint,) if self.endpoint else (config.OVERPASS_URL, *config.OVERPASS_FALLBACK_URLS)
        parameters = {"method": "POST", "data": {"data": overpass_query(self.boundaries)},
                      "headers": {"User-Agent": config.SERVICE_USER_AGENT}, "cache_dir": self.cache_dir,
                      "timeout": config.OVERPASS_TIMEOUT_SECONDS, "validate": _validate_overpass}
        envelope, endpoint, last_error = None, None, None
        if not force_refresh or self.offline:
            for candidate in endpoints:
                try:
                    envelope = self.requester("overpass", candidate, offline=True, **parameters)
                    if not self.offline and str(envelope.get("warning", "")).startswith("Offline mode"):
                        envelope = dict(envelope, warning="Using a saved OpenStreetMap response.")
                    endpoint = candidate
                    break
                except CacheError as exc:
                    last_error = exc
        if envelope is None and not self.offline:
            for candidate in endpoints:
                try:
                    envelope = self.requester("overpass", candidate, offline=False, refresh=force_refresh, **parameters)
                    endpoint = candidate
                    break
                except CacheError as exc:
                    last_error = exc
                    self.warnings.append(f"Overpass endpoint unavailable: {candidate}; checked its cache and the configured fallback.")
        if envelope is None:
            raise RuntimeError("Attractions are unavailable from Overpass and all configured exact caches.") from last_error
        if endpoint != config.OVERPASS_URL:
            self.warnings.append(f"Using the public Overpass fallback instance: {endpoint}.")
        self.sources.append({"source": "OpenStreetMap via Overpass", "url": endpoint,
                             "retrieved_at": envelope["retrieved_at"], "from_cache": envelope["from_cache"],
                             "attribution": config.OSM_ATTRIBUTION})
        if envelope.get("warning"):
            self.warnings.append(envelope["warning"])
        rows, seen, rejected, duplicates = [], set(), 0, 0
        for element in envelope["data"]["elements"]:
            if not isinstance(element, dict) or element.get("type") not in ("node", "way", "relation"):
                continue
            identifier = f"{element['type']}/{element.get('id')}"
            if element.get("id") is None or identifier in seen:
                continue
            seen.add(identifier)
            tags = element.get("tags") or {}
            name = str(tags.get("name", "")).strip()
            coordinates = element if element["type"] == "node" else element.get("center") or {}
            try:
                lat, lon = float(coordinates["lat"]), float(coordinates["lon"])
                if not math.isfinite(lat) or not math.isfinite(lon):
                    raise ValueError("Nonfinite coordinate")
                area = locate_neighbourhood(lat, lon, self.boundaries)
            except (ValueError, TypeError, KeyError):
                area = None
            category = tags.get("tourism") if tags.get("tourism") in config.TOURISM_TYPES else "park" if tags.get("leisure") == "park" else None
            if not name or not area or category is None:
                rejected += 1
                continue
            duplicate = next((row for row in rows if
                              (tags.get("wikidata") and row.get("wikidata") == tags["wikidata"]
                               or row["attraction"].casefold() == name.casefold())
                              and haversine_km(lat, lon, row["lat"], row["lon"]) <= config.OSM_DUPLICATE_DISTANCE_KM), None)
            if duplicate:
                duplicate["osm_objects"].append(identifier)
                if tags.get("wikipedia"):
                    duplicate["wikipedia"] = tags["wikipedia"]
                if tags.get("wikidata"):
                    duplicate["wikidata"] = tags["wikidata"]
                duplicate["has_wikipedia_or_wikidata"] = bool(duplicate["wikipedia"] or duplicate["wikidata"])
                duplicates += 1
                continue
            rows.append({"osm_id": identifier, "osm_objects": [identifier], "attraction": name,
                         "category": category, "lat": lat, "lon": lon, "neighbourhood": area["neighbourhood"],
                         "wikipedia": tags.get("wikipedia"), "wikidata": tags.get("wikidata"),
                         "has_wikipedia_or_wikidata": bool(tags.get("wikipedia") or tags.get("wikidata")),
                         "retrieved_at": envelope["retrieved_at"], "from_cache": envelope["from_cache"],
                         "osm_source": endpoint, "osm_attribution": config.OSM_ATTRIBUTION,
                         "coordinate_basis": "OSM node" if element["type"] == "node" else "OSM bounding-box centre"})
        rows.sort(key=lambda row: (row["attraction"].casefold(), row["osm_id"]))
        if rejected:
            self.warnings.append(f"Excluded {rejected} OSM elements without a usable name, category or coordinate inside Chicago.")
        if duplicates:
            self.warnings.append(f"Combined {duplicates} nearby duplicate OSM representations; all object identifiers remain in the output.")
        if len(rows) < config.ATTRACTION_MIN_COUNT:
            self.warnings.append(f"Only {len(rows)} usable attractions were retrieved; Task 8 requires at least {config.ATTRACTION_MIN_COUNT}.")
        return rows


def rank_places(attractions, hotels, outlook_rows, month, budget, preferences=()):
    if isinstance(month, bool) or not isinstance(month, int) or month not in config.MONTHS:
        raise ValueError("Month must be an integer from 1 to 12.")
    if budget is not None and _positive_number(budget) is None:
        raise ValueError("Budget must be positive when supplied.")
    budget = float(budget) if budget is not None else None
    attraction_rows, hotel_rows, outlook_data = _records(attractions), _records(hotels), _records(outlook_rows)
    context = {str(row["neighbourhood"]).upper(): _number(row.get("month_avg")) for row in outlook_data}
    warnings = []
    if not hotel_rows:
        warnings.append("No dated hotel search is available. Hotel proximity, affordability and stay recommendations are unavailable.")
    if budget is None:
        warnings.append("A nightly budget is required before neighbourhoods can be ranked for a stay.")
    if any(str(row.get("check_in", ""))[5:7] != f"{month:02d}" for row in hotel_rows):
        warnings.append("Incident month and hotel quote dates differ. Hotel prices refer only to the exact stay dates shown, not to the whole selected month.")
    if len({(row.get("check_in"), row.get("check_out"), row.get("guests"), row.get("currency")) for row in hotel_rows}) > 1:
        raise ValueError("Hotel context mixes dates, guests or currencies; use one coherent search.")
    enriched = []
    for item in attraction_rows:
        row = dict(item)
        row["month"] = month
        row["month_avg"] = context.get(str(row["neighbourhood"]).upper())
        nearby = [hotel for hotel in hotel_rows if
                  haversine_km(row["lat"], row["lon"], hotel["lat"], hotel["lon"]) <= config.ATTRACTION_HOTEL_KM]
        available = [hotel for hotel in nearby if _positive_number(hotel.get("cheapest_nightly")) is not None]
        cheapest = min(available, key=lambda hotel: (float(hotel["cheapest_nightly"]), hotel["hotel_key"])) if available else None
        row.update(hotels_within_1km=len(nearby) if hotel_rows else None,
                   cheapest_nearby_hotel=cheapest["hotel"] if cheapest else None,
                   cheapest_nearby_hotel_key=cheapest["hotel_key"] if cheapest else None,
                   cheapest_nearby_nightly=cheapest["cheapest_nightly"] if cheapest else None,
                   hotel_check_in=cheapest.get("check_in") if cheapest else None,
                   hotel_check_out=cheapest.get("check_out") if cheapest else None,
                   hotel_guests=cheapest.get("guests") if cheapest else None,
                   hotel_price_retrieved_at=cheapest.get("retrieved_at") if cheapest else None,
                   hotel_price_from_cache=cheapest.get("from_cache") if cheapest else None,
                   hotel_price_age_seconds=_age(cheapest.get("retrieved_at")) if cheapest else None,
                   hotel_price_source=cheapest.get("source") if cheapest else None,
                   hotel_price_note=cheapest.get("price_note") if cheapest else None,
                   incident_source=config.SOURCE_INCIDENTS)
        enriched.append(row)
    monthly_values = [row["month_avg"] for row in enriched]
    hotel_counts = [row["hotels_within_1km"] for row in enriched]
    for row in enriched:
        row["incident_component"] = _scale(row["month_avg"], monthly_values, inverse=True)
        row["hotel_component"] = _scale(row["hotels_within_1km"], hotel_counts)
        row["wiki_component"] = float(bool(row.get("has_wikipedia_or_wikidata")))
        components = {"wiki": row["wiki_component"], "incidents": row["incident_component"], "hotels": row["hotel_component"]}
        if row["incident_component"] is None:
            row["score"] = None
        else:
            weights = config.ATTRACTION_SCORE_WEIGHTS
            used = {key: value for key, value in components.items() if value is not None}
            row["score"] = round(sum(weights[key] * value for key, value in used.items()) / sum(weights[key] for key in used), 6)
        row["ranking_basis"] = "incidents, wiki references and hotel proximity" if hotel_rows else "incidents and wiki references; hotel context unavailable"
    category_preferences, excluded_categories = _category_preferences(preferences)
    for row in enriched:
        row["matches_preferences"] = (not category_preferences or row["category"] in category_preferences) and row["category"] not in excluded_categories
    enriched.sort(key=lambda row: (row["score"] is None, -(row["score"] or 0), row["attraction"].casefold(), row["osm_id"]))
    for index, row in enumerate(enriched, start=1):
        row["rank"] = index if row["score"] is not None else None
    top_attractions = [row for row in enriched if row["score"] is not None and row["matches_preferences"]][:config.TOP_ATTRACTIONS]
    if (category_preferences or excluded_categories) and not top_attractions:
        warnings.append("No retrieved attractions match the requested categories.")
    neighbourhoods = []
    names = sorted(set(context) | {str(row["neighbourhood"]).upper() for row in enriched})
    for name in names:
        local_attractions = [row for row in enriched if row["neighbourhood"] == name]
        local_hotels = [row for row in hotel_rows if row["neighbourhood"] == name]
        affordable = [row for row in local_hotels if _positive_number(row.get("cheapest_nightly")) is not None
                      and budget is not None and float(row["cheapest_nightly"]) <= budget]
        eligible_attractions = [row for row in local_attractions if row["matches_preferences"]]
        quote_times = sorted(str(row["retrieved_at"]) for row in affordable if row.get("retrieved_at") is not None)
        quote_ages = [_age(row.get("retrieved_at")) for row in affordable]
        quote_ages = [age for age in quote_ages if age is not None]
        neighbourhoods.append({"neighbourhood": name, "month": month, "attraction_count": len(local_attractions),
                               "matching_attraction_count": len(eligible_attractions), "month_avg": context.get(name),
                               "hotels_in_search": len(local_hotels) if hotel_rows else None,
                               "hotels_within_budget": len(affordable) if hotel_rows and budget is not None else None,
                               "median_nightly": median(float(row["cheapest_nightly"]) for row in affordable) if affordable else None,
                               "max_price_per_night": budget,
                               "hotel_check_in": hotel_rows[0].get("check_in") if hotel_rows else None,
                               "hotel_check_out": hotel_rows[0].get("check_out") if hotel_rows else None,
                               "hotel_guests": hotel_rows[0].get("guests") if hotel_rows else None,
                               "hotel_price_retrieved_at_min": quote_times[0] if quote_times else None,
                               "hotel_price_retrieved_at_max": quote_times[-1] if quote_times else None,
                               "hotel_prices_from_cache": all(row.get("from_cache", False) for row in affordable) if affordable else None,
                               "hotel_price_age_max_seconds": max(quote_ages) if quote_ages else None,
                               "currency": config.HOTEL_CURRENCY,
                               "incident_source": config.SOURCE_INCIDENTS,
                               "eligible_for_stay": bool(affordable and eligible_attractions and context.get(name) is not None)})
    counts = [row["matching_attraction_count"] for row in neighbourhoods]
    incident_counts = [row["month_avg"] for row in neighbourhoods]
    affordable_counts = [row["hotels_within_budget"] for row in neighbourhoods]
    for row in neighbourhoods:
        components = {"attractions": _scale(row["matching_attraction_count"], counts),
                      "incidents": _scale(row["month_avg"], incident_counts, inverse=True),
                      "affordable_hotels": _scale(row["hotels_within_budget"], affordable_counts)}
        row["score"] = round(sum(config.NEIGHBOURHOOD_SCORE_WEIGHTS[key] * value for key, value in components.items()), 6) if all(value is not None for value in components.values()) else None
    neighbourhoods.sort(key=lambda row: (not row["eligible_for_stay"], row["score"] is None,
                                         -(row["score"] or 0), row["neighbourhood"]))
    ranked = 0
    for row in neighbourhoods:
        if row["eligible_for_stay"]:
            ranked += 1
            row["rank"] = ranked
        else:
            row["rank"] = None
    top_neighbourhoods = [row for row in neighbourhoods if row["eligible_for_stay"]][:config.TOP_NEIGHBOURHOODS]
    if hotel_rows and budget is not None and len(top_neighbourhoods) < config.TOP_NEIGHBOURHOODS:
        warnings.append("Fewer than five neighbourhoods have both matching attractions and a returned hotel quote within budget; no unsupported stay recommendations were added.")
    quote_context = {"check_in": hotel_rows[0].get("check_in"), "check_out": hotel_rows[0].get("check_out"),
                     "guests": hotel_rows[0].get("guests"), "currency": hotel_rows[0].get("currency")} if hotel_rows else None
    return {"month": month, "budget": budget, "attractions": enriched, "neighbourhoods": neighbourhoods,
            "top_attractions": top_attractions, "top_neighbourhoods": top_neighbourhoods,
            "warnings": list(dict.fromkeys(warnings)), "hotel_query": quote_context,
            "sources": {"incidents": config.SOURCE_INCIDENTS, "attractions": sorted({str(row.get("osm_source", config.OVERPASS_URL)) for row in enriched}),
                        "attraction_retrieved_at": sorted({str(row.get("retrieved_at")) for row in enriched}),
                        "hotel_price_retrieved_at": sorted({str(row.get("retrieved_at")) for row in hotel_rows}),
                        "attribution": config.OSM_ATTRIBUTION, "license": config.OSM_COPYRIGHT_URL},
            "scoring": {"attractions": config.ATTRACTION_SCORE_WEIGHTS,
                        "neighbourhoods": config.NEIGHBOURHOOD_SCORE_WEIGHTS,
                        "normalization": "Min-max within the candidate table; lower incident counts score higher. Equal-valued columns receive the neutral score.",
                        "missing_hotel_context": "Missing proximity weight is omitted and remaining attraction weights are normalized. Stay recommendations require dated quotes and a budget.",
                        "eligibility": "Stay recommendations need at least one matching attraction, one quoted hotel within budget and known incident context."}}


def _csv_frame(rows):
    frame = pd.DataFrame(rows)
    for column in frame:
        if any(isinstance(value, (dict, list)) for value in frame[column]):
            frame[column] = frame[column].map(lambda value: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value)
    return frame


def summary_data(result):
    columns = ("attraction", "category", "neighbourhood", "month_avg", "hotels_within_1km", "cheapest_nearby_hotel",
               "cheapest_nearby_nightly", "hotel_check_in", "hotel_check_out", "hotel_price_retrieved_at", "score")
    neighbourhoods = [{key: value for key, value in row.items()
                       if key not in ("hotel_price_age_max_seconds", "hotel_prices_from_cache")}
                      for row in result["top_neighbourhoods"]]
    from model_context import with_timestamp_context
    return json.dumps(with_timestamp_context({"month": result["month"], "budget": result["budget"], "hotel_query": result["hotel_query"],
                       "attractions": [{key: row.get(key) for key in columns} for row in result["top_attractions"]],
                       "neighbourhoods": neighbourhoods}), ensure_ascii=False, allow_nan=False)


def generate_task8_summary(data_text, *, offline=False):
    """Return a model reply together with the receipt for the same model call."""
    from grounded import grounded_summary
    from llm import last_call_metadata

    try:
        summary, attempts = grounded_summary(
            config.T8_SUMMARY_SYSTEM, config.T8_SUMMARY_INTRO, data_text, offline=offline,
            max_tokens=config.LLM_MAX_OUTPUT_TOKENS, timeout=config.LLM_TIMEOUT_SECONDS)
    except Exception as exc:
        return {"summary": None, "attempts": getattr(exc, "summary_attempts", 0),
                "model_metadata": {}, "error_type": type(exc).__name__}
    return {"summary": summary, "attempts": attempts, "model_metadata": last_call_metadata()}


def _sha256_text(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _model_receipt_problem(metadata, summary):
    if metadata.get("status") != "succeeded":
        return "No successful model-call receipt was supplied."
    if metadata.get("response_sha256") != _sha256_text(summary):
        return "The summary does not match the model response recorded by the receipt."
    for field in ("request_sha256", "request_digest"):
        if not isinstance(metadata.get(field), str) or not re.fullmatch(r"[0-9a-f]{64}", metadata[field]):
            return "The model-call receipt is missing its exact request/cache identity."
    if not metadata.get("call_id") or not isinstance(metadata.get("from_cache"), bool):
        return "The model-call receipt is missing its call/cache metadata."
    try:
        received = datetime.fromisoformat(str(metadata.get("retrieved_at")).replace("Z", "+00:00"))
        if received.tzinfo is None:
            raise ValueError("Receipt time has no timezone")
    except ValueError:
        return "The model-call receipt has no valid timezone-aware retrieval time."
    provider, model = metadata.get("provider"), metadata.get("model")
    if provider == config.MAIN_PROVIDER and model == config.MAIN_MODEL:
        pass
    elif provider == "openrouter" and isinstance(model, str) and (model.endswith(":free") or model == "openrouter/free"):
        warning = str(metadata.get("warning") or "").casefold()
        if not ("groq" in warning and ("unavailable" in warning or "fallback" in warning)):
            return "The free OpenRouter response does not document why the main provider was unavailable."
    else:
        return "The model receipt does not identify the required main model or a documented free OpenRouter fallback."
    from evidence import verify_model_receipt
    verified, reason = verify_model_receipt(metadata, content=summary)
    return None if verified else reason


def _checked_summary(data_text, summary_callback):
    """Keep table fallback separate from verified, numerically checked model work."""
    grounding = {"schema_version": config.T8_GROUNDING_SCHEMA_VERSION,
                 "status": "not_requested", "provider": None, "model": None,
                 "requested_provider": config.MAIN_PROVIDER, "requested_model": config.MAIN_MODEL,
                 "response_model": None, "retrieved_at": None, "from_cache": None,
                 "stale": None, "age_seconds": None, "attempts": 0,
                 "numbers_ok": False, "number_check_performed": False, "metadata_verified": False,
                 "used_fallback_provider": False, "reason": "No model summary was requested; data tables remain available.",
                 "data_text": data_text, "data_sha256": _sha256_text(data_text), "summary_sha256": None,
                 "summary_text": None, "model_metadata": {},
                 "checked_at": datetime.now(timezone.utc).isoformat(), "unmatched_numbers": []}
    if summary_callback is None:
        return None, grounding, "No LLM summary was generated; the checked data tables are available."
    grounding["status"] = "fallback"
    metadata = {}
    try:
        response = summary_callback(data_text)
        if isinstance(response, dict):
            summary = response.get("summary")
            attempts = response.get("attempts", 0)
            metadata = response.get("model_metadata") or {}
            if not isinstance(metadata, dict):
                metadata = {}
            if response.get("error_type"):
                grounding["error_type"] = str(response["error_type"])
        elif isinstance(response, tuple):
            summary = response[0] if response else None
            attempts = response[1] if len(response) > 1 else 0
        else:
            summary, attempts = response, 0
        grounding["attempts"] = attempts if isinstance(attempts, int) and not isinstance(attempts, bool) and attempts >= 0 else 0
        grounding["model_metadata"] = dict(metadata)
        for field in ("provider", "model", "response_model", "response_id", "retrieved_at", "from_cache", "stale",
                      "age_seconds", "warning", "response_sha256", "request_sha256", "request_digest", "call_id"):
            if field in metadata:
                grounding[field] = metadata[field]
        if not isinstance(summary, str) or not summary.strip():
            grounding["reason"] = ("Model generation was unavailable; only the data tables were written."
                                    if grounding.get("error_type") else "No numerically accepted model summary was returned.")
            return None, grounding, (f"LLM summary unavailable ({grounding['error_type']}); the checked data tables are available."
                                      if grounding.get("error_type") else "LLM summary withheld; no accepted model explanation was returned.")
        from numcheck import numbers_ok
        passed, missing = numbers_ok(summary, data_text)
        grounding.update(numbers_ok=bool(passed), number_check_performed=True,
                         unmatched_numbers=[str(value) for value in missing], summary_sha256=_sha256_text(summary))
        if not passed:
            grounding["reason"] = "The generated text contained numbers absent from the supplied data."
            return None, grounding, "LLM summary withheld because it did not pass the numerical check."
        problem = _model_receipt_problem(metadata, summary)
        if problem:
            grounding["reason"] = problem
            if metadata.get("response_sha256") and metadata["response_sha256"] != grounding["summary_sha256"]:
                return None, grounding, "LLM summary withheld because it did not match its recorded model response."
            return summary, grounding, "Text passed the numerical check, but verified model provenance is unavailable; it is not counted as completed model evidence."
        grounding.update(status="passed", metadata_verified=True, summary_text=summary,
                         used_fallback_provider=metadata["provider"] != config.MAIN_PROVIDER,
                         reason="The model receipt and exact response hash were verified, and every numerical value passed the shared check.")
        if grounding["used_fallback_provider"]:
            return summary, grounding, "A documented free OpenRouter fallback summary passed the model-receipt and numerical checks."
        return summary, grounding, "The required main-model summary passed the model-receipt and numerical checks."
    except Exception as exc:
        grounding.update(error_type=type(exc).__name__,
                         attempts=getattr(exc, "summary_attempts", grounding["attempts"]),
                         reason="Summary generation or verification failed; only the data tables were written.")
        return None, grounding, f"LLM summary unavailable ({type(exc).__name__}); the checked data tables are available."


def write_places_outputs(result, output_dir=None, summary_callback=None):
    directory = Path(output_dir or config.OUTPUTS)
    directory.mkdir(parents=True, exist_ok=True)
    month_name = calendar.month_name[result["month"]].lower()
    attractions_path = directory / config.T8_ATTRACTIONS_PATTERN.format(month=month_name)
    neighbourhoods_path = directory / config.T8_NEIGHBOURHOODS_PATTERN.format(month=month_name)
    summary_path = directory / config.T8_SUMMARY_PATTERN.format(month=month_name)
    _csv_frame(result["attractions"]).to_csv(attractions_path, index=False)
    _csv_frame(result["neighbourhoods"]).to_csv(neighbourhoods_path, index=False)
    data_text = summary_data(result)
    summary, grounding, status = _checked_summary(data_text, summary_callback)
    content = [f"# Task 8 - {calendar.month_name[result['month']]}", "", status, "", summary or "", "",
               "## Sources and date context", "", config.SOURCE_INCIDENTS, "",
               f"{config.OSM_ATTRIBUTION}; {config.OSM_COPYRIGHT_URL}", "",
               "Hotel prices apply only to this stay: " + json.dumps(result["hotel_query"]), "",
               "## Limitations", "", *["- " + warning for warning in result["warnings"]], "",
               "## Top places (data fallback)", "", "```csv", _csv_frame(result["top_attractions"]).to_csv(index=False), "```", "",
               "## Top neighbourhoods (data fallback)", "", "```csv", _csv_frame(result["top_neighbourhoods"]).to_csv(index=False), "```"]
    summary_path.write_text("\n".join(content), encoding="utf-8")
    grounding["summary_file_sha256"] = hashlib.sha256(summary_path.read_bytes()).hexdigest()
    grounding["table_sha256"] = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                                for path in (attractions_path, neighbourhoods_path)}
    provenance = {key: result[key] for key in ("month", "budget", "hotel_query", "sources", "scoring", "warnings")}
    provenance["summary_status"] = status
    provenance["grounding"] = grounding
    (directory / config.T8_PROVENANCE_PATTERN.format(month=month_name)).write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    return attractions_path, neighbourhoods_path, summary_path


def _hotel_context(hotels):
    if hotels is not None:
        return _records(hotels)
    if config.T4_HOTELS_FILE.exists():
        rows = pd.read_csv(config.T4_HOTELS_FILE).astype(object).where(lambda frame: frame.notna(), None).to_dict("records")
        for row in rows:
            row["from_cache"] = True
            row["age_seconds"] = _age(row.get("retrieved_at"))
        return rows
    return []


def attractions(month, *, hotels=None, max_price=None, service=None):
    from outlook import outlook
    service = service or PlacesService()
    result = rank_places(service.attractions(), _hotel_context(hotels), outlook(month), month, max_price)
    frame = _csv_frame(result["attractions"])
    frame.attrs["task8_result"] = result
    return frame


def neighbourhood_ranking(month, max_price, *, hotels=None, service=None):
    from outlook import outlook
    service = service or PlacesService()
    result = rank_places(service.attractions(), _hotel_context(hotels), outlook(month), month, max_price)
    frame = _csv_frame(result["neighbourhoods"])
    frame.attrs["task8_result"] = result
    return frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--months", type=int, nargs="+", required=True)
    parser.add_argument("--budget", type=float, required=True)
    parser.add_argument("--hotels", type=Path, default=config.T4_HOTELS_FILE)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--table-only", action="store_true", help="Write the data fallback without attempting an LLM summary.")
    parser.add_argument("--output-dir", type=Path, default=config.OUTPUTS)
    args = parser.parse_args()
    from outlook import outlook
    service = PlacesService(offline=args.offline)
    places = service.attractions(force_refresh=args.refresh)
    hotels = pd.read_csv(args.hotels).astype(object).where(lambda frame: frame.notna(), None).to_dict("records") if args.hotels.exists() else []
    for hotel in hotels:
        hotel["from_cache"] = True
        hotel["age_seconds"] = _age(hotel.get("retrieved_at"))
    summary_callback = None
    if not args.table_only:
        summary_callback = lambda data_text: generate_task8_summary(data_text, offline=args.offline)
    all_requested_passed = True
    for month in args.months:
        result = rank_places(places, hotels, outlook(month), month, args.budget)
        result["warnings"].extend(service.warnings)
        write_places_outputs(result, args.output_dir, summary_callback=summary_callback)
        provenance_path = args.output_dir / config.T8_PROVENANCE_PATTERN.format(month=calendar.month_name[month].lower())
        grounding = json.loads(provenance_path.read_text(encoding="utf-8"))["grounding"]
        all_requested_passed = all_requested_passed and grounding["status"] == "passed"
        print(json.dumps({"month": month, "attractions": len(result["attractions"]),
                          "neighbourhoods": len(result["neighbourhoods"]), "warnings": result["warnings"],
                          "grounding": grounding}, indent=2), flush=True)
    return 0 if args.table_only or all_requested_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
