"""Synthetic runner tests; no records from these tests are submission evidence."""
from copy import deepcopy
from datetime import timedelta
import json

import pytest

import config
import t7_evaluate as task7


def labelled_case(index=1):
    return {"case_id": f"SYNTHETIC-{index}", "request": "Synthetic Chicago hotel request.",
            "hand_labelled_request_json": {"city": "Chicago", "check_in": "2027-02-30", "nights": 2,
                "guests": 2, "max_price_per_night": -20, "month": 2, "preferences": []},
            "expected_behavior": "follow_up", "human_labeler": "SYNTHETIC TEST FIXTURE",
            "labelled_at": (task7.utc_now() - timedelta(minutes=1)).isoformat()}


def write_labels(tmp_path, cases=None):
    path = tmp_path / "synthetic-labels.json"
    path.write_text(json.dumps({"origin": "SYNTHETIC TEST FIXTURE", "cases": cases or
                    [labelled_case(i) for i in range(config.SUBMISSION_MIN_EVALUATION_REQUESTS)]}))
    return path


@pytest.mark.parametrize("change", [
    {"hand_labelled_request_json": None}, {"expected_behavior": None},
    {"human_labeler": None}, {"labelled_at": None},
    {"labelled_at": (task7.utc_now() + timedelta(days=1)).isoformat()},
])
def test_incomplete_or_postdated_labels_stop_before_application_calls(tmp_path, monkeypatch, change):
    cases = [labelled_case(i) for i in range(config.SUBMISSION_MIN_EVALUATION_REQUESTS)]
    cases[0].update(change)
    monkeypatch.setattr(task7, "process_message", lambda *_a, **_k: pytest.fail("Unlabelled request executed"))
    output = tmp_path / "must-not-exist"
    with pytest.raises(ValueError):
        task7.run_evaluation(write_labels(tmp_path, cases), output)
    assert not output.exists()


def test_gold_can_describe_invalid_dates_and_budgets_that_should_prompt_follow_up(tmp_path):
    labels = task7.load_labels(write_labels(tmp_path))
    assert labels["cases"][0]["hand_labelled_request_json"]["check_in"] == "2027-02-30"


def test_duplicate_cases_and_too_few_requests_are_rejected(tmp_path):
    for cases in ([labelled_case()], [labelled_case()] * config.SUBMISSION_MIN_EVALUATION_REQUESTS):
        with pytest.raises(ValueError):
            task7.load_labels(write_labels(tmp_path, cases))


def test_scoring_uses_raw_fields_and_counts_service_failure_without_inventing_a_number_check():
    case = labelled_case()
    row = task7.score_reply(case, {"status": "follow_up", "raw_extraction": deepcopy(case["hand_labelled_request_json"]),
        "extracted": None, "extraction_metadata": {"provider": "SYNTHETIC"}})
    assert row["exact_json_match"] is True and row["matched_fields"] == 7
    assert row["follow_up_or_decline_correct"] is True
    failed = task7.score_reply(case, {"status": "service_unavailable", "extraction_metadata": {"status": "failed"}})
    assert failed["exact_json_match"] is False and failed["numerical_check_passed"] is None
    stats = task7.metrics([row, failed])
    assert stats["exact_json_match"] == {"passed": 1, "evaluated": 2, "percent": 50.0}
    assert stats["numerical_check_passed"]["evaluated"] == 0
    assert stats["statuses"]["service_unavailable"] == 1


def test_declines_before_extraction_are_not_scored_as_extracted_json():
    row = task7.score_reply(labelled_case(), {"status": "declined"})
    assert row["exact_json_match"] is None and row["field_matches"] is None
    assert not task7.same_field(2, True)
    assert task7.same_field(225, 225.0)


def test_run_keeps_frozen_labels_records_metrics_and_does_not_overwrite(tmp_path, monkeypatch):
    path = write_labels(tmp_path)
    calls = []
    def application(state, text, **kwargs):
        calls.append(kwargs)
        reply = {"role": "assistant", "content": "Synthetic follow-up", "created_at": task7.utc_now().isoformat(),
                 "status": "follow_up", "raw_extraction": labelled_case()["hand_labelled_request_json"],
                 "elapsed_seconds": 0.25, "api_calls": 1, "extraction_metadata": {"provider": "SYNTHETIC"}}
        state["messages"].extend([{"role": "user", "content": text}, reply])
        return reply
    monkeypatch.setattr(task7, "process_message", application)
    monkeypatch.setattr(task7, "verify_model_receipt", lambda *_a, **_k: (False, "Synthetic test; no real provider receipt"))
    output = tmp_path / "synthetic-run"
    manifest, rows, result_path = task7.run_evaluation(path, output, source_cache_only=True, hotel_limit=20)
    assert result_path == output and len(calls) == config.SUBMISSION_MIN_EVALUATION_REQUESTS
    assert all(call["data_offline"] and not call["persist"] and not call["offline"] for call in calls)
    assert (output / config.T7_LABEL_SNAPSHOT_NAME).read_bytes() == path.read_bytes()
    assert manifest["metrics"]["total_api_calls"] == config.SUBMISSION_MIN_EVALUATION_REQUESTS
    assert manifest["metrics"]["mean_application_seconds"] == 0.25
    assert len(list((output / config.T7_CONVERSATIONS_NAME).glob("*.json"))) == len(calls)
    assert (output / config.T7_EVALUATION_FILE.name).is_file()
    assert rows[0]["extraction_receipt_verified"] is False
    with pytest.raises(FileExistsError):
        task7.run_evaluation(path, output)
