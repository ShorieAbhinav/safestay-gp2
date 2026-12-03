"""Synthetic callback receipts test evidence gates; none are submission data."""

import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
from evidence import verify_model_receipt as verify_receipt
from llm import LLMError
from places import generate_task8_summary, rank_places, summary_data, write_places_outputs
import refresh_summaries
from test_places import attraction, hotel


def example(month=3):
    row = hotel("Example", 100)
    row.update(check_in=f"2027-{month:02d}-12", check_out=f"2027-{month:02d}-14")
    return rank_places([attraction()], [row], [{"neighbourhood": "ALPHA", "month_avg": 50}], month, 200)


def receipt(summary, **updates):
    metadata = {"provider": config.MAIN_PROVIDER, "model": config.MAIN_MODEL,
                "response_model": "provider-alias-captured-without-assuming-another-model",
                "retrieved_at": "2026-12-02T12:00:00+00:00", "from_cache": True,
                "stale": False, "age_seconds": 30, "call_id": "synthetic-unit-test-only",
                "status": "succeeded", "request_sha256": "a" * 64, "request_digest": "b" * 64,
                "response_sha256": hashlib.sha256(summary.encode("utf-8")).hexdigest()}
    metadata.update(updates)
    return {"summary": summary, "attempts": 1, "model_metadata": metadata}


def write_test_receipt(root, candidate):
    """Keep synthetic provider audit records confined to this test's temp tree."""
    if not isinstance(candidate, dict) or not isinstance(candidate.get("summary"), str):
        return
    metadata = candidate.get("model_metadata", {})
    if not metadata.get("provider"):
        return
    directory = (Path(root) / config.CACHE_DIR.relative_to(config.ROOT)
                 / config.CACHE_RESPONSE_SUBDIR / metadata["provider"])
    directory.mkdir(parents=True, exist_ok=True)
    payload = {"source": metadata["provider"], "request_digest": metadata["request_digest"],
               "retrieved_at": metadata["retrieved_at"], "status_code": 200,
               "response": {"choices": [{"message": {"content": candidate["summary"]}}]}}
    (directory / "synthetic-unit-test-only.json").write_text(json.dumps(payload), encoding="utf-8")


