"""Task 7: run hand-labelled requests through the assistant and score them.

Usage (from the repository root):
    python src/t7_run.py                      full run -> outputs/t7_evaluation.csv, outputs/t7_summary.txt
    python src/t7_run.py --ids T7-14,T7-05    subset (dry run) -> *_dryrun files, official outputs untouched
    python src/t7_run.py --limit 2            first N requests (dry run)
"""
import argparse
import csv
import json
import statistics
import time

import config
from assistant import new_conversation, process_message
from cache import get_stats

LABELS_FILE = config.ROOT / "data" / "t7_labelled_requests.json"
EVALUATION_FILE = config.OUTPUTS / "t7_evaluation.csv"
SUMMARY_FILE = config.OUTPUTS / "t7_summary.txt"
REPLIES_FILE = config.OUTPUTS / "t7_replies.json"
DRY_RUN_SUFFIX = "_dryrun"
HOTEL_LIMIT = config.HOTEL_DEMO_LIMIT
PAUSE_AFTER_LIVE_CALLS_SECONDS = 2.0
SCALAR_FIELDS = ("city", "check_in", "nights", "guests", "max_price_per_night", "month")
CSV_COLUMNS = (["id", "category", "label_status", "message", "expected_status", "actual_status",
                "status_match", "intent", "fields_source", "fields_compared", "fields_matched"]
               + [f"{field}_match" for field in config.REQUEST_FIELDS]
               + ["field_mismatches", "numcheck_passed", "seconds", "live_api_calls",
                  "cached_calls", "error"])


def field_matches(field, expected, actual):
    if field == "preferences":
        actual = actual or []
        if not expected:
            return not actual
        joined = " | ".join(actual).casefold()
        return all(term.casefold() in joined for term in expected)
    if expected is None or actual is None:
        return expected is None and actual is None
    if field == "city":
        return str(expected).casefold() == str(actual).casefold()
    if field == "max_price_per_night":
        try:
            return abs(float(expected) - float(actual)) < 0.01
        except (TypeError, ValueError):
            return False
    return expected == actual


def run_one(item):
    """Send the context turns, then the scored message, in one fresh conversation."""
    state = new_conversation(scope="t7_evaluation")
    stats_before = get_stats()
    started = time.perf_counter()
    reply = None
    for text in [*item.get("context", []), item["message"]]:
        reply = process_message(state, text, persist=False, hotel_limit=HOTEL_LIMIT)
    seconds = time.perf_counter() - started
    stats_after = get_stats()
    live = stats_after["api_calls"] - stats_before["api_calls"]
    cached = stats_after["cache_hits"] - stats_before["cache_hits"]
    return reply, seconds, live, cached


def score(item, reply, seconds, live, cached):
    expected = item["expected_fields"]
    row = {"id": item["id"], "category": item.get("category", ""),
           "label_status": item.get("label_status", ""), "message": item["message"],
           "expected_status": item["expected_status"], "actual_status": reply["status"],
           "status_match": reply["status"] == item["expected_status"],
           "intent": reply.get("intent"), "numcheck_passed": reply.get("numerical_check_passed"),
           "seconds": round(seconds, 2), "live_api_calls": live, "cached_calls": cached, "error": ""}
    actual, source = reply.get("extracted"), "validated"
    if actual is None:
        actual, source = reply.get("raw_extraction"), "raw"
    mismatches = []
    if isinstance(actual, dict):
        for field in config.REQUEST_FIELDS:
            ok = field_matches(field, expected.get(field), actual.get(field))
            row[f"{field}_match"] = ok
            if not ok:
                mismatches.append(f"{field}: expected {expected.get(field)!r}, got {actual.get(field)!r}")
        row["fields_compared"] = len(config.REQUEST_FIELDS)
        row["fields_matched"] = len(config.REQUEST_FIELDS) - len(mismatches)
    else:
        source = "none"
        for field in config.REQUEST_FIELDS:
            row[f"{field}_match"] = ""
        row["fields_compared"], row["fields_matched"] = 0, 0
    row["fields_source"] = source
    row["field_mismatches"] = "; ".join(mismatches)
    return row


def error_row(item, exc, seconds):
    row = {column: "" for column in CSV_COLUMNS}
    row.update({"id": item["id"], "category": item.get("category", ""),
                "label_status": item.get("label_status", ""), "message": item["message"],
                "expected_status": item["expected_status"], "actual_status": "error",
                "status_match": False, "fields_source": "none", "fields_compared": 0,
                "fields_matched": 0, "seconds": round(seconds, 2),
                "error": f"{type(exc).__name__}: {exc}"})
    return row


def rate(rows, predicate=lambda row: True):
    chosen = [row for row in rows if predicate(row)]
    if not chosen:
        return "n/a (0 requests)"
    hits = sum(1 for row in chosen if row["status_match"])
    return f"{hits}/{len(chosen)} = {hits / len(chosen):.1%}"


