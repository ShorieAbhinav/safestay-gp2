"""Evaluate actual application turns against human labels saved before execution."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import subprocess
import uuid

import config
from assistant import new_conversation, process_message, safe_json
from cache import get_stats
from evidence import verify_model_receipt
from llm import parse_json_object


def utc_now():
    return datetime.now(timezone.utc)


def load_labels(path, *, before=None, source_text=None):
    """Check gold-label structure without rejecting deliberately invalid requests."""
    before = before or utc_now()
    payload = parse_json_object(source_text if source_text is not None else Path(path).read_text(encoding="utf-8-sig"))
    cases = payload.get("cases")
    if not isinstance(cases, list) or len(cases) < config.SUBMISSION_MIN_EVALUATION_REQUESTS:
        raise ValueError(f"Provide at least {config.SUBMISSION_MIN_EVALUATION_REQUESTS} human-labelled cases.")
    seen = set()
    for index, case in enumerate(cases, 1):
        if not isinstance(case, dict):
            raise ValueError(f"Case {index} must be an object.")
        identifier = case.get("case_id")
        if not isinstance(identifier, str) or not identifier.strip() or identifier in seen:
            raise ValueError(f"Case {index} needs a unique case_id.")
        seen.add(identifier)
        if not isinstance(case.get("request"), str) or not case["request"].strip():
            raise ValueError(f"{identifier}: enter the request text.")
        gold = case.get("hand_labelled_request_json")
        if not isinstance(gold, dict) or set(gold) != set(config.REQUEST_FIELDS):
            raise ValueError(f"{identifier}: a person must fill all seven expected JSON fields before testing.")
        for field in ("city", "check_in"):
            if gold[field] is not None and not isinstance(gold[field], str):
                raise ValueError(f"{identifier}: {field} must be a string or null.")
        for field in ("nights", "guests", "month"):
            if gold[field] is not None and type(gold[field]) is not int:
                raise ValueError(f"{identifier}: {field} must be an integer or null.")
        price = gold["max_price_per_night"]
        if price is not None and (type(price) not in (int, float) or not math.isfinite(price)):
            raise ValueError(f"{identifier}: max_price_per_night must be a finite number or null.")
        if not isinstance(gold["preferences"], list) or any(not isinstance(p, str) for p in gold["preferences"]):
            raise ValueError(f"{identifier}: preferences must be a list of strings.")
        if case.get("expected_behavior") not in config.T7_EXPECTED_BEHAVIORS:
            raise ValueError(f"{identifier}: choose answered, follow_up, or declined.")
        if not isinstance(case.get("human_labeler"), str) or not case["human_labeler"].strip():
            raise ValueError(f"{identifier}: record the person who wrote the label.")
        try:
            labelled = datetime.fromisoformat(case["labelled_at"].replace("Z", "+00:00"))
            if labelled.tzinfo is None or labelled > before:
                raise ValueError("Labels must predate execution and include a timezone.")
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise ValueError(f"{identifier}: record a valid label timestamp before this run.") from exc
    return payload


def same_field(expected, actual):
    if type(expected) is bool or type(actual) is bool:
        return type(expected) is type(actual) and expected == actual
    return expected == actual


def score_reply(case, reply):
    raw = reply.get("raw_extraction")
    attempted = bool(reply.get("extraction_metadata")) or raw is not None
    matches = {field: isinstance(raw, dict) and field in raw and same_field(expected, raw[field])
               for field, expected in case["hand_labelled_request_json"].items()} if attempted else None
    expected = case["expected_behavior"]
    actual = reply["status"]
    return {
        "case_id": case["case_id"], "request": case["request"],
        "human_labeler": case["human_labeler"], "labelled_at": case["labelled_at"],
        "expected_json": case["hand_labelled_request_json"], "actual_raw_json": raw,
        "validated_json": reply.get("extracted"), "field_matches": matches,
        "exact_json_match": (set(raw) == set(config.REQUEST_FIELDS) and all(matches.values()))
            if isinstance(raw, dict) else (False if attempted else None),
        "matched_fields": sum(matches.values()) if matches is not None else None,
        "expected_behavior": expected, "actual_status": actual, "actual_intent": reply.get("intent"),
        "behavior_correct": actual == expected,
        "follow_up_or_decline_correct": actual == expected if expected in ("follow_up", "declined") else None,
        "numerical_check_passed": reply.get("numerical_check_passed"),
        "summary_attempts": reply.get("summary_attempts", 0),
        "elapsed_seconds": reply.get("elapsed_seconds"), "api_calls": reply.get("api_calls", 0),
        "model_offline": reply.get("model_offline"), "data_offline": reply.get("data_offline"),
    }


def fraction(values):
    eligible = [value for value in values if value is not None]
    passed = sum(value is True for value in eligible)
    return {"passed": passed, "evaluated": len(eligible),
            "percent": round(100 * passed / len(eligible), 2) if eligible else None}


def metrics(rows):
    field_values = [match for row in rows if row["field_matches"] is not None
                    for match in row["field_matches"].values()]
    times = [row["elapsed_seconds"] for row in rows if row["elapsed_seconds"] is not None]
    return {
        "requests": len(rows), "statuses": dict(Counter(row["actual_status"] for row in rows)),
        "exact_json_match": fraction(row["exact_json_match"] for row in rows),
        "field_accuracy": fraction(field_values),
        "behavior_correct": fraction(row["behavior_correct"] for row in rows),
        "follow_up_or_decline_correct": fraction(row["follow_up_or_decline_correct"] for row in rows),
        "numerical_check_passed": fraction(row["numerical_check_passed"] for row in rows),
        "total_application_seconds": round(sum(times), 4),
        "mean_application_seconds": round(sum(times) / len(times), 4) if times else None,
        "total_api_calls": sum(row["api_calls"] for row in rows),
        "mean_api_calls": round(sum(row["api_calls"] for row in rows) / len(rows), 4) if rows else None,
    }


def save_json(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(safe_json(value), stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")


def write_csv(path, rows):
    with Path(path).open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False, allow_nan=False)
                             if isinstance(value, (dict, list)) else value for key, value in row.items()})


def report_text(result, rows):
    result_metrics = result["metrics"]
    lines = ["# Task 7: actual application evaluation", "",
             f"Started: {result['started_at']}", f"Finished: {result['finished_at']}",
             f"Code commit: {result['git_commit']}", f"Human-label SHA-256: {result['labels_sha256']}", "",
             "Each request starts a new conversation. JSON accuracy compares raw extraction against the human label: "
             "strings and preference lists match exactly; numeric int/float representations compare by value; booleans cannot match numbers.",
             "Requests declined before extraction are excluded from extraction accuracy. Numerical-check accuracy includes only attempted checks. "
             "Service failures remain in request counts and behavior results; see statuses and individual rows.", "",
             f"Data policy: {result['data_policy']}. Hotel limit: {result['hotel_limit']}.", "",
             "| Measure | Passed / evaluated | Percent |", "|---|---:|---:|"]
    for key in ("exact_json_match", "field_accuracy", "behavior_correct",
                "follow_up_or_decline_correct", "numerical_check_passed"):
        value = result_metrics[key]
        percent = str(value["percent"]) + "%" if value["percent"] is not None else "N/A"
        lines.append(f"| {key} | {value['passed']} / {value['evaluated']} | {percent} |")
    lines += ["", f"Requests: {result_metrics['requests']}. Status counts: {json.dumps(result_metrics['statuses'], sort_keys=True)}.",
              f"Mean application latency: {result_metrics['mean_application_seconds']} seconds. "
              f"Total API calls: {result_metrics['total_api_calls']}; mean per request: {result_metrics['mean_api_calls']}.",
              "", "## Observed failures", ""]
    failures = []
    for row in rows:
        issues = []
        if row["exact_json_match"] is False:
            differences = [key for key, value in row["field_matches"].items() if not value]
            issues.append("extraction mismatch: " + (", ".join(differences) or "unexpected JSON schema keys"))
        if not row["behavior_correct"]:
            issues.append(f"expected {row['expected_behavior']}, received {row['actual_status']}")
        if row["numerical_check_passed"] is False:
            issues.append("generated explanation failed numerical grounding; verified tables were retained")
        if row["extraction_receipt_verified"] is False or row["summary_receipt_verified"] is False:
            issues.append("provider receipt could not be verified; inspect the recorded conversation")
        if issues:
            failures.append(f"- {row['case_id']}: " + "; ".join(issues) + ".")
    lines += failures or ["No failures were observed under the recorded labels and run settings."]
    lines += ["", "Full responses, exact supporting data, model receipts and timestamps are in the conversations folder. "
              "The frozen labels preserve the expectations used in this run. These results measure this request set and these cached/live conditions; "
              "they do not guarantee future model or source behavior.", ""]
    return "\n".join(lines)


def run_evaluation(labels_path, destination=None, *, source_cache_only=False, hotel_limit=None):
    started = utc_now()
    labels_path = Path(labels_path)
    source_labels = labels_path.read_bytes()
    payload = load_labels(labels_path, before=started, source_text=source_labels.decode("utf-8-sig"))
    destination = Path(destination) if destination is not None else (
        config.T7_RUNS_DIR / (started.strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid.uuid4().hex[:8]))
    destination.mkdir(parents=True, exist_ok=False)
    conversations = destination / config.T7_CONVERSATIONS_NAME
    conversations.mkdir()
    with (destination / config.T7_LABEL_SNAPSHOT_NAME).open("xb") as stream:
        stream.write(source_labels)
    source_hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in sorted(Path(__file__).resolve().parent.glob("*.py"))}
    commit = subprocess.run(["git", "-C", str(config.ROOT), "rev-parse", "HEAD"],
                            capture_output=True, text=True, check=False)
    manifest = {"started_at": started.isoformat(), "labels_sha256": hashlib.sha256(source_labels).hexdigest(),
                "git_commit": commit.stdout.strip() if commit.returncode == 0 else None,
                "runtime_source_sha256": source_hashes, "model_policy": "live model or exact-request cache",
                "data_policy": "exact-request source cache only" if source_cache_only else "live sources or exact-request cache",
                "hotel_limit": hotel_limit or config.HOTEL_DEFAULT_LIMIT,
                "request_count": len(payload["cases"])}
    save_json(destination / config.T7_MANIFEST_NAME, manifest)
    rows = []
    for index, case in enumerate(payload["cases"], 1):
        print(f"{index}/{len(payload['cases'])}: {case['case_id']}", flush=True)
        state = new_conversation(scope="task7_actual_evaluation")
        state["task7_case_id"] = case["case_id"]
        state["task7_labels_sha256"] = manifest["labels_sha256"]
        initial = get_stats()
        reply = process_message(state, case["request"], persist=False, offline=False,
                                data_offline=source_cache_only, hotel_limit=hotel_limit)
        save_json(conversations / f"{index:03d}-{state['id']}.json", state)
        row = score_reply(case, reply)
        after = get_stats()
        row.update(conversation_id=state["id"], executed_at=reply["created_at"],
                   cache_hits=after.get("cache_hits", 0) - initial.get("cache_hits", 0),
                   stale_fallbacks=after.get("stale_fallbacks", 0) - initial.get("stale_fallbacks", 0))
        for phase in ("extraction", "summary"):
            metadata = reply.get(phase + "_metadata", {})
            if metadata:
                valid, reason = verify_model_receipt(metadata, content=reply["content"]
                                                     if phase == "summary" and reply["status"] == "answered" else None)
            else:
                valid, reason = None, "No model receipt for this phase."
            row[phase + "_receipt_verified"] = valid
            row[phase + "_receipt_note"] = reason
        rows.append(row)
        save_json(destination / f"{index:03d}-result.json", row)
        print(f"  {row['actual_status']}; {row['elapsed_seconds']}s; {row['api_calls']} API calls", flush=True)
    manifest.update(finished_at=utc_now().isoformat(), metrics=metrics(rows))
    save_json(destination / config.T7_METRICS_NAME, manifest)
    write_csv(destination / config.T7_EVALUATION_FILE.name, rows)
    with (destination / config.T7_REPORT_NAME).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(report_text(manifest, rows))
    print(f"Results: {destination}", flush=True)
    return manifest, rows, destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, required=True, help="Completed human-label JSON, saved before this run.")
    parser.add_argument("--env-file", type=Path, help="Load a local environment file without printing or copying keys.")
    parser.add_argument("--output-dir", type=Path, help="New directory for this run; existing directories are never overwritten.")
    parser.add_argument("--validate-only", action="store_true", help="Check human labels without executing requests.")
    parser.add_argument("--source-cache-only", action="store_true", help="Use only matching cached source data; model calls remain enabled.")
    parser.add_argument("--hotel-limit", type=int, default=config.HOTEL_DEFAULT_LIMIT)
    args = parser.parse_args(argv)
    try:
        if args.hotel_limit < 1:
            raise ValueError("Hotel limit must be positive.")
        payload = load_labels(args.labels)
        if args.validate_only:
            print(f"Validated {len(payload['cases'])} labelled requests; no model or source requests executed.")
            return 0
        if args.env_file:
            from dotenv import load_dotenv
            if not args.env_file.is_file():
                raise ValueError("The supplied environment file does not exist.")
            load_dotenv(args.env_file, override=False)
        run_evaluation(args.labels, args.output_dir, source_cache_only=args.source_cache_only,
                       hotel_limit=args.hotel_limit)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
