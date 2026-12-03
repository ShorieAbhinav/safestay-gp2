"""Synthetic checker fixtures live only in pytest temporary directories.

They test receipt/file consistency, not real executions or submission outputs.
"""
import calendar
import hashlib
import json

import pandas as pd
import pytest

import config
from assistant import export_transcripts
from evidence import content_hash
import sarah_check


STAMP = "2026-12-02T12:00:00+00:00"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def check_named(result, name):
    return next(row for row in result["checks"] if row["check"] == name)


def shared_checks_stub(root):
    # The reused group checks have their own behavioral suite. Partner evidence
    # is intentionally absent to prove it cannot fail Sarah's scope.
    return {"checks": [{"check": name, "status": "pass", "detail": "Isolated shared-check fixture"}
        for name in (config.T4_HOTELS_FILE.name, config.T4_NEARBY_FILE.name,
                     "Task 4 hotel coverage", "Task 4 price evidence", "Task 4 two nearby examples",
                     "API response cache", "Empty example credentials", "Processed data contract")]
        + [{"check": "t3_llm_answers.json", "status": "missing", "detail": "Partner output missing"},
           {"check": "t7_evaluation.csv", "status": "missing", "detail": "Partner output missing"}]}


def source_files(root):
    for name in config.SARAH_REQUIRED_FILES:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("GROQ_API_KEY=\n" if name == ".env.example" else "Synthetic test source/document fixture.\n")


def task8_files(root, month):
    output = root / config.OUTPUTS.relative_to(config.ROOT)
    output.mkdir(exist_ok=True)
    token = calendar.month_name[month].lower()
    attraction_path = output / config.T8_ATTRACTIONS_PATTERN.format(month=token)
    area_path = output / config.T8_NEIGHBOURHOODS_PATTERN.format(month=token)
    summary_path = output / config.T8_SUMMARY_PATTERN.format(month=token)
    provenance_path = output / config.T8_PROVENANCE_PATTERN.format(month=token)
    pd.DataFrame([{"osm_id": f"node/{index}", "attraction": f"Fixture attraction {index}",
        "lat": 41.8, "lon": -87.6, "neighbourhood": f"AREA {index % 5}", "month": month,
        "month_avg": 100, "has_wikipedia_or_wikidata": False, "hotels_within_1km": 3,
        "cheapest_nearby_hotel": "Fixture hotel", "cheapest_nearby_nightly": 100,
        "retrieved_at": STAMP, "score": 1 / (index + 1), "rank": index + 1}
        for index in range(config.ATTRACTION_MIN_COUNT)]).to_csv(attraction_path, index=False)
    pd.DataFrame([{"neighbourhood": f"AREA {index}", "month": month,
        "attraction_count": 6, "month_avg": 100, "hotels_within_budget": 3,
        "median_nightly": 100, "score": 1 / (index + 1), "rank": index + 1}
        for index in range(config.TOP_NEIGHBOURHOODS)]).to_csv(area_path, index=False)
    summary_path.write_text("# Test-only Task 8 data fallback\nNo model summary was generated.\n")
    write_json(provenance_path, {"month": month, "grounding": {"status": "fallback"}})
    return attraction_path, area_path, summary_path, provenance_path


def receipt(root, identifier, text):
    digest = content_hash("synthetic-request-" + identifier)
    metadata = {"provider": config.MAIN_PROVIDER, "model": config.MAIN_MODEL,
        "response_model": config.MAIN_MODEL, "status": "succeeded", "request_digest": digest,
        "request_sha256": content_hash("synthetic-provider-body-" + identifier),
        "response_sha256": content_hash(text), "retrieved_at": STAMP,
        "from_cache": True, "stale": False, "age_seconds": 0, "call_id": digest[:32]}
    directory = root / config.CACHE_DIR.relative_to(config.ROOT) / config.CACHE_RESPONSE_SUBDIR / config.MAIN_PROVIDER
    write_json(directory / (identifier + ".json"), {"source": config.MAIN_PROVIDER,
        "request_digest": digest, "retrieved_at": STAMP, "status_code": 200,
        "response": {"choices": [{"message": {"content": text}}]}})
    return metadata