def failure_reasons(row):
    reasons = []
    if row["error"]:
        reasons.append(row["error"])
    elif not row["status_match"]:
        reasons.append(f"status expected {row['expected_status']}, got {row['actual_status']}")
    if row["field_mismatches"]:
        reasons.append(row["field_mismatches"])
    if row["numcheck_passed"] is False:
        reasons.append("number check failed")
    return reasons


def summarise(rows, verified_by):
    compared = sum(row["fields_compared"] for row in rows)
    matched = sum(row["fields_matched"] for row in rows)
    checked = [row for row in rows if row["numcheck_passed"] in (True, False)]
    passed = sum(1 for row in checked if row["numcheck_passed"] is True)
    times = [row["seconds"] for row in rows]
    drafts = sum(1 for row in rows if row["label_status"] != "VERIFIED")
    unavailable = sum(1 for row in rows if row["actual_status"] == "service_unavailable")
    lines = [
        "Task 7 evaluation summary",
        f"Labels verified by: {verified_by or 'NOT VERIFIED (draft labels)'}",
        f"Requests evaluated: {len(rows)}",
        f"Labels not yet marked VERIFIED: {drafts}",
        "",
        f"Field match rate: {matched}/{compared} = {matched / compared:.1%}" if compared
        else "Field match rate: n/a (no extractions)",
        f"Status accuracy (all): {rate(rows)}",
        f"Answered accuracy: {rate(rows, lambda r: r['expected_status'] == 'answered')}",
        f"Follow-up accuracy: {rate(rows, lambda r: r['expected_status'] == 'follow_up')}",
        f"Decline accuracy: {rate(rows, lambda r: r['expected_status'] == 'declined')}",
        f"Number-check pass rate: {passed}/{len(checked)} = {passed / len(checked):.1%}" if checked
        else "Number-check pass rate: n/a (no generated answers were checked)",
        f"Median seconds per request: {statistics.median(times):.2f}" if times else "Median seconds: n/a",
        f"Total live API calls (all services): {sum(row['live_api_calls'] or 0 for row in rows)}",
        f"Total cached calls (all services): {sum(row['cached_calls'] or 0 for row in rows)}",
        f"Service unavailable replies (often a rate limit; rerun to retry): {unavailable}",
        "",
        "Failures:",
    ]
    failures = [(row["id"], failure_reasons(row)) for row in rows]
    failures = [(identifier, reasons) for identifier, reasons in failures if reasons]
    lines += [f"- {identifier}: {' | '.join(reasons)}" for identifier, reasons in failures] or ["- none"]
    return "\n".join(lines) + "\n"


def with_suffix(path, dry_run):
    return path.with_name(path.stem + DRY_RUN_SUFFIX + path.suffix) if dry_run else path


def main():
    parser = argparse.ArgumentParser(description="Task 7 assistant evaluation")
    parser.add_argument("--ids", help="comma-separated request ids to run (dry run)")
    parser.add_argument("--limit", type=int, help="run only the first N requests (dry run)")
    args = parser.parse_args()

    labels = json.loads(LABELS_FILE.read_text(encoding="utf-8"))
    items = labels["requests"]
    if args.ids:
        wanted = [identifier.strip() for identifier in args.ids.split(",")]
        items = [item for item in items if item["id"] in wanted]
    if args.limit:
        items = items[:args.limit]
    dry_run = bool(args.ids or args.limit)

    rows, replies = [], []
    for number, item in enumerate(items, 1):
        started = time.perf_counter()
        try:
            reply, seconds, live, cached = run_one(item)
            row = score(item, reply, seconds, live, cached)
            replies.append({"id": item["id"], "status": reply["status"], "intent": reply.get("intent"),
                            "answer": reply["content"], "extracted": reply.get("extracted"),
                            "raw_extraction": reply.get("raw_extraction"),
                            "numerical_check_passed": reply.get("numerical_check_passed")})
        except Exception as exc:
            row = error_row(item, exc, time.perf_counter() - started)
            live = 0
        rows.append(row)
        print(f"[{number}/{len(items)}] {row['id']}: expected {row['expected_status']}, "
              f"got {row['actual_status']}, fields {row['fields_matched']}/{row['fields_compared']}, "
              f"live calls {row['live_api_calls']}, {row['seconds']}s", flush=True)
        if live and number < len(items):
            time.sleep(PAUSE_AFTER_LIVE_CALLS_SECONDS)

    config.OUTPUTS.mkdir(parents=True, exist_ok=True)
    with open(with_suffix(EVALUATION_FILE, dry_run), "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    with_suffix(REPLIES_FILE, dry_run).write_text(json.dumps(replies, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = summarise(rows, labels.get("verified_by"))
    with_suffix(SUMMARY_FILE, dry_run).write_text(summary, encoding="utf-8")
    print()
    print(summary)


if __name__ == "__main__":
    main()
