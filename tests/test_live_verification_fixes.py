"""Synthetic regression checks only; these are never live provider evidence."""
from copy import deepcopy
import json

import pytest

import cache
import config
from model_context import with_timestamp_context
from numcheck import numbers_ok


class Response:
    def __init__(self, status, payload, headers=None):
        self.status_code, self.payload, self.headers = status, payload, headers or {}

    def json(self):
        return self.payload


class Session:
    def __init__(self, responses):
        self.responses, self.calls = iter(responses), 0

    def request(self, *args, **kwargs):
        self.calls += 1
        return next(self.responses)


@pytest.fixture
def waits(monkeypatch):
    monkeypatch.setattr(config, "API_MIN_INTERVAL_SECONDS", 0.0)
    sleeps = []
    monkeypatch.setattr(cache.time, "sleep", sleeps.append)
    cache.reset_stats()
    return sleeps


def test_rate_limit_waits_then_records_each_real_attempt(tmp_path, waits):
    session = Session([
        Response(429, {"error": "limited"}, {"Retry-After": "2.5", "Set-Cookie": "private"}),
        Response(200, {"answer": "received"}),
    ])
    result = cache.request_json("groq", "https://fixture.invalid/chat", cache_dir=tmp_path, session=session)
    assert result["data"] == {"answer": "received"}
    assert waits == [2.5] and session.calls == 2
    assert cache.get_stats()["api_calls"] == 2
    records = [json.loads(p.read_text()) for p in (tmp_path / "responses").rglob("*.json")]
    assert sorted(r["status_code"] for r in records) == [200, 429]
    failure = next(r for r in records if r["status_code"] == 429)
    assert failure["rate_limit_headers"] == {"retry-after": "2.5"}
    assert "private" not in json.dumps(records)
    cached = cache.request_json("groq", "https://fixture.invalid/chat", cache_dir=tmp_path, session=session, offline=True)
    assert cached["from_cache"] and session.calls == 2


@pytest.mark.parametrize("header", [None, "bad", "nan", "inf", "-1"])
def test_missing_or_invalid_retry_after_uses_bounded_fallback(tmp_path, waits, header):
    session = Session([Response(429, {}, {} if header is None else {"retry-after": header}), Response(200, {"ok": True})])
    cache.request_json("groq", "https://fixture.invalid/chat", cache_dir=tmp_path, session=session)
    assert waits == [config.GROQ_RETRY_DEFAULT_SECONDS]


def test_retry_exhaustion_does_not_create_a_successful_cache_entry(tmp_path, waits):
    session = Session([Response(429, {"error": "limited"}) for _ in range(config.GROQ_MAX_HTTP_ATTEMPTS)])
    with pytest.raises(cache.ServiceUnavailableError):
        cache.request_json("groq", "https://fixture.invalid/chat", cache_dir=tmp_path, session=session)
    assert session.calls == config.GROQ_MAX_HTTP_ATTEMPTS
    assert len(waits) == config.GROQ_MAX_HTTP_ATTEMPTS - 1
    assert len(list((tmp_path / "responses").rglob("*.json"))) == session.calls
    assert not list((tmp_path / "entries").rglob("*.json"))


@pytest.mark.parametrize("service,status,headers", [
    ("groq", 429, {"retry-after": "3600"}),
    ("groq", 401, {}), ("groq", 500, {}), ("xotelo", 429, {}),
])
def test_long_limit_auth_and_other_services_are_not_retried(tmp_path, waits, service, status, headers):
    session = Session([Response(status, {"error": "unavailable"}, headers)])
    with pytest.raises(cache.ServiceUnavailableError):
        cache.request_json(service, "https://fixture.invalid/chat", cache_dir=tmp_path, session=session)
    assert session.calls == 1 and not waits


def test_offline_miss_never_retries_or_calls_network(tmp_path, waits):
    session = Session([])
    with pytest.raises(cache.CacheUnavailableError):
        cache.request_json("groq", "https://fixture.invalid/chat", cache_dir=tmp_path, session=session, offline=True)
    assert session.calls == 0 and not waits


def test_timestamp_context_keeps_guard_and_input_unchanged():
    source = {"retrieved_at": "2026-12-02T10:26:07.250+00:00", "rate": 161}
    original = deepcopy(source)
    assert numbers_ok("Retrieved at 10:26:07 UTC.", source)[0] is False
    enriched = with_timestamp_context(source)
    assert source == original and enriched["retrieved_at"] == source["retrieved_at"]
    assert numbers_ok("Retrieved at 10:26:07 UTC.", enriched) == (True, [])
    assert numbers_ok("The rate is 162.", enriched) == (False, [162.0])
    assert numbers_ok("The difference is -161.", enriched) == (False, [-161.0])


def test_context_uses_timezone_and_never_guesses_invalid_timestamps():
    source = {"hotel_price_retrieved_at": "2026-12-02T04:26:07-06:00"}
    assert with_timestamp_context(source)["recorded_times_utc"][0]["time_utc_to_seconds"] == "10:26:07"
    for value in ("not a timestamp", "2026-12-02T10:26:07", None):
        source = {"retrieved_at": value}
        assert with_timestamp_context(source) == source
