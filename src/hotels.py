"""Task 4: real hotel inventory, dated quotes, and distance-based alternatives."""

from __future__ import annotations

import argparse
import json
import math
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

import config
from cache import request_json
from geo import haversine_km, locate_neighbourhood, prepare_boundaries


def _positive_number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def _age(retrieved_at):
    try:
        received = datetime.fromisoformat(str(retrieved_at).replace("Z", "+00:00"))
        if received.tzinfo is None:
            return None
        return max(0.0, (datetime.now(timezone.utc) - received).total_seconds())
    except (TypeError, ValueError):
        return None


def _validate_boundaries(payload):
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise ValueError("The boundary service did not return a GeoJSON FeatureCollection.")
    if not payload.get("features"):
        raise ValueError("The boundary service returned no community areas.")


def load_boundaries(*, cache_dir=None, offline=False, requester=None):
    """Use the team's original boundary download when its provenance is available."""
    if config.BOUNDARIES_FILE.is_file():
        payload = json.loads(config.BOUNDARIES_FILE.read_text(encoding="utf-8"))
        _validate_boundaries(payload)
        stamp_file = config.BOUNDARIES_FILE.with_suffix(".retrieved_at")
        received = stamp_file.read_text(encoding="utf-8").strip() if stamp_file.exists() else None
        return {"data": payload, "retrieved_at": received, "from_cache": True,
                "stale": False, "age_seconds": _age(received), "source": "socrata_chicago",
                "warning": None if received else "Legacy boundary cache has no retrieval timestamp."}
    return (requester or request_json)(
        "socrata_chicago", config.BOUNDARIES_URL, params={"$limit": config.XOTELO_PAGE_SIZE},
        headers={"User-Agent": config.SERVICE_USER_AGENT}, cache_dir=cache_dir or config.CACHE_DIR,
        offline=offline, timeout=config.HTTP_TIMEOUT_SECONDS, validate=_validate_boundaries,
    )


def validate_stay(check_in, nights, guests, budget):
    if isinstance(check_in, datetime):
        check_in = check_in.date()
    if isinstance(check_in, str):
        try:
            check_in = date.fromisoformat(check_in)
        except ValueError as exc:
            raise ValueError("Check-in must be a valid date in YYYY-MM-DD format.") from exc
    if not isinstance(check_in, date):
        raise ValueError("A check-in date is required.")
    today = datetime.now(ZoneInfo(config.APP_TIMEZONE)).date()
    if check_in <= today:
        raise ValueError("Check-in must be in the future.")
    if (check_in - today).days > config.HOTEL_MAX_ADVANCE_DAYS:
        raise ValueError("Check-in must be within about eleven months.")
    if isinstance(nights, bool) or not isinstance(nights, int) or not 1 <= nights <= config.HOTEL_MAX_NIGHTS:
        raise ValueError(f"Nights must be an integer from 1 to {config.HOTEL_MAX_NIGHTS}.")
    if isinstance(guests, bool) or not isinstance(guests, int) or not 1 <= guests <= config.HOTEL_MAX_GUESTS:
        raise ValueError(f"Guests must be an integer from 1 to {config.HOTEL_MAX_GUESTS}.")
    if _positive_number(budget) is None:
        raise ValueError("A positive finite nightly budget is required.")
    return check_in, check_in + timedelta(days=nights)


def _validate_xotelo(payload, collection):
    if not isinstance(payload, dict) or payload.get("error"):
        raise ValueError("Xotelo returned an API error.")
    result = payload.get("result")
    if not isinstance(result, dict) or not isinstance(result.get(collection), list):
        raise ValueError("Xotelo returned an unexpected response structure.")


def _source(envelope, url, description):
    return {"source": envelope.get("source"), "url": url, "description": description,
            "retrieved_at": envelope.get("retrieved_at"), "from_cache": envelope.get("from_cache"),
            "stale": envelope.get("stale"), "age_seconds": envelope.get("age_seconds")}