def task8_receipt(root, month):
    attraction_path, area_path, summary_path, provenance_path = task8_files(root, month)
    data = json.dumps({"month": month, "count": 30})
    summary = "There are 30 attractions."
    summary_path.write_text("# Synthetic unit-test summary\n\n" + summary + "\n")
    metadata = receipt(root, f"t8-{month}", summary)
    write_json(provenance_path, {"month": month, "grounding": {
        "status": "passed", "numbers_ok": True, "number_check_performed": True,
        "metadata_verified": True, "data_text": data, "data_sha256": content_hash(data),
        "summary_text": summary, "summary_sha256": content_hash(summary),
        "summary_file_sha256": file_hash(summary_path), "model_metadata": metadata,
        "table_sha256": {path.name: file_hash(path) for path in (attraction_path, area_path)}}})


def acceptance_receipts(root):
    query = {"check_in": "2027-03-12", "month_name": "March", "nights": 2,
             "guests": 2, "budget": 350}
    outcomes = []
    logs = root / config.APP_CHAT_LOG_DIR.relative_to(config.ROOT)
    for index, scenario in enumerate(config.T5_ACCEPTANCE_SCENARIOS):
        identifier = f"unit-scenario-{index}"
        conversation = {"id": identifier, "scope": "live_application", "started_at": STAMP,
                        "acceptance_scenario": scenario["name"], "messages": []}
        for turn, (template, status, intent) in enumerate(zip(scenario["messages"], scenario["statuses"], scenario["intents"])):
            user_text = template.format(**query)
            conversation["messages"].append({"role": "user", "content": user_text})
            extracted = {"city": "Chicago", "check_in": None, "nights": None, "guests": None,
                         "max_price_per_night": None, "month": None, "preferences": []}
            if status == "answered":
                extracted["month"] = 3 if intent != "best_months" else None
                if intent in ("hotels", "nearby"):
                    extracted.update(check_in=query["check_in"], nights=2, guests=2, max_price_per_night=350)
                elif intent == "neighbourhoods":
                    extracted.update(max_price_per_night=350, preferences=["museums"])
            elif intent == "neighbourhoods":
                extracted.update(max_price_per_night=350, preferences=["museums"])
            reply = {"role": "assistant", "status": status, "intent": intent,
                     "content": "Please provide the missing fields." if status == "follow_up" else
                                "This assistant covers Chicago only." if status == "declined" else "There are 30 records.",
                     "extracted": extracted}
            if status != "declined":
                reply["extraction_metadata"] = receipt(root, f"extract-{index}-{turn}", json.dumps(extracted))
            if status == "answered":
                reply.update(facts={"count": 30}, grounding_evidence={"count": 30},
                    grounding_evidence_sha256=content_hash(canonical({"count": 30})), numerical_check_passed=True)
                reply["summary_metadata"] = receipt(root, f"answer-{index}-{turn}", reply["content"])
            conversation["messages"].append(reply)
        write_json(logs / (identifier + ".json"), conversation)
        outcomes.append({"scenario": scenario["name"], "conversation_id": identifier, "passed": True})
    write_json(root / config.T5_ACCEPTANCE_FILE.relative_to(config.ROOT),
               {"passed": True, "query": query, "scenarios": outcomes, "transcripts_written": True})
    export_transcripts(log_dir=logs, destination=root / config.T5_TRANSCRIPTS_FILE.relative_to(config.ROOT),
                       conversation_ids=[item["conversation_id"] for item in outcomes])
    return outcomes


@pytest.fixture
def implemented_project(tmp_path, monkeypatch):
    source_files(tmp_path)
    for month in (3, 7):
        task8_files(tmp_path, month)
    monkeypatch.setattr(sarah_check, "check_submission", shared_checks_stub)
    return tmp_path


@pytest.fixture
def complete_project(implemented_project):
    for month in (3, 7):
        task8_receipt(implemented_project, month)
    acceptance_receipts(implemented_project)
    return implemented_project


def test_empty_sarah_project_reports_missing_without_claiming_team_readiness(tmp_path):
    result = sarah_check.check_sarah(tmp_path)
    assert not result["implementation_checks_passed"]
    assert not result["live_evidence_checks_passed"]
    assert result["team_submission_ready"] is False
    assert result["manual_review"]


