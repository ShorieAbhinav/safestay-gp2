"""Verify model evidence against the project's timestamped HTTP response cache."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

import config
from numcheck import numbers_ok


def content_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def eligible_model(metadata):
    if not isinstance(metadata, dict):
        return False
    provider, model = metadata.get("provider"), metadata.get("model", "")
    if provider == config.MAIN_PROVIDER and model == config.MAIN_MODEL:
        return True
    return (provider == "openrouter" and isinstance(model, str)
            and (model.endswith(":free") or model == "openrouter/free")
            and "Groq was unavailable" in str(metadata.get("warning", "")))


def verify_model_receipt(metadata, *, root=config.ROOT, content=None):
    """Return (verified, explanation) without treating labels as API receipts."""
    if not eligible_model(metadata) or metadata.get("status") != "succeeded":
        return False, "No successful main-model or explicitly disclosed free-backup call."
    digest, response_hash = metadata.get("request_digest"), metadata.get("response_sha256")
    if not all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
               for value in (digest, response_hash)):
        return False, "Model request/response hashes are missing."
    try:
        timestamp = datetime.fromisoformat(metadata["retrieved_at"].replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            raise ValueError("Missing timezone")
    except (KeyError, TypeError, ValueError, AttributeError):
        return False, "Model response receipt has no valid UTC timestamp."
    if content is not None and (not isinstance(content, str) or content_hash(content) != response_hash):
        return False, "Displayed answer does not match the recorded model response."
    directory = (Path(root) / config.CACHE_DIR.relative_to(config.ROOT)
                 / config.CACHE_RESPONSE_SUBDIR / metadata["provider"])
    for path in directory.glob("*.json") if directory.is_dir() else ():
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if (record.get("source") != metadata["provider"]
                    or record.get("request_digest") != digest
                    or record.get("retrieved_at") != metadata["retrieved_at"]
                    or not isinstance(record.get("status_code"), int)
                    or not 200 <= record["status_code"] < 300):
                continue
            raw = record["response"]["choices"][0]["message"]["content"]
            if isinstance(raw, str) and content_hash(raw) == response_hash:
                return True, "Matches a timestamped successful provider response in the API cache."
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            continue
    return False, "No matching successful provider response exists in the included cache."


def verify_conversation(conversation, *, root=config.ROOT, expected_statuses=None, expected_intents=None):
    issues = []
    if not isinstance(conversation, dict):
        return {"passed": False, "issues": ["Conversation record is not an object."],
                "statuses": [], "conversation_id": None, "assistant_turns": 0}
    if conversation.get("scope") != "live_application":
        issues.append("Conversation is not a recorded application session.")
    messages = conversation.get("messages", [])
    if not isinstance(messages, list):
        messages = []
    roles = [message.get("role") for message in messages if isinstance(message, dict)]
    if not messages or len(roles) != len(messages) or roles != ["user", "assistant"] * (len(roles) // 2):
        issues.append("Conversation does not contain complete alternating user/assistant turns.")
    replies = [message for message in messages if isinstance(message, dict) and message.get("role") == "assistant"]
    statuses = [message.get("status") for message in replies]
    if not statuses or statuses[-1] not in {"answered", "declined"}:
        issues.append("Conversation did not finish with a checked answer or a valid decline.")
    if expected_statuses is not None and statuses != list(expected_statuses):
        issues.append(f"Expected statuses {list(expected_statuses)}; observed {statuses}.")
    if expected_intents is not None:
        for index, (reply, expected) in enumerate(zip(replies, expected_intents), 1):
            if expected is not None and reply.get("intent") != expected:
                issues.append(f"Turn {index} routed to the wrong task.")
    for index, reply in enumerate(replies, 1):
        if reply.get("status") == "declined":
            continue
        valid, reason = verify_model_receipt(reply.get("extraction_metadata", {}), root=root)
        if not valid:
            issues.append(f"Turn {index} extraction: {reason}")
        extracted = reply.get("extracted")
        if not isinstance(extracted, dict) or set(extracted) != set(config.REQUEST_FIELDS):
            issues.append(f"Turn {index} has no validated seven-field request.")
        if reply.get("status") == "answered":
            valid, reason = verify_model_receipt(reply.get("summary_metadata", {}), root=root, content=reply.get("content"))
            if not valid:
                issues.append(f"Turn {index} answer: {reason}")
            if reply.get("numerical_check_passed") is not True:
                issues.append(f"Turn {index} has no passing numerical check.")
            grounding = reply.get("grounding_evidence")
            if isinstance(grounding, dict):
                try:
                    text = json.dumps(grounding, ensure_ascii=False, allow_nan=False,
                                      sort_keys=True, separators=(",", ":"))
                    if content_hash(text) != reply.get("grounding_evidence_sha256"):
                        issues.append(f"Turn {index} supporting evidence hash does not match.")
                    if not numbers_ok(reply.get("content", ""), text)[0]:
                        issues.append(f"Turn {index} fails a fresh numerical check against its recorded facts.")
                except (ValueError, TypeError):
                    issues.append(f"Turn {index} has invalid grounding evidence.")
            else:
                issues.append(f"Turn {index} is missing the exact evidence supplied to the model.")
            if not reply.get("facts"):
                issues.append(f"Turn {index} has no supporting result data.")
    return {"passed": not issues, "issues": issues, "statuses": statuses,
            "conversation_id": conversation.get("id"), "assistant_turns": len(replies)}


def verify_task8_grounding(provenance_path, summary_path, table_paths, month, *, root=config.ROOT):
    """Reverify actual Task 8 model work and the exact delivered files.

    Both the Sarah-only and whole-group gates use this check; a fallback
    Markdown file is useful data evidence, but is not a successful model run.
    """
    try:
        provenance = json.loads(Path(provenance_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, "Missing or unreadable Task 8 provenance."
    grounding = provenance.get("grounding") if isinstance(provenance, dict) else None
    if not isinstance(grounding, dict) or grounding.get("status") != "passed":
        return False, "No actual checked model summary is recorded; a table-only fallback is not completed model evidence."
    if not all(grounding.get(field) is True for field in ("numbers_ok", "number_check_performed", "metadata_verified")):
        return False, "The numerical/model evidence flags do not show a completed verified summary."
    text, summary = grounding.get("data_text"), grounding.get("summary_text")
    if not isinstance(text, str) or not isinstance(summary, str) or not summary.strip():
        return False, "The exact grounding data or accepted summary is missing."
    if grounding.get("data_sha256") != content_hash(text) or grounding.get("summary_sha256") != content_hash(summary):
        return False, "Stored grounding-data/summary hashes do not match their text."
    try:
        if json.loads(text).get("month") != month or provenance.get("month") != month:
            return False, "The summary evidence refers to a different month."
        if not numbers_ok(summary, text)[0]:
            return False, "The summary fails an independent numerical membership check."
        path = Path(summary_path)
        if grounding.get("summary_file_sha256") != hashlib.sha256(path.read_bytes()).hexdigest():
            return False, "The summary file changed after verification."
        if summary not in path.read_text(encoding="utf-8"):
            return False, "The accepted model text is absent from the submitted summary."
        hashes = grounding.get("table_sha256", {})
        if any(hashes.get(Path(path).name) != hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in table_paths):
            return False, "Task 8 tables changed after the model evidence was recorded."
    except (OSError, ValueError, TypeError, AttributeError):
        return False, "Grounding data or delivered files cannot be verified."
    verified, reason = verify_model_receipt(grounding.get("model_metadata", {}), root=root, content=summary)
    return (True, "Exact summary and current tables match verified model receipts and an independent numerical check.") if verified else (False, reason)