class HotelService:
    def __init__(self, cache_dir=None, boundaries=None, offline=False, requester=None):
        self.cache_dir = cache_dir or config.CACHE_DIR
        self.boundaries = prepare_boundaries(boundaries) if boundaries is not None else None
        self.offline = offline
        self.requester = requester or request_json
        self.boundary_source = None

    def _boundaries(self):
        if self.boundaries is None:
            envelope = load_boundaries(cache_dir=self.cache_dir, offline=self.offline, requester=self.requester)
            self.boundaries = prepare_boundaries(envelope["data"])
            self.boundary_source = _source(envelope, config.BOUNDARIES_URL, "Chicago community boundaries")
        return self.boundaries

    def catalogue(self, limit=None, force_refresh=False):
        target = config.HOTEL_DEFAULT_LIMIT if limit is None else limit
        if isinstance(target, bool) or not isinstance(target, int) or target < 1:
            raise ValueError("Hotel limit must be a positive integer.")
        boundaries = self._boundaries()
        hotels, sources, warnings, seen = [], [], [], set()
        offset, rejected = 0, 0
        while len(hotels) < target:
            envelope = self.requester(
                "xotelo", config.XOTELO_LIST_URL,
                params={"location_key": config.XOTELO_LOCATION_KEY, "limit": config.XOTELO_PAGE_SIZE,
                        "offset": offset}, headers={"User-Agent": config.SERVICE_USER_AGENT},
                cache_dir=self.cache_dir, offline=self.offline, refresh=force_refresh,
                timeout=config.HTTP_TIMEOUT_SECONDS,
                validate=lambda payload: _validate_xotelo(payload, "list"),
            )
            sources.append(_source(envelope, config.XOTELO_LIST_URL, "Hotel inventory"))
            if envelope.get("warning"):
                warnings.append(envelope["warning"])
            result = envelope["data"]["result"]
            page = result["list"]
            new_keys = 0
            for item in page:
                if not isinstance(item, dict) or not item.get("key") or item["key"] in seen:
                    continue
                seen.add(item["key"])
                new_keys += 1
                coordinates = item.get("geo") or {}
                try:
                    lat, lon = float(coordinates["latitude"]), float(coordinates["longitude"])
                    if not math.isfinite(lat) or not math.isfinite(lon):
                        raise ValueError("Nonfinite coordinate")
                    neighbourhood = locate_neighbourhood(lat, lon, boundaries)
                except (TypeError, KeyError, ValueError):
                    neighbourhood = None
                if neighbourhood is None or not str(item.get("name", "")).strip():
                    rejected += 1
                    continue
                hotels.append({"hotel_key": item["key"], "hotel": item["name"], "lat": lat, "lon": lon,
                               "neighbourhood": neighbourhood["neighbourhood"],
                               "accommodation_type": item.get("accommodation_type"),
                               "hotel_url": item.get("url"), "catalogue_retrieved_at": envelope["retrieved_at"]})
                if len(hotels) >= target:
                    break
            offset += len(page)
            total = result.get("total_count")
            if not page or not new_keys or (isinstance(total, (int, float)) and offset >= total):
                break
        if rejected:
            warnings.append(f"Excluded {rejected} inventory records without a usable name or a coordinate inside Chicago.")
        if len(hotels) < target:
            warnings.append(f"Only {len(hotels)} valid Chicago hotels were returned for a requested limit of {target}.")
        return {"hotels": hotels, "sources": sources, "warnings": warnings}

    def _quote(self, hotel, check_in, check_out, nights, guests, force_refresh):
        def validate(payload):
            _validate_xotelo(payload, "rates")
            result = payload["result"]
            if result.get("chk_in") != check_in or result.get("chk_out") != check_out:
                raise ValueError("Xotelo returned prices for different dates.")
            if result.get("currency", config.HOTEL_CURRENCY) != config.HOTEL_CURRENCY:
                raise ValueError("Xotelo returned a different currency.")
            if result.get("hotel_key") is not None and str(result["hotel_key"]) != str(hotel["hotel_key"]):
                raise ValueError("Xotelo returned a different hotel.")
            for field, expected in (("adults", guests), ("rooms", config.HOTEL_ROOMS)):
                if result.get(field) is not None and _positive_number(result[field]) != expected:
                    raise ValueError("Xotelo returned a different occupancy.")

        envelope = self.requester(
            "xotelo", config.XOTELO_RATES_URL,
            params={"hotel_key": hotel["hotel_key"], "chk_in": check_in, "chk_out": check_out,
                    "adults": guests, "rooms": config.HOTEL_ROOMS, "currency": config.HOTEL_CURRENCY},
            headers={"User-Agent": config.SERVICE_USER_AGENT}, cache_dir=self.cache_dir,
            offline=self.offline, refresh=force_refresh, ttl_seconds=config.PRICE_CACHE_TTL_SECONDS,
            timeout=config.HTTP_TIMEOUT_SECONDS, validate=validate,
        )
        prices = []
        for offer in envelope["data"]["result"]["rates"]:
            if not isinstance(offer, dict):
                continue
            price = _positive_number(offer.get("rate"))
            if price is None or not (offer.get("name") or offer.get("code")):
                continue
            prices.append({"site": offer.get("name") or offer["code"], "code": offer.get("code"),
                           "nightly_price": price, "tax": offer.get("tax"), "price_basis": "provider_quoted_rate"})
        row = self._finish_row(hotel, prices, envelope, check_in, check_out, nights, guests, "Xotelo", config.XOTELO_RATES_URL)
        row["provider_timestamp"] = envelope["data"].get("timestamp")
        return row, envelope.get("warning")

    @staticmethod
    def _finish_row(hotel, prices, envelope, check_in, check_out, nights, guests, source, source_url):
        prices = sorted(prices, key=lambda p: (p["nightly_price"], p["site"]))
        cheapest = prices[0] if prices else None
        row = dict(hotel, check_in=check_in, check_out=check_out, nights=nights, guests=guests,
                   rooms=config.HOTEL_ROOMS, currency=config.HOTEL_CURRENCY, prices_by_site=prices,
                   cheapest_site=cheapest["site"] if cheapest else None,
                   cheapest_nightly=cheapest["nightly_price"] if cheapest else None,
                   total_stay=round(cheapest["nightly_price"] * nights * config.HOTEL_ROOMS, 2) if cheapest else None,
                   retrieved_at=envelope.get("retrieved_at"), from_cache=bool(envelope.get("from_cache")),
                   stale=bool(envelope.get("stale")), age_seconds=envelope.get("age_seconds"),
                   source=source, source_url=source_url, price_status="available" if cheapest else "no_rates",
                   price_note="Provider-quoted nightly rate; taxes and mandatory fees are not confirmed. Total is nightly quote × nights × rooms.")
        for offer in prices:
            row[offer["site"]] = min(row.get(offer["site"], float("inf")), offer["nightly_price"])
        return row

    def _backup(self, check_in, check_out, nights, guests, limit, force_refresh):
        key = os.environ.get("SERPAPI_KEY")
        if not key:
            raise RuntimeError("The optional SerpApi backup has no configured key.")
        rows, sources, token, seen = [], [], None, set()
        while len(rows) < limit:
            params = {"engine": "google_hotels", "q": f"Hotels in {config.CITY}, Illinois",
                      "check_in_date": check_in, "check_out_date": check_out, "adults": guests,
                      "currency": config.HOTEL_CURRENCY, "gl": "us", "hl": "en", "api_key": key}
            if token:
                params["next_page_token"] = token

            def validate(payload):
                if not isinstance(payload, dict) or payload.get("error") or not isinstance(payload.get("properties"), list):
                    raise ValueError("The backup returned an error or no property list.")

            envelope = self.requester("serpapi", config.SERPAPI_URL, params=params, cache_dir=self.cache_dir,
                                      offline=self.offline, refresh=force_refresh, timeout=config.HTTP_TIMEOUT_SECONDS,
                                      ttl_seconds=config.PRICE_CACHE_TTL_SECONDS, validate=validate)
            sources.append(_source(envelope, config.SERPAPI_URL, "SerpApi Google Hotels backup"))
            for item in envelope["data"]["properties"]:
                identifier = item.get("property_token")
                if not identifier or identifier in seen:
                    continue
                seen.add(identifier)
                coordinates = item.get("gps_coordinates") or {}
                try:
                    lat, lon = float(coordinates["latitude"]), float(coordinates["longitude"])
                    area = locate_neighbourhood(lat, lon, self._boundaries())
                except (TypeError, ValueError, KeyError):
                    area = None
                if not area or not item.get("name"):
                    continue
                prices = []
                for offer in item.get("prices") or []:
                    rate = offer.get("rate_per_night") or {}
                    basis = "before_taxes_fees" if _positive_number(rate.get("extracted_before_taxes_fees")) else "provider_quoted_rate"
                    amount = _positive_number(rate.get("extracted_before_taxes_fees")) or _positive_number(rate.get("extracted_lowest"))
                    if amount and offer.get("source"):
                        prices.append({"site": offer["source"], "code": offer["source"], "nightly_price": amount,
                                       "tax": None, "price_basis": basis})
                if not prices:
                    rate = item.get("rate_per_night") or {}
                    amount = _positive_number(rate.get("extracted_before_taxes_fees")) or _positive_number(rate.get("extracted_lowest"))
                    if amount:
                        prices.append({"site": "Google Hotels (booking site not returned)", "code": "google_hotels",
                                       "nightly_price": amount, "tax": None, "price_basis": "provider_quoted_rate"})
                hotel = {"hotel_key": f"serpapi:{identifier}", "hotel": item["name"], "lat": lat, "lon": lon,
                         "neighbourhood": area["neighbourhood"], "hotel_url": item.get("link"),
                         "catalogue_retrieved_at": envelope["retrieved_at"]}
                rows.append(self._finish_row(hotel, prices, envelope, check_in, check_out, nights, guests,
                                             "SerpApi Google Hotels", config.SERPAPI_URL))
                if len(rows) >= limit:
                    break
            next_token = (envelope["data"].get("serpapi_pagination") or {}).get("next_page_token")
            if not next_token or next_token == token:
                break
            token = next_token
        return rows, sources

    def search(self, check_in, nights, guests, max_price_per_night, top5_ids=None, limit=None,
               force_refresh=False, month=None, progress=None):
        arrival, departure = validate_stay(check_in, nights, guests, max_price_per_night)
        max_price_per_night = float(max_price_per_night)
        if month is not None and (isinstance(month, bool) or not isinstance(month, int) or month != arrival.month):
            raise ValueError("Hotel-search month must match the check-in date.")
        target = config.HOTEL_DEFAULT_LIMIT if limit is None else limit
        if isinstance(target, bool) or not isinstance(target, int) or target < 1:
            raise ValueError("Hotel limit must be a positive integer.")
        check_in, check_out = arrival.isoformat(), departure.isoformat()
        warnings, sources, rows = [], [], []
        self._boundaries()
        try:
            catalogue = self.catalogue(target, force_refresh)
        except Exception as exc:
            warnings.append(f"Xotelo inventory is unavailable ({type(exc).__name__}); no exact cached inventory could be used.")
            try:
                rows, backup_sources = self._backup(check_in, check_out, nights, guests, target, force_refresh)
                sources.extend(backup_sources)
                warnings.append("Using the optional SerpApi Google Hotels backup. Site coverage may differ from Xotelo.")
            except Exception as backup_exc:
                raise RuntimeError("Hotel inventory could not be loaded from Xotelo, its cache, or the configured backup.") from backup_exc
        else:
            warnings.extend(catalogue["warnings"])
            sources.extend(catalogue["sources"])
            failures = 0
            circuit_open = False
            for index, hotel in enumerate(catalogue["hotels"]):
                if progress:
                    progress(index, len(catalogue["hotels"]), hotel["hotel"])
                try:
                    if circuit_open:
                        offline_before = self.offline
                        self.offline = True
                        try:
                            row, warning = self._quote(hotel, check_in, check_out, nights, guests, False)
                        finally:
                            self.offline = offline_before
                    else:
                        row, warning = self._quote(hotel, check_in, check_out, nights, guests, force_refresh)
                    if warning:
                        warnings.append(f"{hotel['hotel']}: {warning}")
                    if row["stale"] and warning and not circuit_open:
                        failures += 1
                    elif not circuit_open:
                        failures = 0
                except Exception as exc:
                    failures += 1
                    row = self._finish_row(hotel, [], {}, check_in, check_out, nights, guests, "Xotelo", config.XOTELO_RATES_URL)
                    row["price_status"] = "unavailable"
                    row["price_note"] = "The service failed and no usable quote for these exact dates and guests was cached."
                    warnings.append(f"No price for {hotel['hotel']} ({type(exc).__name__}).")
                rows.append(row)
                if failures >= config.HOTEL_MAX_CONSECUTIVE_ERRORS and not circuit_open:
                    circuit_open = True
                    warnings.append("Repeated hotel-service failures: remaining hotels use only exact cached quotes for this search.")
            if progress:
                progress(len(rows), len(rows), "Done")
        if self.boundary_source:
            sources.append(self.boundary_source)
        rows.sort(key=lambda row: (row["cheapest_nightly"] is None, row["cheapest_nightly"] or float("inf"), row["hotel_key"]))
        affordable = [row for row in rows if row["cheapest_nightly"] is not None and row["cheapest_nightly"] <= max_price_per_night]
        excluded = {str(name).upper() for name in top5_ids or ()}
        outside = [row for row in affordable if row["neighbourhood"] not in excluded] if excluded else []
        if not excluded:
            warnings.append("Task 2's highest-incident neighbourhood list was not supplied; its exclusion result is unavailable.")
        if any(row["price_status"] != "available" for row in rows):
            warnings.append("Cheapest means cheapest among returned usable quotes; unavailable hotels are not assumed free.")
        if len(rows) < config.HOTEL_MIN_COUNT:
            warnings.append("This search contains fewer than the fifty hotels required for the full Task 4 output; use the full run for submission.")
        return {"hotels": rows, "cheapest": affordable[0] if affordable else None,
                "cheapest_outside_top5": outside[0] if outside else None,
                "sources": sources, "warnings": list(dict.fromkeys(warnings)),
                "query": {"city": config.CITY, "check_in": check_in, "check_out": check_out, "nights": nights,
                          "guests": guests, "max_price_per_night": float(max_price_per_night), "month": arrival.month,
                          "currency": config.HOTEL_CURRENCY, "rooms": config.HOTEL_ROOMS,
                          "excluded_top5": sorted(excluded)}}


