"""Synthetic regressions for oversized input and Windows subprocess encoding."""
from copy import deepcopy
import json

import config
import finish_sarah
from model_context import compact_model_context
from numcheck import numbers_ok


def comparison():
    query = {"currency": "USD", "check_in": "2027-03-12", "check_out": "2027-03-14", "guests": 2}
    row = dict(query, hotel="Synthetic hotel", cheapest_nightly=117, cheapest_site="Synthetic site",
               total_stay=234, distance_km=0.45, retrieved_at="2026-12-02T10:21:50.159+00:00",
               price_note="Provider quote; taxes and mandatory fees are not confirmed.",
               prices_by_site=[{"site": "Synthetic site " + str(i), "rate": 117 + i} for i in range(50)])
    return {"hotel_query": query, "nearby": [dict(row, hotel="Synthetic hotel " + str(i)) for i in range(10)],
            "sources": {"incidents": "Synthetic incident source", "places": {
                "hotel_price_retrieved_at": [f"2026-12-02T10:21:{i:02d}+00:00" for i in range(60)]}},
            "limitations": ["Synthetic hotel: Offline mode: using an expired cached response.",
                            "Hotel comparisons cover fetched inventory only.",
                            "No quote was available for a separate hotel."]}


def test_large_comparison_keeps_all_rows_prices_and_stay_identity():
    source = comparison()
    original = deepcopy(source)
    compact = compact_model_context(source, threshold=18000)
    assert source == original
    assert len(compact["nearby"]) == len(source["nearby"])
    assert compact["hotel_query"] == source["hotel_query"]
    for before, after in zip(source["nearby"], compact["nearby"]):
        for field in ("hotel", "cheapest_nightly", "cheapest_site", "total_stay", "distance_km", "retrieved_at"):
            assert after[field] == before[field]
    assert len(json.dumps(compact)) < len(json.dumps(source)) / 2
    assert "No quote was available for a separate hotel." in compact["limitations"]
    assert source["nearby"][0]["price_note"] in compact["quote_notes"]
    assert numbers_ok("The nightly quote is 117.", compact) == (True, [])
    assert numbers_ok("The nightly quote is 999999.", compact) == (False, [999999.0])


def test_exceptional_stay_fields_are_preserved_and_price_changes_change_context():
    source = comparison()
    source["nearby"][0].update(check_in="2027-03-13", guests=3, currency="EUR")
    first = compact_model_context(source, threshold=1)
    assert first["nearby"][0]["check_in"] == "2027-03-13"
    assert first["nearby"][0]["guests"] == 3
    assert first["nearby"][0]["currency"] == "EUR"
    source["nearby"][0]["cheapest_nightly"] = 118
    assert compact_model_context(source, threshold=1) != first


def test_small_context_remains_exactly_unchanged():
    source = {"rate": 117, "retrieved_at": "2026-12-02T10:21:50.159+00:00"}
    assert compact_model_context(source, threshold=18000) == source


def test_retrieval_range_does_not_remove_selected_quote_receipts():
    source = comparison()
    compact = compact_model_context(source, threshold=1)
    stamps = source["sources"]["places"]["hotel_price_retrieved_at"]
    assert compact["sources"]["places"]["hotel_price_retrieved_at"] == [min(stamps), max(stamps)]
    assert compact["nearby"][0]["retrieved_at"] == source["nearby"][0]["retrieved_at"]


def test_child_output_is_utf8_even_if_inherited_pipe_encoding_is_cp1252(monkeypatch, tmp_path):
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    monkeypatch.setenv("PYTHONUTF8", "0")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    log = tmp_path / "outputs" / "finish.log"
    monkeypatch.setattr(config, "SARAH_LAUNCHER_LOG", log)
    child = tmp_path / "unicode_child.py"
    child.write_text('print("\\u2011\\u202f")\n', encoding="ascii")
    result = finish_sarah.run_step("Synthetic Unicode regression", [str(child)])
    assert result["returncode"] == 0
    assert "\u2011\u202f" in log.read_text(encoding="utf-8")
