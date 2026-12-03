"""Sarah-only readiness: code/data, actual model evidence, and manual review.

This does not assess Abhinav's Tasks 3/7 or claim the whole team can submit.
Provider labels and a 'passed' JSON flag cannot substitute for cache receipts.
"""
from __future__ import annotations

import argparse
import calendar
import json
from pathlib import Path
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

import config
from assistant import grounding_evidence, validate_request
from evidence import content_hash, verify_conversation, verify_task8_grounding
from numcheck import numbers_ok
from submission_check import check_submission


def _path(root, configured):
    return root / Path(configured).relative_to(config.ROOT)


def _read_json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(",", ":"))


def _months(directory, pattern):
    prefix, suffix = pattern.split("{month}")
    names = {name.lower(): number for number, name in enumerate(calendar.month_name) if name}
    found = {}
    for path in directory.glob(pattern.format(month="*")):
        token = path.name[len(prefix):-len(suffix)] if suffix else path.name[len(prefix):]
        month = names.get(token.lower())
        if month is None and token.isdigit() and int(token) in config.MONTHS:
            month = int(token)
        if month is not None and path.is_file() and path.stat().st_size:
            found[month] = path
    return found


def _task8_data_problem(attractions_path, neighbourhoods_path, month):
    try:
        attractions = pd.read_csv(attractions_path)
        neighbourhoods = pd.read_csv(neighbourhoods_path)
        required = {"osm_id", "attraction", "lat", "lon", "neighbourhood", "month", "month_avg",
                    "has_wikipedia_or_wikidata", "hotels_within_1km", "cheapest_nearby_hotel",
                    "cheapest_nearby_nightly", "retrieved_at", "score", "rank"}
        if required - set(attractions):
            return "Attraction columns are missing: " + ", ".join(sorted(required - set(attractions)))
        required_areas = {"neighbourhood", "month", "attraction_count", "month_avg",
                          "hotels_within_budget", "median_nightly", "score", "rank"}
        if required_areas - set(neighbourhoods):
            return "Neighbourhood context columns are missing."
        valid_coordinates = (pd.to_numeric(attractions.lat, errors="coerce").between(-90, 90)
                             & pd.to_numeric(attractions.lon, errors="coerce").between(-180, 180))
        names = attractions.attraction.fillna("").astype(str).str.strip().ne("")
        areas = attractions.neighbourhood.fillna("").astype(str).str.strip().ne("")
        if attractions.osm_id.nunique() < config.ATTRACTION_MIN_COUNT or not (valid_coordinates & names & areas).all():
            return "Requires at least thirty named, located attractions with valid neighbourhoods."
        for table in (attractions, neighbourhoods):
            if not pd.to_numeric(table["month"], errors="coerce").eq(month).all():
                return "A table's month does not match its filename."
        if pd.to_datetime(attractions["retrieved_at"], errors="coerce", utc=True).isna().any():
            return "Attraction retrieval timestamps are missing or invalid."
        for table, minimum in ((attractions, config.TOP_ATTRACTIONS), (neighbourhoods, config.TOP_NEIGHBOURHOODS)):
            ranked = pd.to_numeric(table["rank"], errors="coerce")
            if not set(range(1, minimum + 1)).issubset(set(ranked.dropna())):
                return "Required top-place/top-neighbourhood ranked results are incomplete."
        return None
    except (OSError, ValueError, KeyError, TypeError, pd.errors.ParserError) as exc:
        return "Could not read Task 8 data: " + type(exc).__name__


def _conversation_problem(conversation, scenario, query, root):
    verdict = verify_conversation(conversation, root=root,
        expected_statuses=scenario["statuses"], expected_intents=scenario["intents"])
    issues = list(verdict["issues"])
    if conversation.get("acceptance_scenario") != scenario["name"]:
        issues.append("The session is not labelled for the selected acceptance scenario.")
    messages = conversation.get("messages", [])
    messages = messages if isinstance(messages, list) else []
    try:
        expected_messages = [template.format(**query) for template in scenario["messages"]]
        actual_messages = [message.get("content") for message in messages
                           if isinstance(message, dict) and message.get("role") == "user"]
        if actual_messages != expected_messages:
            issues.append("The selected session does not contain the configured scenario requests.")
        started = datetime.fromisoformat(conversation["started_at"].replace("Z", "+00:00"))
        if started.tzinfo is None:
            raise ValueError("Missing timezone")
        run_day = started.astimezone(ZoneInfo(config.APP_TIMEZONE)).date()
    except (ValueError, KeyError, TypeError, AttributeError):
        issues.append("Session date or acceptance query is invalid.")
        run_day = None
    for index, reply in enumerate((m for m in messages if isinstance(m, dict) and m.get("role") == "assistant"), 1):
        if reply.get("status") == "declined":
            continue
        if run_day is not None:
            try:
                validate_request(reply.get("extracted"), today=run_day)
            except (ValueError, TypeError):
                issues.append(f"Turn {index} has invalid request field types, dates or ranges.")
        if reply.get("status") == "answered":
            try:
                stable = grounding_evidence(reply["facts"])
                if _canonical(stable) != _canonical(reply.get("grounding_evidence")):
                    issues.append(f"Turn {index} grounding data does not match its displayed facts.")
                text = _canonical(stable)
                if reply.get("grounding_evidence_sha256") != content_hash(text):
                    issues.append(f"Turn {index} has an invalid grounding-data hash.")
                if not numbers_ok(reply["content"], text)[0]:
                    issues.append(f"Turn {index} independently fails the numerical check.")
            except (ValueError, KeyError, TypeError):
                issues.append(f"Turn {index} grounding evidence is unreadable.")
    return issues