def nearby_hotels(hotels, selected_key, radius_km=None):
    radius = config.NEARBY_HOTEL_KM if radius_km is None else radius_km
    if _positive_number(radius) is None:
        raise ValueError("A positive distance radius is required.")
    rows = hotels.to_dict("records") if isinstance(hotels, pd.DataFrame) else hotels
    selected = next((row for row in rows if row["hotel_key"] == selected_key), None)
    if selected is None:
        raise ValueError("The selected hotel is not in this search.")
    nearby = []
    for row in rows:
        if row["hotel_key"] == selected_key:
            continue
        distance = haversine_km(selected["lat"], selected["lon"], row["lat"], row["lon"])
        if distance <= radius:
            nearby.append(dict(row, selected_hotel_key=selected_key, selected_hotel=selected["hotel"],
                               distance_km=round(distance, 4)))
    return sorted(nearby, key=lambda row: (_positive_number(row.get("cheapest_nightly")) is None,
                                          _positive_number(row.get("cheapest_nightly")) or float("inf"), row["distance_km"]))


def hotel_frame(rows):
    frame = pd.DataFrame(rows)
    if "prices_by_site" in frame:
        frame["prices_by_site"] = frame["prices_by_site"].map(lambda value: json.dumps(value, ensure_ascii=False))
    return frame


