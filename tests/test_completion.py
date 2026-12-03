"""The local completion workflow must preserve failures and exclude credentials."""
import json
import zipfile
from datetime import date, timedelta

import pytest

import config
import run_acceptance
from finish_sarah import bundle_evidence


def test_supported_declines_do_not_satisfy_acceptance_or_replace_old_transcript(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-unit-test-key")
    report_path = tmp_path / "acceptance.json"
    transcript = tmp_path / "transcripts.md"
    transcript.write_text("Previously recorded evidence remains untouched.")
    monkeypatch.setattr(config, "T5_ACCEPTANCE_FILE", report_path)
    monkeypatch.setattr(config, "T5_TRANSCRIPTS_FILE", transcript)
    def decline(state, text, **kwargs):
        state["messages"].append({"role": "user", "content": text})
        reply = {"role": "assistant", "content": "Synthetic decline.", "status": "declined", "intent": "out_of_scope"}
        state["messages"].append(reply)
        return reply
    monkeypatch.setattr(run_acceptance, "process_message", decline)
    result = run_acceptance.run_acceptance((date.today()+timedelta(days=60)).isoformat(), 2, 2, 350)
    assert not result["passed"]
    assert not result["transcripts_written"]
    assert sum(case["passed"] for case in result["scenarios"]) == 1
    assert transcript.read_text() == "Previously recorded evidence remains untouched."
    assert json.loads(report_path.read_text())["passed"] is False


def test_missing_key_stops_before_any_model_or_source_call(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(run_acceptance, "process_message", lambda *a, **k: pytest.fail("Made a model call without a key"))
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        run_acceptance.run_acceptance((date.today()+timedelta(days=60)).isoformat(), 2, 2, 350)


def test_return_bundle_excludes_credentials_raw_data_and_unsafe_paths(tmp_path):
    (tmp_path / ".env").write_text("GROQ_API_KEY=synthetic-unit-test-key")
    (tmp_path / "outputs").mkdir()
    (tmp_path / "outputs/result.json").write_text('{"test_fixture":true}')
    (tmp_path / "outputs/.env").write_text("secret")
    (tmp_path / "data/raw").mkdir(parents=True)
    (tmp_path / "data/raw/incidents.parquet").write_bytes(b"not-real-data")
    (tmp_path / "cache/chicago_raw").mkdir(parents=True)
    (tmp_path / "cache/chicago_raw/page.json").write_text("{}")
    (tmp_path / "src").mkdir()
    (tmp_path / "app.py").write_text("# synthetic bundle fixture\n")
    destination = bundle_evidence(tmp_path)
    with zipfile.ZipFile(destination) as archive:
        names = archive.namelist()
        assert "outputs/result.json" in names
        assert "evidence_manifest.json" in names
        assert not any(".env" in name or "/raw/" in name or "chicago_raw" in name for name in names)
        manifest = json.loads(archive.read("evidence_manifest.json"))
        assert "app.py" in manifest["source_sha256"]


def test_credential_in_log_prevents_return_archive(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-secret-do-not-export")
    (tmp_path / "outputs").mkdir()
    (tmp_path / "outputs/error.txt").write_text("synthetic-secret-do-not-export")
    with pytest.raises(ValueError, match="credential was detected"):
        bundle_evidence(tmp_path)
    assert not (tmp_path / config.SARAH_EVIDENCE_ARCHIVE.name).exists()