class Task8EvidenceTests(unittest.TestCase):
    def write(self, callback, result=None, include_receipt=True):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        result = result or example()
        def wrapped(data):
            candidate = callback(data)
            if include_receipt:
                write_test_receipt(directory.name, candidate)
            return candidate
        with patch("evidence.verify_model_receipt", side_effect=lambda metadata, content=None: verify_receipt(metadata, root=directory.name, content=content)):
            paths = write_places_outputs(result, directory.name, wrapped if callback else None)
        provenance = json.loads((Path(directory.name) / "t8_provenance_march.json").read_text())
        return paths, provenance["grounding"]

    def test_verified_cached_main_response_preserves_exact_content_hash(self):
        text = "The museum area has 50 reported incidents. \n"
        paths, grounding = self.write(lambda data: receipt(text))
        self.assertEqual(grounding["status"], "passed")
        self.assertTrue(grounding["numbers_ok"])
        self.assertTrue(grounding["from_cache"])
        self.assertEqual(grounding["response_sha256"], grounding["summary_sha256"])
        self.assertEqual(grounding["summary_text"], text)
        self.assertEqual(grounding["model_metadata"], receipt(text)["model_metadata"])
        self.assertEqual(grounding["data_sha256"], hashlib.sha256(grounding["data_text"].encode("utf-8")).hexdigest())
        self.assertEqual(grounding["summary_file_sha256"], hashlib.sha256(paths[2].read_bytes()).hexdigest())
        self.assertIn(text, paths[2].read_text())

    def test_metadata_labels_without_matching_raw_response_are_not_evidence(self):
        text = "The museum area has 50 reported incidents."
        _, grounding = self.write(lambda data: receipt(text), include_receipt=False)
        self.assertEqual(grounding["status"], "fallback")
        self.assertTrue(grounding["numbers_ok"])
        self.assertFalse(grounding["metadata_verified"])
        self.assertIsNone(grounding["summary_text"])
        self.assertIn("No matching successful provider response", grounding["reason"])

    def test_receipt_text_mismatch_withholds_summary(self):
        text = "The museum area has 50 reported incidents."
        paths, grounding = self.write(lambda data: receipt(text, response_sha256="c" * 64))
        self.assertEqual(grounding["status"], "fallback")
        self.assertTrue(grounding["numbers_ok"])
        self.assertFalse(grounding["metadata_verified"])
        self.assertNotIn(text, paths[2].read_text())

    def test_unverified_legacy_callback_is_not_counted_as_model_evidence(self):
        paths, grounding = self.write(lambda data: ("The area has 50 reported incidents.", 1))
        self.assertTrue(grounding["numbers_ok"])
        self.assertEqual(grounding["status"], "fallback")
        self.assertIsNone(grounding["provider"])
        self.assertIn("not counted", paths[2].read_text())

    def test_wrong_model_and_undocumented_backup_fail_but_documented_free_backup_passes(self):
        text = "The area has 50 reported incidents."
        for changes, expected in (({"model": "unapproved-model"}, "fallback"),
                                  ({"provider": "openrouter", "model": "example/free:free"}, "fallback"),
                                  ({"provider": "openrouter", "model": "example/free:free",
                                    "warning": "Groq was unavailable; a configured free OpenRouter model was used."}, "passed")):
            with self.subTest(changes=changes):
                _, grounding = self.write(lambda data: receipt(text, **changes))
                self.assertEqual(grounding["status"], expected)

    def test_numeric_failure_and_table_only_are_distinct(self):
        paths, grounding = self.write(lambda data: receipt("The area has 999999 reported incidents."))
        self.assertEqual(grounding["status"], "fallback")
        self.assertFalse(grounding["numbers_ok"])
        self.assertTrue(grounding["number_check_performed"])
        self.assertNotIn("999999", paths[2].read_text())
        _, not_requested = self.write(None)
        self.assertEqual(not_requested["status"], "not_requested")
        self.assertEqual(not_requested["attempts"], 0)
        self.assertFalse(not_requested["number_check_performed"])

    def test_generation_failure_cannot_reuse_an_earlier_success_receipt(self):
        error = LLMError("No matching model response")
        error.summary_attempts = 2
        with patch("grounded.grounded_summary", side_effect=error) as model, patch("llm.last_call_metadata", return_value=receipt("50")["model_metadata"]) as metadata:
            candidate = generate_task8_summary("{}", offline=True)
        self.assertEqual(candidate["attempts"], 2)
        self.assertEqual(candidate["model_metadata"], {})
        self.assertEqual(candidate["error_type"], "LLMError")
        self.assertTrue(model.call_args.kwargs["offline"])
        metadata.assert_not_called()
        _, grounding = self.write(lambda data: candidate)
        self.assertEqual(grounding["status"], "fallback")
        self.assertIsNone(grounding["provider"])

    def test_generation_helper_uses_dedicated_prompts_and_current_metadata(self):
        candidate = receipt("50")
        with patch("grounded.grounded_summary", return_value=("50", 1)) as model, patch("llm.last_call_metadata", return_value=candidate["model_metadata"]):
            actual = generate_task8_summary("{}", offline=True)
        self.assertEqual(model.call_args.args, (config.T8_SUMMARY_SYSTEM, config.T8_SUMMARY_INTRO, "{}"))
        self.assertEqual(actual, candidate)

    def test_model_payload_reuses_cache_when_age_or_cache_display_changes(self):
        original = example()
        changed = copy.deepcopy(original)
        changed["top_neighbourhoods"][0]["hotel_price_age_max_seconds"] = 999999
        changed["top_neighbourhoods"][0]["hotel_prices_from_cache"] = False
        self.assertEqual(summary_data(original), summary_data(changed))
        changed["top_neighbourhoods"][0]["median_nightly"] += 1
        self.assertNotEqual(summary_data(original), summary_data(changed))

    def run_refresh(self, candidate_for_month):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        class SavedPlaces:
            warnings = []
            def __init__(self, offline=False):
                assert offline
            def attractions(self):
                return [attraction()]
        def saved_hotels(month):
            row = hotel("Example", 100)
            row.update(check_in=f"2027-{month:02d}-12", check_out=f"2027-{month:02d}-14")
            return {"hotels": [row]}
        def summary(data, offline=False):
            self.assertTrue(offline)
            candidate = candidate_for_month(json.loads(data)["month"])
            write_test_receipt(directory.name, candidate)
            return candidate
        with patch.object(refresh_summaries, "PlacesService", SavedPlaces), patch.object(refresh_summaries, "load_saved_hotels", saved_hotels), patch.object(refresh_summaries, "outlook", return_value=[{"neighbourhood": "ALPHA", "month_avg": 50}]), patch.object(refresh_summaries, "generate_task8_summary", summary), patch("evidence.verify_model_receipt", side_effect=lambda metadata, content=None: verify_receipt(metadata, root=directory.name, content=content)), contextlib.redirect_stdout(io.StringIO()):
            code = refresh_summaries.main(["--months", "3", "7", "--offline", "--output-dir", directory.name])
        status = json.loads((Path(directory.name) / config.T8_REFRESH_STATUS_NAME).read_text())
        return code, status, Path(directory.name)

    def test_refresh_exit_and_two_month_status_require_actual_checked_evidence(self):
        code, status, _ = self.run_refresh(lambda month: receipt("The area has 50 reported incidents."))
        self.assertEqual(code, 0)
        self.assertEqual(status["passed_months"], [3, 7])
        self.assertTrue(status["two_month_requirement_met_in_this_run"])
        self.assertTrue(all(row["grounding"]["from_cache"] for row in status["results"]))

    def test_refresh_fallback_returns_nonzero_and_preserves_both_data_tables(self):
        code, status, directory = self.run_refresh(lambda month: receipt("The area has 50 reported incidents.") if month == 3 else {"summary": None, "attempts": 1, "error_type": "LLMError"})
        self.assertEqual(code, 1)
        self.assertFalse(status["all_requested_passed"])
        self.assertFalse(status["two_month_requirement_met_in_this_run"])
        self.assertEqual(status["passed_months"], [3])
        for name in ("march", "july"):
            self.assertTrue((directory / f"t8_attractions_{name}.csv").exists())
            self.assertTrue((directory / f"t8_neighbourhoods_{name}.csv").exists())


if __name__ == "__main__":
    unittest.main()
