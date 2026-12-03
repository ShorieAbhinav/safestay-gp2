"""Synthetic transport checks; these are not recorded assignment results."""
import json

import pytest

import cache
import config
import llm


def transport(monkeypatch, reason="stop"):
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {"id": "synthetic-merge-test", "model": config.MAIN_MODEL,
                    "choices": [{"finish_reason": reason,
                                 "message": {"content": '{"ratings": []}'}}]}

    def request(*args, **kwargs):
        calls.append(kwargs)
        return Response()

    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-credential")
    monkeypatch.setattr(config, "API_MIN_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(cache.requests, "request", request)
    return calls


def test_partner_options_are_cached_and_exact_replay_uses_original_receipt(monkeypatch, tmp_path):
    calls = transport(monkeypatch)
    answer = llm.chat_json("Synthetic rules", "Synthetic request", ["ratings"],
                           cache_dir=tmp_path, reasoning_effort="low")
    first = llm.last_call_metadata()
    assert answer == {"ratings": []}
    assert calls[0]["json"]["max_tokens"] == 8000
    assert calls[0]["json"]["reasoning_effort"] == "low"
    assert calls[0]["timeout"] == 180
    monkeypatch.delenv("GROQ_API_KEY")
    replay = llm.chat_json("Synthetic rules", "Synthetic request", ["ratings"],
                           cache_dir=tmp_path, reasoning_effort="low", offline=True)
    second = llm.last_call_metadata()
    assert replay == answer and second["from_cache"]
    assert first["request_digest"] == second["request_digest"]
    assert first["retrieved_at"] == second["retrieved_at"]
    assert len(calls) == 1
    for changed in ({"reasoning_effort": "medium"},
                    {"reasoning_effort": "low", "max_tokens": 2000}):
        with pytest.raises(llm.LLMError):
            llm.chat("Synthetic rules", "Synthetic request", cache_dir=tmp_path,
                     offline=True, **changed)
    assert len(calls) == 1


def test_truncated_reply_is_logged_but_never_accepted_or_replayed(monkeypatch, tmp_path):
    calls = transport(monkeypatch, reason="length")
    with pytest.raises(llm.LLMError):
        llm.chat("Synthetic rules", "Synthetic long request", cache_dir=tmp_path)
    assert llm.last_call_metadata()["status"] == "failed"
    assert not list((tmp_path / "entries").rglob("*.json"))
    receipts = list((tmp_path / "responses").rglob("*.json"))
    assert len(receipts) == 1
    assert json.loads(receipts[0].read_text())["response"]["choices"][0]["finish_reason"] == "length"
    with pytest.raises(llm.LLMError):
        llm.chat("Synthetic rules", "Synthetic long request", cache_dir=tmp_path, offline=True)
    assert len(calls) == 1


def test_explicit_provider_is_not_silently_replaced_in_partner_evaluation(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-credential")
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic-test-backup")
    monkeypatch.setenv("OPENROUTER_MODEL", "openrouter/free")
    providers = []

    def fail(provider, *args, **kwargs):
        providers.append(provider)
        raise cache.ServiceUnavailableError("Synthetic failure")

    monkeypatch.setattr(llm, "request_json", fail)
    with pytest.raises(llm.LLMError):
        llm.chat("Synthetic rules", "Synthetic request", provider="groq", cache_dir=tmp_path)
    assert providers == ["groq"]
    assert llm.last_call_metadata()["provider"] == "groq"


def test_opted_in_app_backup_keeps_request_options(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-credential")
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic-test-backup")
    monkeypatch.setenv("OPENROUTER_MODEL", "openrouter/free")
    calls = []

    def fetch(provider, *args, **kwargs):
        calls.append((provider, kwargs))
        if provider == "groq":
            raise cache.ServiceUnavailableError("Synthetic failure")
        return {"data": {"model": "openrouter/free", "choices": [
            {"finish_reason": "stop", "message": {"content": "Synthetic backup answer"}}]}}

    monkeypatch.setattr(llm, "request_json", fetch)
    assert llm.chat("Synthetic rules", "Synthetic request", max_tokens=2000,
                    timeout=120, allow_fallback=True, cache_dir=tmp_path) == "Synthetic backup answer"
    assert [provider for provider, _ in calls] == ["groq", "openrouter"]
    assert calls[1][1]["json_body"]["max_tokens"] == 2000
    assert calls[1][1]["timeout"] == 120
    assert llm.last_call_metadata()["provider"] == "openrouter"
