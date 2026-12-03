"""Derived clock-time context for the unchanged shared numerical checker."""
from datetime import datetime, timezone
import json
import re


def with_timestamp_context(facts):
    """Keep source timestamps intact and expose their UTC time to second precision.

    The shared lexical checker misses an ISO hour after 'T' and compares fractional
    seconds with whole seconds in prose. These values come only from actual aware
    retrieval timestamps; this does not allow arbitrary numbers or rounded counts.
    """
    recorded = {}

    def visit(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if str(key).endswith("retrieved_at") and isinstance(child, str):
                    try:
                        stamp = datetime.fromisoformat(child.replace("Z", "+00:00"))
                        if stamp.tzinfo is not None:
                            recorded[child] = stamp.astimezone(timezone.utc).strftime("%H:%M:%S")
                    except ValueError:
                        pass
                visit(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                visit(child)

    visit(facts)
    if not recorded or not isinstance(facts, dict):
        return facts
    return dict(facts, recorded_times_utc=[
        {"timestamp": stamp, "time_utc_to_seconds": recorded[stamp]}
        for stamp in sorted(recorded)
    ])


def compact_model_context(facts, *, threshold):
    """Reduce duplicated comparison context without truncating ranked results.

    Full facts and booking-site tables remain in the conversation. Only large
    model inputs are condensed; quote identities and exceptional stay fields
    remain attached to each result, and the shared stay remains in hotel_query.
    """
    if not isinstance(facts, dict) or len(json.dumps(facts, ensure_ascii=False,
                                                  separators=(",", ":"))) <= threshold:
        return facts
    notes = []
    query = facts.get("hotel_query") or {}
    incidents = (facts.get("sources") or {}).get("incidents")
    shared_fields = {"currency": "currency", "check_in": "check_in", "check_out": "check_out",
                     "guests": "guests", "hotel_check_in": "check_in",
                     "hotel_check_out": "check_out", "hotel_guests": "guests"}
    cache_notice = re.compile(r"(?:^|: )Offline mode: using (?:a saved|an expired cached) response\.$")

    def compact(value, field=None):
        if isinstance(value, dict):
            result = {}
            for key, child in value.items():
                if key == "prices_by_site":
                    continue
                if key == "price_note" and isinstance(child, str):
                    if child not in notes:
                        notes.append(child)
                    continue
                if field != "hotel_query" and key in shared_fields:
                    shared = shared_fields[key]
                    if shared in query and child == query[shared]:
                        continue
                if key == "incident_source" and child == incidents:
                    continue
                result[key] = compact(child, key)
            return result
        if isinstance(value, list):
            if field == "limitations" and all(isinstance(item, str) for item in value):
                return list(dict.fromkeys(item for item in value if not cache_notice.search(item)))
            if field == "hotel_price_retrieved_at" and len(value) > 2 and all(isinstance(item, str) for item in value):
                return [min(value), max(value)]
            return [compact(child) for child in value]
        return value

    result = compact(facts)
    if notes:
        result["quote_notes"] = notes
    return result