def write_hotel_outputs(result, output_dir=None, selected_keys=None):
    directory = Path(output_dir or config.OUTPUTS)
    directory.mkdir(parents=True, exist_ok=True)
    hotel_frame(result["hotels"]).to_csv(directory / "t4_hotels.csv", index=False)
    keys = selected_keys or [row["hotel_key"] for row in result["hotels"][:2]]
    nearby = []
    for key in dict.fromkeys(keys):
        nearby.extend(nearby_hotels(result["hotels"], key))
    frame = hotel_frame(nearby)
    if frame.empty:
        frame = pd.DataFrame(columns=["selected_hotel_key", "selected_hotel", "hotel_key", "hotel", "distance_km", "cheapest_nightly", "neighbourhood"])
    frame.to_csv(directory / "t4_nearby.csv", index=False)
    manifest = {"query": result["query"], "sources": result["sources"], "warnings": result["warnings"],
                "selected_nearby_hotels": list(keys), "hotel_count": len(result["hotels"]),
                "priced_hotel_count": sum(row["cheapest_nightly"] is not None for row in result["hotels"])}
    (directory / "t4_provenance.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return directory / "t4_hotels.csv", directory / "t4_nearby.csv"


def find_hotels(check_in, nights, guests, max_price, month):
    from outlook import outlook
    top5 = outlook(month).nlargest(config.TOP_NEIGHBOURHOODS, "month_avg")["neighbourhood"].tolist()
    result = HotelService().search(check_in, nights, guests, max_price, top5_ids=top5, month=month)
    frame = hotel_frame(result["hotels"])
    frame.attrs["search_result"] = result
    return frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-in", required=True)
    parser.add_argument("--nights", type=int, required=True)
    parser.add_argument("--guests", type=int, required=True)
    parser.add_argument("--budget", type=float, required=True)
    parser.add_argument("--limit", type=int, default=config.HOTEL_DEFAULT_LIMIT)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=config.OUTPUTS)
    args = parser.parse_args()
    from outlook import outlook
    month = date.fromisoformat(args.check_in).month
    excluded = outlook(month).nlargest(config.TOP_NEIGHBOURHOODS, "month_avg")["neighbourhood"].tolist()
    result = HotelService(offline=args.offline).search(
        args.check_in, args.nights, args.guests, args.budget, top5_ids=excluded, limit=args.limit,
        force_refresh=args.refresh, progress=lambda index, count, name: print(f"{index}/{count}: {name}", flush=True))
    write_hotel_outputs(result, args.output_dir)
    print(json.dumps({"hotels": len(result["hotels"]), "priced": sum(row["cheapest_nightly"] is not None for row in result["hotels"]),
                      "warnings": result["warnings"]}, indent=2))


if __name__ == "__main__":
    main()
