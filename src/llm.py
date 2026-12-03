"""Plain HTTPS model calls using the shared persistent API cache."""
import json
import hashlib
import math
import os
import uuid
from contextvars import ContextVar

from cache import request_json
from config import (LLM_ENDPOINTS, MAIN_PROVIDER, MAIN_MODEL, LLM_TEMPERATURE,
                    LLM_SHARED_TIMEOUT_SECONDS, LLM_SHARED_MAX_OUTPUT_TOKENS, CACHE_DIR)


class LLMError(RuntimeError):
    """A safe error suitable for showing without keys or request headers."""


class LLMJSONError(ValueError):
    """Invalid extraction with its actual response retained for audit logs."""

    def __init__(self, message, raw_response, model_metadata):
        super().__init__(message)
        self.raw_response = raw_response
        self.model_metadata = dict(model_metadata)


_last_call = ContextVar("last_llm_call", default={})


def last_call_metadata():
    return dict(_last_call.get())


def _valid_completion(payload):
    try:
        choice = payload["choices"][0]
        content = choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError("The model service returned an invalid response.") from exc
    if not isinstance(content, str) or not content.strip():
        raise LLMError("The model service did not return an answer.")
    if choice.get("finish_reason") == "length":
        raise LLMError("LLM reply was cut off; raise max_tokens.")
    return True


def chat(system, user, provider=MAIN_PROVIDER, model=MAIN_MODEL,
         max_tokens=LLM_SHARED_MAX_OUTPUT_TOKENS, *, offline=False,
         refresh=False, cache_dir=None, timeout=LLM_SHARED_TIMEOUT_SECONDS,
         allow_fallback=False, **extra):
    _last_call.set({})
    if provider not in LLM_ENDPOINTS:
        raise LLMError("That model provider is not configured.")
    cfg = LLM_ENDPOINTS[provider]
    key = os.environ.get(cfg["key_env"], "") if cfg["key_env"] else ""
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    body = {"model": model, "temperature": LLM_TEMPERATURE,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]}
    body.update(extra)
    request_sha256 = hashlib.sha256(json.dumps(
        {"provider": provider, "body": body}, ensure_ascii=False,
        sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()
    call_metadata = {"provider": provider, "model": model,
                     "request_sha256": request_sha256,
                     "call_id": uuid.uuid4().hex, "status": "failed"}
    cache_only = offline or bool(cfg["key_env"] and not key)
    try:
        result = request_json(
            provider, cfg["url"], method="POST", json_body=body, headers=headers,
            cache_dir=cache_dir or CACHE_DIR, timeout=timeout,
            offline=cache_only, refresh=refresh, validate=_valid_completion,
        )
    except Exception as exc:
        _last_call.set(call_metadata)
        if cfg["key_env"] and not key:
            raise LLMError(
                f"{cfg['key_env']} is not configured on the server and this exact model request is not cached. "
                "Use the setup instructions in README to enable the assistant."
            ) from exc
        backup_key = os.environ.get("OPENROUTER_API_KEY", "")
        backup_model = os.environ.get("OPENROUTER_MODEL", "")
        if (allow_fallback and provider == MAIN_PROVIDER and not offline and backup_key and
                (backup_model.endswith(":free") or backup_model == "openrouter/free")):
            answer = chat(system, user, "openrouter", backup_model,
                          max_tokens=max_tokens, offline=offline, refresh=refresh,
                          cache_dir=cache_dir, timeout=timeout, **extra)
            meta = last_call_metadata()
            meta["warning"] = "Groq was unavailable; a configured free OpenRouter model was used."
            _last_call.set(meta)
            return answer
        raise LLMError("The model service is unavailable and no matching cached response could be used.") from exc
    _valid_completion(result["data"])
    content = result["data"]["choices"][0]["message"]["content"]
    _last_call.set({k: result.get(k) for k in
                   ("retrieved_at", "from_cache", "age_seconds", "stale", "warning")}
                  | call_metadata
                  | {"status": "succeeded", "response_model": result["data"].get("model"),
                     "response_id": result["data"].get("id"),
                     "request_digest": result.get("request_digest"),
                     "response_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                     "usage": result["data"].get("usage", {})})
    return content


def parse_json_object(text):
    if not isinstance(text, str):
        raise ValueError("Expected a JSON response.")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) < 3 or lines[0].strip().lower() not in ("```", "```json") or lines[-1].strip() != "```":
            raise ValueError("Invalid fenced JSON response.")
        cleaned = "\n".join(lines[1:-1])

    def unique_pairs(pairs):
        output = {}
        for name, value in pairs:
            if name in output:
                raise ValueError("Duplicate JSON fields are not allowed.")
            output[name] = value
        return output

    def reject_constant(_):
        raise ValueError("Nonfinite JSON values are not allowed.")

    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("Nonfinite JSON values are not allowed.")
        return parsed

    try:
        value = json.loads(cleaned, object_pairs_hook=unique_pairs,
                           parse_constant=reject_constant, parse_float=finite_float)
    except (ValueError, TypeError) as exc:
        raise ValueError("The model response was not one valid JSON object.") from exc
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object, not an array or scalar.")
    return value


def chat_json(system, user, required_keys, provider=MAIN_PROVIDER, model=MAIN_MODEL, **kwargs):
    raw = chat(system, user, provider=provider, model=model, **kwargs)
    metadata = last_call_metadata()
    try:
        value = parse_json_object(raw)
        missing = set(required_keys) - value.keys()
        if missing:
            raise ValueError("The model omitted required JSON fields: " + ", ".join(sorted(missing)))
    except ValueError as exc:
        raise LLMJSONError(str(exc), raw, metadata) from exc
    return value