def check_sarah(root=config.ROOT):
    root = Path(root).resolve()
    outputs = _path(root, config.OUTPUTS)
    checks = []
    def add(name, category, status, detail):
        checks.append({"check": name, "category": category, "status": status, "detail": detail})

    missing = [name for name in config.SARAH_REQUIRED_FILES
               if not (root / name).is_file() or not (root / name).stat().st_size]
    add("Sarah source and documentation", "implementation", "missing" if missing else "pass",
        "Missing: " + ", ".join(missing) if missing else "Required local app, source modules, setup and report sections are present.")
    selected = {config.T4_HOTELS_FILE.name, config.T4_NEARBY_FILE.name,
                "Task 4 hotel coverage", "Task 4 price evidence", "Task 4 two nearby examples",
                "API response cache", "Empty example credentials", "Processed data contract",
                "Processed data / temperature input", "Processed data / Task 6 verification"}
    try:
        shared = check_submission(root)
        for item in shared["checks"]:
            if item["check"] in selected:
                add(item["check"], "implementation", item["status"], item["detail"])
    except Exception as exc:
        add("Shared source-data checks", "implementation", "failed", "Could not inspect shared inputs: " + type(exc).__name__)

    attractions = _months(outputs, config.T8_ATTRACTIONS_PATTERN)
    neighbourhoods = _months(outputs, config.T8_NEIGHBOURHOODS_PATTERN)
    summaries = _months(outputs, config.T8_SUMMARY_PATTERN)
    provenances = _months(outputs, config.T8_PROVENANCE_PATTERN)
    data_months = sorted(set(attractions) & set(neighbourhoods) & set(summaries))
    valid_data = []
    for month in data_months:
        problem = _task8_data_problem(attractions[month], neighbourhoods[month], month)
        add(f"Task 8 {calendar.month_name[month]} data", "implementation", "failed" if problem else "pass",
            problem or "Named attractions, incident/hotel context and required ranked lists are present.")
        if problem is None:
            valid_data.append(month)
    add("Task 8 two monthly data sets", "implementation", "pass" if len(valid_data) >= 2 else "missing",
        f"{len(valid_data)} complete valid month(s); two are required.")
    grounded_months = []
    for month in valid_data:
        provenance = provenances.get(month, outputs / config.T8_PROVENANCE_PATTERN.format(month=calendar.month_name[month].lower()))
        valid, explanation = verify_task8_grounding(provenance, summaries[month],
            [attractions[month], neighbourhoods[month]], month, root=root)
        add(f"Task 8 {calendar.month_name[month]} model evidence", "live_evidence", "pass" if valid else "failed", explanation)
        if valid:
            grounded_months.append(month)
    add("Task 8 two grounded summaries", "live_evidence", "pass" if len(grounded_months) >= 2 else "missing",
        f"{len(grounded_months)} month(s) have complete verified model evidence; two are required.")

    acceptance = _read_json(_path(root, config.T5_ACCEPTANCE_FILE))
    selected_ids, accepted_ids, log_contents = [], [], {}
    if acceptance is None:
        add("Task 5 acceptance manifest", "live_evidence", "missing", "Run the actual acceptance conversations; test fixtures and transcripts alone do not establish completion.")
    else:
        outcomes = acceptance.get("scenarios", [])
        by_name = {item.get("scenario"): item for item in outcomes if isinstance(item, dict)} if isinstance(outcomes, list) else {}
        for scenario in config.T5_ACCEPTANCE_SCENARIOS:
            item = by_name.get(scenario["name"], {})
            identifier = item.get("conversation_id")
            if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", identifier):
                add("Task 5 " + scenario["name"], "live_evidence", "missing", "No selected application conversation ID.")
                continue
            selected_ids.append(identifier)
            conversation = _read_json(_path(root, config.APP_CHAT_LOG_DIR) / (identifier + ".json"))
            if conversation is None or conversation.get("id") != identifier:
                add("Task 5 " + scenario["name"], "live_evidence", "missing", "The selected full conversation log is missing or has a different ID.")
                continue
            issues = _conversation_problem(conversation, scenario, acceptance.get("query", {}), root)
            add("Task 5 " + scenario["name"], "live_evidence", "failed" if issues else "pass",
                "; ".join(issues) if issues else "Expected complete turns, typed JSON, task routing, model receipts and numerical evidence reverified.")
            if not issues:
                accepted_ids.append(identifier)
                log_contents[identifier] = conversation
        if len(set(selected_ids)) != len(selected_ids):
            add("Task 5 distinct selected sessions", "live_evidence", "failed", "One session was reused for different acceptance scenarios.")
    all_scenarios = len(accepted_ids) == len(config.T5_ACCEPTANCE_SCENARIOS)
    add("Task 5 complete conversations", "live_evidence", "pass" if all_scenarios and len(set(accepted_ids)) >= config.SUBMISSION_MIN_CONVERSATIONS else "missing",
        f"{len(set(accepted_ids))} accepted selected conversations; at least five plus all configured follow-up/nearby/missing-month/decline scenarios must pass.")
    transcript_path = _path(root, config.T5_TRANSCRIPTS_FILE)
    try:
        transcript = transcript_path.read_text(encoding="utf-8")
        transcript_ids = re.findall(r"^##\s+Conversation\s+\d+:\s*(\S+)\s*$", transcript, re.MULTILINE)
        matches = (all_scenarios and len(transcript_ids) == len(accepted_ids)
                   and set(transcript_ids) == set(accepted_ids)
                   and all(isinstance(message.get("content"), str) and message["content"] in transcript
                           for log in log_contents.values() for message in log["messages"]))
        add("Task 5 complete exported transcript", "live_evidence", "pass" if matches else "failed",
            "Export includes the same accepted session IDs and every message." if matches else "Export does not match the selected verified sessions or omits conversation content.")
    except OSError:
        add("Task 5 complete exported transcript", "live_evidence", "missing", "The actual application transcript has not been exported.")

    contribution = _path(root, config.SARAH_REPORT_FILE)
    add("Sarah report contribution", "manual", "pass" if contribution.is_file() and contribution.stat().st_size else "review",
        "Independent Sarah report contribution is present; the group report and its page requirement are assessed separately."
        if contribution.is_file() and contribution.stat().st_size else "Editable Sarah report sections are included; build/review the independent contribution before merging into the group report.")
    ai_dir = _path(root, config.AI_TRANSCRIPTS_DIR)
    sarah_pdfs = [path for path in ai_dir.glob("*.pdf") if re.fullmatch(r"Sarah[^/]*-.+-\d+\.pdf", path.name, re.I) and path.stat().st_size]
    add("Sarah complete development-AI transcripts", "manual", "review",
        f"{len(sarah_pdfs)} Sarah-named PDF(s) found. Verify every complete unedited chat, long code blocks and the AI-use appendix; file presence cannot prove completeness.")
    add("Map and laptop demo review", "manual", "review", "Open the submitted app on the demo laptop; inspect both marker colours, source/price-age captions and OSM attribution, then rehearse live/cache and unseen requests.")
    add("Sarah personal code and results review", "manual", "review", "Sarah must understand and explain the submitted code, scoring, limitations and results; automated checks cannot establish understanding or attendance.")
    blockers = [item for item in checks if item["category"] != "manual" and item["status"] in {"missing", "failed"}]
    implementation = not any(item["category"] == "implementation" for item in blockers)
    live = not any(item["category"] == "live_evidence" for item in blockers)
    return {"checked_at": datetime.now(timezone.utc).isoformat(),
            "scope": "Sarah's Tasks 4, 5 and 8 implementation/data and actual model evidence. Partner Tasks 3/7 and full team submission are not assessed.",
            "implementation_checks_passed": implementation, "live_evidence_checks_passed": live,
            "automated_checks_passed": implementation and live,
            "blockers": blockers, "manual_review": [item for item in checks if item["category"] == "manual" and item["status"] == "review"],
            "checks": checks, "team_submission_ready": False,
            "team_submission_scope": "Not assessed; use the separate group submission checker and manual review."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=config.ROOT)
    args = parser.parse_args()
    result = check_sarah(args.root)
    destination = _path(args.root, config.SARAH_CHECK_FILE)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    for item in result["checks"]:
        print(f"[{item['category']} / {item['status']}] {item['check']}: {item['detail']}")
    print(f"Sarah implementation/data passed: {result['implementation_checks_passed']}; actual model evidence passed: {result['live_evidence_checks_passed']}.")
    print("Whole-team submission is not assessed. Manual review remains separate.")
    raise SystemExit(0 if result["automated_checks_passed"] else 1)


if __name__ == "__main__":
    main()
