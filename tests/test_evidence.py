"""Synthetic transport fixtures test evidence checks; they are never project results."""
import hashlib
import json
from pathlib import Path

import pytest

import cache
import config
import evidence
import llm


def install_response(monkeypatch, content):
    class Response:
        status_code = 200
        def json(self):
            return {"id": "synthetic-test-response", "model": config.MAIN_MODEL,
                    "choices": [{"message": {"content": content}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 3}}
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-credential")
    monkeypatch.setattr(cache.requests, "request", lambda *a, **k: Response())


def test_model_receipt_matches_actual_transport_log_and_replays_offline(monkeypatch, tmp_path):
    install_response(monkeypatch, "A concise synthetic answer.")
    directory = tmp_path / config.CACHE_DIR.relative_to(config.ROOT)
    answer = llm.chat("Test rules", "Synthetic question", cache_dir=directory)
    first = llm.last_call_metadata()
    assert first["status"] == "succeeded"
    assert first["response_sha256"] == hashlib.sha256(answer.encode()).hexdigest()
    assert not first["from_cache"]
    assert evidence.verify_model_receipt(first, root=tmp_path, content=answer)[0]
    monkeypatch.setattr(cache.requests, "request", lambda *a, **k: pytest.fail("Offline replay made HTTP request"))
    replay = llm.chat("Test rules", "Synthetic question", cache_dir=directory, offline=True)
    second = llm.last_call_metadata()
    assert replay == answer
    assert second["from_cache"]
    assert second["request_digest"] == first["request_digest"]
    assert second["retrieved_at"] == first["retrieved_at"]
    assert second["call_id"] != first["call_id"]
    assert evidence.verify_model_receipt(second, root=tmp_path, content=answer)[0]
    assert not evidence.verify_model_receipt(second, root=tmp_path, content="Changed answer")[0]


def test_invalid_json_keeps_real_response_metadata_and_next_failure_clears_it(monkeypatch, tmp_path):
    install_response(monkeypatch, "This is not JSON.")
    with pytest.raises(llm.LLMJSONError) as error:
        llm.chat_json("Synthetic rules", "Synthetic request", config.REQUEST_FIELDS, cache_dir=tmp_path)
    assert error.value.raw_response == "This is not JSON."
    assert error.value.model_metadata["status"] == "succeeded"
    assert error.value.model_metadata["response_sha256"]
    monkeypatch.delenv("GROQ_API_KEY")
    with pytest.raises(llm.LLMError):
        llm.chat("New synthetic rules", "Not cached", cache_dir=tmp_path)
    assert llm.last_call_metadata()["status"] == "failed"
    assert "response_sha256" not in llm.last_call_metadata()


def test_unverified_labels_and_supported_request_decline_do_not_pass(tmp_path):
    fabricated_label = {"provider": config.MAIN_PROVIDER, "model": config.MAIN_MODEL,
                        "status": "succeeded", "request_digest": "a" * 64,
                        "response_sha256": "b" * 64, "retrieved_at": "2026-12-02T12:00:00+00:00"}
    assert not evidence.verify_model_receipt(fabricated_label, root=tmp_path)[0]
    log = {"id": "synthetic-test", "scope": "live_application", "messages": [
        {"role": "user", "content": "Synthetic supported request"},
        {"role": "assistant", "status": "declined", "intent": "outlook", "content": "Declined"}]}
    result = evidence.verify_conversation(log, root=tmp_path, expected_statuses=["answered"])
    assert not result["passed"]


def test_only_explicit_free_backup_is_eligible():
    assert not evidence.eligible_model({"provider": "openrouter", "model": "some/free:free"})
    assert evidence.eligible_model({"provider": "openrouter", "model": "some/free:free",
                                    "warning": "Groq was unavailable; a configured free OpenRouter model was used."})
    assert not evidence.eligible_model({"provider": "openrouter", "model": "some/paid",
                                        "warning": "Groq was unavailable"})