def test_implemented_data_is_separate_from_missing_model_and_partner_evidence(implemented_project):
    result = sarah_check.check_sarah(implemented_project)
    assert result["implementation_checks_passed"] is True
    assert result["live_evidence_checks_passed"] is False
    assert all(row["category"] == "live_evidence" for row in result["blockers"])
    assert not any("t3_" in row["check"] or "t7_" in row["check"] for row in result["checks"])
    assert check_named(result, "Task 8 March model evidence")["status"] == "failed"


def test_consistent_temp_receipts_pass_automation_but_manual_and_team_are_separate(complete_project):
    result = sarah_check.check_sarah(complete_project)
    assert result["implementation_checks_passed"] and result["live_evidence_checks_passed"]
    assert result["automated_checks_passed"] and not result["blockers"]
    assert len(result["manual_review"]) >= 3
    assert result["team_submission_ready"] is False


def test_passed_labels_without_actual_cache_records_do_not_pass(complete_project):
    directory = complete_project / config.CACHE_DIR.relative_to(config.ROOT) / config.CACHE_RESPONSE_SUBDIR
    for path in directory.rglob("*.json"):
        path.unlink()
    result = sarah_check.check_sarah(complete_project)
    assert result["live_evidence_checks_passed"] is False
    assert "No matching successful provider response" in check_named(result, "Task 8 March model evidence")["detail"]
    assert check_named(result, "Task 5 monthly_outlook")["status"] == "failed"


def test_modified_task8_table_invalidates_summary_receipt(complete_project):
    path = complete_project / "outputs" / config.T8_ATTRACTIONS_PATTERN.format(month="march")
    frame = pd.read_csv(path)
    frame.loc[0, "month_avg"] = 999
    frame.to_csv(path, index=False)
    result = sarah_check.check_sarah(complete_project)
    assert result["implementation_checks_passed"] is True
    assert "tables changed" in check_named(result, "Task 8 March model evidence")["detail"]
    assert not result["live_evidence_checks_passed"]


def test_invalid_typed_fields_cannot_pass_selected_conversation(complete_project):
    path = complete_project / config.APP_CHAT_LOG_DIR.relative_to(config.ROOT) / "unit-scenario-0.json"
    log = json.loads(path.read_text())
    log["messages"][1]["extracted"]["guests"] = True
    write_json(path, log)
    result = sarah_check.check_sarah(complete_project)
    assert "invalid request field types" in check_named(result, "Task 5 monthly_outlook")["detail"]


def test_transcript_must_contain_selected_verified_ids(complete_project):
    path = complete_project / config.T5_TRANSCRIPTS_FILE.relative_to(config.ROOT)
    path.write_text(path.read_text().replace("unit-scenario-0", "wrong-session"))
    result = sarah_check.check_sarah(complete_project)
    assert check_named(result, "Task 5 complete exported transcript")["status"] == "failed"


def test_wrong_follow_up_status_cannot_pass_manifest_true_flag(complete_project):
    path = complete_project / config.APP_CHAT_LOG_DIR.relative_to(config.ROOT) / "unit-scenario-1.json"
    log = json.loads(path.read_text())
    log["messages"][1]["status"] = "declined"
    write_json(path, log)
    result = sarah_check.check_sarah(complete_project)
    assert check_named(result, "Task 5 hotel_follow_up_and_nearby")["status"] == "failed"


def test_malformed_selected_log_fails_cleanly(complete_project):
    path = complete_project / config.APP_CHAT_LOG_DIR.relative_to(config.ROOT) / "unit-scenario-0.json"
    log = json.loads(path.read_text())
    log["messages"] = [None]
    write_json(path, log)
    result = sarah_check.check_sarah(complete_project)
    assert check_named(result, "Task 5 monthly_outlook")["status"] == "failed"


def test_fewer_than_thirty_distinct_attractions_fails_data_gate(implemented_project):
    path = implemented_project / "outputs" / config.T8_ATTRACTIONS_PATTERN.format(month="march")
    frame = pd.read_csv(path)
    frame["osm_id"] = "node/same"
    frame.to_csv(path, index=False)
    result = sarah_check.check_sarah(implemented_project)
    assert result["implementation_checks_passed"] is False
