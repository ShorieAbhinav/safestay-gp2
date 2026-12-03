"""Persistent JSON cache, process-safe throttling and timestamped fallbacks.

The tuple-returning wrappers implement CONVENTIONS.md. Rich responses include
age and failure provenance. Cache identity includes all non-secret inputs.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import uuid
import requests

try:
    from . import config
except ImportError:
    import config


def cached_json(key_parts, fetch, **kwargs):
    """Return (data, UTC retrieved_at, from_cache), matching our shared contract.

    key_parts identifies every input affecting the response. fetch performs one
    API request and returns JSON data. Rich-cache keyword options are accepted.
    """
    service = kwargs.pop("service", _infer_service(key_parts))
    response = cached_response(service, key_parts, fetch, **kwargs)
    return response["data"], response["retrieved_at"], response["from_cache"]


def cached_get(url, params=None, headers=None, **kwargs):
    """GET compatibility wrapper, sharing cache and throttling with request_json."""
    response = request_json(urlsplit(url).hostname or "http", url, params=params,
                            headers=headers, **kwargs)
    return response["data"], response["retrieved_at"], response["from_cache"]


class CacheError(RuntimeError):
    """Public safe error that never includes a request body, URL or credential."""


class CacheUnavailableError(CacheError):
    """No usable cache entry for the exact offline request."""


class ServiceUnavailableError(CacheError):
    """The service failed and no permitted cached fallback exists."""


@dataclass
class _LoggedResponse:
    data: Any
    retrieved_at: str


_stats_lock = threading.Lock()
_stats = {"api_calls": 0, "cache_hits": 0, "stale_fallbacks": 0}


def get_stats():
    """Process-local API call counters for Task 7; cache reads are separate."""
    with _stats_lock:
        return dict(_stats)


def reset_stats():
    with _stats_lock:
        for name in _stats:
            _stats[name] = 0


def _count(name):
    with _stats_lock:
        _stats[name] += 1


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _age(timestamp):
    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("A cache timestamp must have a timezone")
    return max(0.0, (datetime.now(timezone.utc) - parsed).total_seconds())


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _digest(value):
    return hashlib.sha256(_json_bytes(value)).hexdigest()


def _service_label(service):
    if not isinstance(service, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", service):
        raise ValueError("Service must be a short name containing letters, numbers, dots or underscores")
    return service.lower()


def _infer_service(parts):
    first = parts[0] if isinstance(parts, (list, tuple)) and parts else "generic"
    if not isinstance(first, str):
        return "generic"
    if "://" in first:
        return urlsplit(first).hostname or "generic"
    if first in config.LLM_ENDPOINTS:
        return urlsplit(config.LLM_ENDPOINTS[first]["url"]).hostname or first
    return first if re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", first) else "generic"


def _root(cache_dir):
    path = Path(config.CACHE_DIR if cache_dir is None else cache_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def _file_lock(path):
    """OS locks release automatically on process exit, avoiding stale lockfiles."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            # Windows permits locking beyond EOF. Reading the lock byte before
            # acquiring it fails if another handle already holds the byte lock.
            while True:
                stream.seek(0)
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _atomic_json(path, value):
    encoded = _json_bytes(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".write-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def _service_slot(root, service):
    """Serialize one service and wait at least one second after its last call.

    The lock is held through the request, so concurrent processes cannot burst.
    Measuring from completion is more conservative than start-to-start spacing.
    """
    digest = _digest(service)
    state_path = root / config.CACHE_STATE_SUBDIR / (digest + ".json")
    lock = root / config.CACHE_LOCK_SUBDIR / ("service-" + digest + ".lock")
    with _file_lock(lock):
        try:
            previous = json.loads(state_path.read_text(encoding="utf-8"))["completed_at"]
            delay = max(0.0, float(previous) + config.API_MIN_INTERVAL_SECONDS - time.time())
            if delay:
                time.sleep(delay)
        except (OSError, ValueError, TypeError, KeyError):
            pass
        try:
            yield
        finally:
            _atomic_json(state_path, {"completed_at": time.time()})


def _validate(data, validator):
    _json_bytes(data)
    if validator is not None and validator(data) is False:
        raise ValueError("Response failed validation")


def _read_entry(path, service, validator):
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if record["schema_version"] != config.CACHE_SCHEMA_VERSION or record["source"] != service:
            return None
        _age(record["retrieved_at"])
        _validate(record["data"], validator)
        return record
    except Exception:
        return None


def _envelope(record, *, cached, stale=False, warning=None):
    return {"data": record["data"], "retrieved_at": record["retrieved_at"],
            "from_cache": cached, "stale": stale,
            "age_seconds": _age(record["retrieved_at"]),
            "source": record["source"], "warning": warning}


def _log_response(root, service, identity, *, retrieved_at, payload, status_code=None, rate_limit_headers=None):
    record = {"source": service, "request_digest": identity,
              "retrieved_at": retrieved_at, "status_code": status_code,
              "response": payload}
    if rate_limit_headers:
        record["rate_limit_headers"] = rate_limit_headers
    path = root / config.CACHE_RESPONSE_SUBDIR / service / (uuid.uuid4().hex + ".json")
    _atomic_json(path, record)


def cached_response(service, key, fetch: Callable[[], Any], *, cache_dir=None,
                    ttl_seconds=None, refresh=False, offline=False,
                    allow_stale=True, validate=None, _throttle_key=None):
    """Exact-key cache with timestamps, optional expiry and honest fallbacks.

    None TTL reuses a response until explicitly refreshed. Offline never fetches;
    expired offline data requires allow_stale. Only valid successes replace the
    last-good entry. Failed refresh marks a fallback stale even within its TTL.
    """
    service = _service_label(service)
    if ttl_seconds is not None and (isinstance(ttl_seconds, bool) or
            not math.isfinite(float(ttl_seconds)) or float(ttl_seconds) < 0):
        raise ValueError("TTL must be a nonnegative finite number or None")
    root = _root(cache_dir)
    identity = _digest(key)
    path = root / config.CACHE_ENTRY_SUBDIR / service / (identity + ".json")
    lock = root / config.CACHE_LOCK_SUBDIR / ("entry-" + _digest([service, identity]) + ".lock")
    with _file_lock(lock):
        previous = _read_entry(path, service, validate)
        expired = bool(previous is not None and ttl_seconds is not None
                       and _age(previous["retrieved_at"]) > float(ttl_seconds))
        if offline:
            if previous is None or (expired and not allow_stale):
                raise CacheUnavailableError("Offline: no permitted cached response matches this exact request.")
            _count("cache_hits")
            warning = "Offline mode: using an expired cached response." if expired else "Offline mode: using a saved response."
            return _envelope(previous, cached=True, stale=expired, warning=warning)
        if previous is not None and not expired and not refresh:
            _count("cache_hits")
            return _envelope(previous, cached=True)
        try:
            with _service_slot(root, _throttle_key or service):
                _count("api_calls")
                result = fetch()
            if isinstance(result, _LoggedResponse):
                payload, retrieved_at = result.data, result.retrieved_at
            else:
                payload, retrieved_at = _redact(result), _utc_now()
                _log_response(root, service, identity, retrieved_at=retrieved_at, payload=payload)
            _validate(payload, validate)
            record = {"schema_version": config.CACHE_SCHEMA_VERSION,
                      "source": service, "retrieved_at": retrieved_at, "data": payload}
            _atomic_json(path, record)
            return _envelope(record, cached=False)
        except Exception:
            if previous is not None and allow_stale:
                _count("cache_hits")
                _count("stale_fallbacks")
                return _envelope(previous, cached=True, stale=True,
                    warning="Service unavailable or returned invalid data; using the last successful response for this exact request.")
            raise ServiceUnavailableError("Service unavailable or returned invalid data; no permitted cached response matches this exact request.") from None


def _sensitive_key(key, *, include_generic_key=True):
    name = re.sub(r"[^a-z0-9]", "", str(key).lower())
    return (include_generic_key and name == "key") or name in {"apikey", "token", "accesstoken", "apptoken", "password", "secret", "authorization", "xapptoken", "xapikey"} or name.endswith("apikey")


def _redact(value, secrets=(), *, request=False):
    if isinstance(value, dict):
        return {str(k): "[REDACTED]" if _sensitive_key(k, include_generic_key=request)
                else _redact(v, secrets, request=request) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact(v, secrets, request=request) for v in value]
    if isinstance(value, str):
        for secret in sorted(secrets, key=len, reverse=True):
            if secret:
                value = value.replace(secret, "[REDACTED]")
        return re.sub(r"(?i)([?&](?:api[_-]?key|access[_-]?token|key|token|password|secret)=)[^&#\s\"']+", r"\1[REDACTED]", value)
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value


def _secret_values(value):
    found = []
    if isinstance(value, dict):
        for key, child in value.items():
            if _sensitive_key(key) and isinstance(child, (str, int)):
                found.append(str(child))
                if str(key).lower() == "authorization" and " " in str(child):
                    found.append(str(child).split(" ", 1)[1])
            elif isinstance(child, (dict, list, tuple)):
                found.extend(_secret_values(child))
    elif isinstance(value, (list, tuple)):
        for child in value:
            found.extend(_secret_values(child))
    return found


def request_json(service, url, params=None, method="GET", json_body=None,
                 data=None, headers=None, *, cache_dir=None, ttl_seconds=None,
                 refresh=False, offline=False, allow_stale=True, timeout=None,
                 validate=None, session=None):
    """One HTTP request plus cache/provenance. Redirects are not auto-followed.

    Every received response, including errors/non-JSON bodies, is logged with a
    reception timestamp. Known credential values are redacted; request headers
    are never persisted. Hotel IDs named 'key' remain intact in response data.
    """
    service = _service_label(service)
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("Expected an HTTP(S) URL")
    query = parse_qsl(parts.query, keep_blank_values=True)
    secrets = _secret_values(headers or {}) + _secret_values(params or {}) + _secret_values(json_body or {}) + _secret_values(dict(query))
    safe_query = urlencode([(k, "[REDACTED]" if _sensitive_key(k) else v) for k, v in query])
    safe_url = urlunsplit((parts.scheme, parts.hostname + (":" + str(parts.port) if parts.port else ""), parts.path, safe_query, ""))
    identity = {"method": method.upper(), "url": safe_url,
                "params": _redact(params, request=True),
                "json": _redact(json_body, request=True), "data": _redact(data, request=True)}
    root = _root(cache_dir)
    digest = _digest(identity)

    def fetch_once():
        requester = session if session is not None else requests
        response = requester.request(method.upper(), url, params=params, json=json_body,
            data=data, headers=headers,
            timeout=config.HTTP_TIMEOUT_SECONDS if timeout is None else timeout,
            allow_redirects=False)
        retrieved_at = _utc_now()
        try:
            payload = response.json()
            valid_json = True
        except ValueError:
            payload = {"body_text": response.text}
            valid_json = False
        sanitized = _redact(payload, secrets)
        # Persist only the documented rate-limit fields, never arbitrary headers.
        response_headers = {str(k).lower(): str(v) for k, v in getattr(response, "headers", {}).items()}
        rate_headers = {name: _redact(response_headers[name], secrets)
                        for name in config.GROQ_RATE_LIMIT_HEADERS if name in response_headers}
        _log_response(root, service, digest, retrieved_at=retrieved_at,
                       payload=sanitized, status_code=response.status_code,
                       rate_limit_headers=rate_headers if service == "groq" else None)
        return response.status_code, valid_json, sanitized, retrieved_at, response_headers

    def fetch():
        attempts = config.GROQ_MAX_HTTP_ATTEMPTS if service == "groq" else 1
        for attempt in range(attempts):
            if attempt:
                _count("api_calls")
            status, valid_json, sanitized, retrieved_at, response_headers = fetch_once()
            if status != 429 or attempt == attempts - 1:
                break
            try:
                delay = float(response_headers.get("retry-after", config.GROQ_RETRY_DEFAULT_SECONDS))
                if not math.isfinite(delay) or delay < 0:
                    raise ValueError("Invalid retry delay")
            except (TypeError, ValueError):
                delay = config.GROQ_RETRY_DEFAULT_SECONDS
            if delay > config.GROQ_RETRY_MAX_WAIT_SECONDS:
                break
            print(f"Groq rate limit: waiting {delay:g}s before HTTP attempt {attempt + 2}/{attempts}.", flush=True)
            time.sleep(max(config.API_MIN_INTERVAL_SECONDS, delay))
        if status < 200 or status >= 300 or not valid_json:
            raise ServiceUnavailableError("HTTP request failed or returned non-JSON data")
        return _LoggedResponse(sanitized, retrieved_at)

    result = cached_response(service, identity, fetch, cache_dir=root,
        ttl_seconds=ttl_seconds, refresh=refresh, offline=offline,
        allow_stale=allow_stale, validate=validate,
        _throttle_key=parts.hostname.lower())
    return dict(result, request_digest=digest)
