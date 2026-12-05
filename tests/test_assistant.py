from datetime import date
import json

import pytest

import assistant
import grounded
import llm
import cache


def request(**changes):
    value = {"city": "Chicago", "check_in": "2027-03-12", "nights": 2,
             "guests": 2, "max_price_per_night": 150, "month": 3,
             "preferences": []}
    value.update(changes)
    return value


def empty(**changes):
    return request(check_in=None, nights=None, guests=None,
                   max_price_per_night=None, month=None, **changes)


@pytest.fixture(autouse=True)
def fixed_date(monkeypatch):
    monkeypatch.setattr(assistant, "current_date", lambda: date(2026, 12, 2))


@pytest.mark.parametrize("field,value", [
    ("nights", True), ("nights", 0), ("nights", 2.5), ("guests", False),
    ("guests", "2"), ("month", 13), ("month", 0), ("month", True),
    ("max_price_per_night", float("nan")), ("max_price_per_night", float("inf")),
    ("max_price_per_night", True), ("max_price_per_night", -1),
    ("check_in", "2027-02-30"), ("check_in", "2026-12-02"),
    ("check_in", "2026-01-01"), ("check_in", "2029-03-12"),
    ("check_in", "20270312"), ("preferences", "museum"),
    ("preferences", [123]), ("city", ""),
])
def test_invalid_request_values_are_rejected(field, value):
    with pytest.raises(ValueError):
        assistant.validate_request(request(**{field: value}))


def test_exact_schema_date_month_consistency_and_preference_normalization():
    with pytest.raises(ValueError):
        assistant.validate_request(request(extra="not allowed"))
    incomplete = request()
    incomplete.pop("guests")
    with pytest.raises(ValueError):
        assistant.validate_request(incomplete)
    with pytest.raises(ValueError):
        assistant.validate_request(request(month=7))
    result = assistant.validate_request(request(month=None, preferences=[" museum ", "museum", ""]))
    assert result["month"] == 3 and result["preferences"] == ["museum"]


def test_missing_fields_prevent_runner_and_survive_next_turn():
    state = assistant.new_conversation(scope="unit_test")
    first = request(nights=None, guests=None)
    result = assistant.process_message(state, "Find a Chicago hotel under $150 from March 12, 2027.",
        extractor=lambda *_: first, runner=lambda *_args, **_kwargs: pytest.fail("Missing fields reached runner"), persist=False)
    assert result["status"] == "follow_up"
    assert "adult guests" in result["content"] and "number of nights" in result["content"]
    assert state["details"]["check_in"] == "2027-03-12"
    captured = []
    def run(intent, fields, **kwargs):
        captured.append((intent, fields, kwargs))
        return {"facts": {"nightly_price": 125}, "tables": {"hotels": [{"price": 125}]}}
    follow = {field: None for field in assistant.config.REQUEST_FIELDS}
    follow.update(nights=2, guests=2, preferences=[])
    result = assistant.process_message(state, "Two nights and two adults.", extractor=lambda *_: follow,
        runner=run, summarizer=lambda facts: ("The nightly price is $125.", 1), persist=False)
    assert result["status"] == "answered"
    assert captured[0][1]["check_in"] == "2027-03-12"
    assert captured[0][1]["max_price_per_night"] == 150
    assert len(state["messages"]) == 4
    assert not state["awaiting"]


def test_ambiguous_replacement_date_does_not_reuse_old_date():
    state = assistant.new_conversation(scope="unit_test")
    state.update(details=request(), intent="hotels", awaiting=True)
    result = assistant.process_message(state, "Next weekend instead.",
        extractor=lambda *_: request(check_in=None, month=None),
        runner=lambda *_args, **_kwargs: pytest.fail("Ambiguous date ran"), persist=False)
    assert result["status"] == "follow_up"
    assert state["details"]["check_in"] is None


@pytest.mark.parametrize("text", ["Show cheaper ones nearby.", "Show alternatives.", "Any nearby?"])
def test_nearby_continuation_after_completed_search_preserves_request(text):
    state = assistant.new_conversation(scope="unit_test")
    prior_hotels = {"reference_hotel": "fixture-hotel"}
    state.update(details=request(), intent="hotels", awaiting=False, hotel_result=prior_hotels)
    fields = {field: None for field in assistant.config.REQUEST_FIELDS}
    fields["preferences"] = []
    captured = []
    def run(intent, extracted, **kwargs):
        captured.append((intent, extracted, kwargs.get("previous_hotels")))
        return {"facts": {"nightly_price": 100}, "tables": {"nearby": [{"price": 100}]}}
    result = assistant.process_message(state, text, extractor=lambda *_: fields, runner=run,
        summarizer=lambda _: ("The nearby nightly price is $100.", 1), persist=False)
    assert result["status"] == "answered" and result["intent"] == "nearby"
    assert captured[0][1] == request()
    assert captured[0][2] is prior_hotels


@pytest.mark.parametrize("text", [
    "Find two rooms in Chicago for 2027-04-15, three nights, four adults, under $275 per room.",
    "Find 2 rooms in Chicago for 2027-04-15, 3 nights, 4 adults, under $275 per room.",
    "Two rooms, four adults.",
])
def test_multiple_rooms_reaches_occupancy_follow_up_and_can_be_corrected(text):
    state = assistant.new_conversation(scope="unit_test")
    fields = request(check_in="2027-04-15", nights=3, guests=4,
                     max_price_per_night=275, month=4, preferences=["two rooms"])
    first = assistant.process_message(state, text, extractor=lambda *_: fields,
        runner=lambda *_a, **_k: pytest.fail("Multiple-room pricing reached runner"), persist=False)
    assert first["intent"] == "hotels" and first["status"] == "follow_up"
    assert "single room" in first["content"] and "multiple-room pricing" in first["content"]
    assert state["awaiting"] and state["details"]["guests"] == 4

    partial = {key: None for key in assistant.config.REQUEST_FIELDS}
    partial.update(guests=2, preferences=[])
    captured = []
    def run(intent, extracted, **kwargs):
        captured.append((intent, extracted))
        return {"facts": {}, "tables": {}}
    second = assistant.process_message(state, "Search one room for two adults instead.",
        extractor=lambda *_: partial, runner=run,
        summarizer=lambda _: ("Please compare the hotel quotes.", 1), persist=False)
    assert second["status"] == "answered" and not state["awaiting"]
    assert captured == [("hotels", request(check_in="2027-04-15", nights=3, guests=2,
                                         max_price_per_night=275, month=4))]


def test_explicit_nearby_museums_keeps_places_intent():
    assert assistant.classify_intent("What museums are nearby?", previous="hotels") == "places"


@pytest.mark.parametrize("text", ["What is the safest hotel in Miami?", "Write my Python homework.",
                                  "What is the best time to buy stocks?"])
def test_out_of_scope_needs_no_llm_or_data(text):
    state = assistant.new_conversation(scope="unit_test")
    result = assistant.process_message(state, text,
        extractor=lambda *_: pytest.fail("Unneeded LLM call"),
        runner=lambda *_args, **_kwargs: pytest.fail("Out-of-scope ran"), persist=False)
    assert result["status"] == "declined"


def test_unlisted_city_from_extractor_declines_without_data():
    result = assistant.process_message(assistant.new_conversation(scope="unit_test"), "Hotels in Austin?",
        extractor=lambda *_: request(city="Austin"),
        runner=lambda *_args, **_kwargs: pytest.fail("Wrong city ran"), persist=False)
    assert result["status"] == "declined"


def test_home_city_mention_does_not_override_chicago_destination():
    result = assistant.process_message(assistant.new_conversation(scope="unit_test"),
        "I'm from Miami and want a hotel in Chicago.", extractor=lambda *_: request(),
        runner=lambda *_args, **_kwargs: {"facts": {}, "tables": {}},
        summarizer=lambda _: ("Please compare the result tables.", 1), persist=False)
    assert result["status"] == "answered"


@pytest.mark.parametrize("text,intent", [("Which areas had the most reported incidents in July?", "outlook"),
    ("What are the best places to visit in July?", "places"),
    ("When is the best month to visit Chicago?", "best_months")])
def test_nonhotel_intents_do_not_demand_booking_fields(text, intent):
    seen = []
    fields = {"city": "Chicago", "check_in": None, "nights": None, "guests": None,
              "max_price_per_night": None, "month": 7 if intent != "best_months" else None, "preferences": []}
    def run(kind, extracted, **kwargs):
        seen.append(kind)
        return {"facts": {"count": 30}, "tables": {"data": []}}
    result = assistant.process_message(assistant.new_conversation(scope="unit_test"), text,
        extractor=lambda *_: fields, runner=run, summarizer=lambda _: ("There are 30 records.", 1), persist=False)
    assert result["status"] == "answered" and seen == [intent]


def test_invalid_extraction_never_reaches_runner():
    result = assistant.process_message(assistant.new_conversation(scope="unit_test"), "Find a Chicago hotel.",
        extractor=lambda *_: request(guests=True),
        runner=lambda *_args, **_kwargs: pytest.fail("Invalid fields reached runner"), persist=False)
    assert result["status"] == "follow_up"


def test_blank_message_asks_for_input_without_external_calls():
    result = assistant.process_message(assistant.new_conversation(scope="unit_test"), "   ",
        extractor=lambda *_: pytest.fail("Blank message called the LLM"),
        runner=lambda *_args, **_kwargs: pytest.fail("Blank message ran data tasks"), persist=False)
    assert result["status"] == "follow_up" and result["api_calls"] == 0


def test_number_check_failure_shows_tables_without_fabricated_narrative():
    state = assistant.new_conversation(scope="unit_test")
    result = assistant.process_message(state, "Find a Chicago hotel.", extractor=lambda *_: request(),
        runner=lambda *_args, **_kwargs: {"facts": {"price": 120}, "tables": {"hotels": [{"price": 120}]}},
        summarizer=lambda _: ("The hotel costs $999.", 1), persist=False)
    assert result["status"] == "table_only"
    assert "999" not in result["content"]
    assert state["last_tables"]["hotels"][0]["price"] == 120


def test_summary_service_failure_retains_current_tables(monkeypatch):
    state = assistant.new_conversation(scope="unit_test")
    state["last_tables"] = {"old": [{"price": 999}]}
    def fail(*args, **kwargs):
        error = llm.LLMError("Model service unavailable.")
        error.summary_attempts = 1
        raise error
    monkeypatch.setattr(assistant, "grounded_summary", fail)
    result = assistant.process_message(state, "Find a Chicago hotel.", extractor=lambda *_: request(),
        runner=lambda *_args, **_kwargs: {"facts": {"price": 100}, "tables": {"current": [{"price": 100}]}}, persist=False)
    assert result["status"] == "service_unavailable"
    assert state["last_tables"] == {"current": [{"price": 100}]}
    assert result["summary_attempts"] == 1
    assert "tables are still available" in result["content"]


def test_new_conversation_has_no_shared_state():
    first, second = assistant.new_conversation(), assistant.new_conversation()
    first["details"]["preferences"].append("museum")
    first["messages"].append({"role": "user", "content": "test"})
    assert first["id"] != second["id"]
    assert second["details"]["preferences"] == [] and second["messages"] == []


def test_offline_propagates_to_extraction_facts_and_summary(monkeypatch):
    seen = []
    def extract(*args, **kwargs):
        seen.append(("extract", kwargs.get("offline")))
        return request()
    def summary(*args, **kwargs):
        seen.append(("summary", kwargs.get("offline")))
        return "The price is $100.", 1
    def run(*args, **kwargs):
        seen.append(("facts", kwargs.get("offline")))
        return {"facts": {"price": 100}, "tables": {}}
    monkeypatch.setattr(assistant, "chat_json", extract)
    monkeypatch.setattr(assistant, "grounded_summary", summary)
    result = assistant.process_message(assistant.new_conversation(scope="unit_test"), "Find a Chicago hotel.",
                                       runner=run, offline=True, persist=False)
    assert result["status"] == "answered"
    assert seen == [("extract", True), ("facts", True), ("summary", True)]


@pytest.mark.parametrize("invalid,source,corrected", [
    ("The price is $999.", '{"price":120}', "The price is $120."),
    ("The nightly price is $125.", '{"price":124.75}', "The nightly price is $124.75."),
    ("The total is $249.5.", '{"nightly_price":124.75,"nights":2}', "The nightly price is $124.75."),
    ("The average is $125.", '{"rates":[100,150]}', "The quotes are $100 and $150."),
    ("The difference is $50.", '{"rates":[100,150]}', "The quotes are $100 and $150."),
])
def test_grounded_retries_and_only_source_numbers_are_allowed(monkeypatch, invalid, source, corrected):
    replies = iter([invalid, corrected])
    calls = []
    def model(system, user, **kwargs):
        calls.append((user, kwargs))
        return next(replies)
    monkeypatch.setattr(grounded, "chat", model)
    result = grounded.grounded_summary("Rules", "Question", source, tries=2, offline=True)
    assert result == (corrected, 2)
    retry_prompt = calls[1][0]
    assert "Copy the exact value from VERIFIED DATA or omit the number." in retry_prompt
    assert "Never round, add decimals, or compute totals, averages, or differences." in retry_prompt
    assert source in retry_prompt and calls[1][1]["offline"] is True


def test_grounded_exhaustion_returns_no_summary(monkeypatch):
    monkeypatch.setattr(grounded, "chat", lambda *_args, **_kwargs: "The price is $999.")
    assert grounded.grounded_summary("Rules", "Question", '{"price":120}', tries=2) == (None, 2)


def test_missing_api_key_uses_only_cache_and_never_unauthorized_http(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    calls = []
    def saved(*args, **kwargs):
        calls.append(kwargs)
        return {"data": {"choices": [{"message": {"content": "Cached model answer"}}]},
                "from_cache": True, "retrieved_at": "2026-12-02T00:00:00+00:00", "age_seconds": 1, "stale": False}
    monkeypatch.setattr(llm, "request_json", saved)
    assert llm.chat("system", "user") == "Cached model answer"
    assert calls[0]["offline"] is True and calls[0]["headers"] == {}
    assert llm.last_call_metadata()["from_cache"] is True


def test_missing_api_key_and_cache_reports_setup_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    def missing(*args, **kwargs):
        assert kwargs["offline"] is True
        raise cache.CacheUnavailableError("Offline miss")
    monkeypatch.setattr(llm, "request_json", missing)
    with pytest.raises(llm.LLMError, match="not configured"):
        llm.chat("system", "uncached")


def test_export_excludes_unit_tests_and_keeps_complete_actual_conversations(tmp_path):
    tested = assistant.new_conversation(scope="unit_test")
    tested["messages"] = [{"role": "assistant", "content": "Synthetic text"}]
    actual = assistant.new_conversation(scope="live_application")
    actual["messages"] = [{"role": "user", "content": "Actual question"},
                          {"role": "assistant", "content": "Actual answer", "status": "declined"}]
    (tmp_path / "tested.json").write_text(json.dumps(tested))
    (tmp_path / "actual.json").write_text(json.dumps(actual))
    output = assistant.export_transcripts(tmp_path, tmp_path / "transcripts.md").read_text()
    assert "Actual question" in output and "Actual answer" in output
    assert "Synthetic text" not in output


def test_neighbourhood_budget_request_only_needs_missing_month():
    state = assistant.new_conversation(scope="unit_test")
    fields = {"city": "Chicago", "check_in": None, "nights": None, "guests": None,
              "max_price_per_night": 200, "month": None, "preferences": ["museums"]}
    first = assistant.process_message(state,
        "Which neighbourhood is best to stay in for museums, under $200 a night?",
        extractor=lambda *_: fields, runner=lambda *_a, **_k: pytest.fail("Missing month ran"), persist=False)
    assert first["intent"] == "neighbourhoods" and first["status"] == "follow_up"
    assert "month" in first["content"] and "check-in" not in first["content"]
    partial = {key: None for key in assistant.config.REQUEST_FIELDS}
    partial.update(month=7, preferences=[])
    captured = []
    def run(intent, extracted, **kwargs):
        captured.append((intent, extracted))
        return {"facts": {"reference_quote_context": True, "month": 7, "budget": 200}, "tables": {}}
    second = assistant.process_message(state, "July.", extractor=lambda *_: partial,
        runner=run, summarizer=lambda _: ("Please compare the dated reference quotes.", 1), persist=False)
    assert second["status"] == "answered"
    assert captured[0][1]["max_price_per_night"] == 200
    assert captured[0][1]["check_in"] is None
    assert captured[0][1]["preferences"] == ["museums"]


def test_partial_specific_neighbourhood_stay_asks_remaining_stay_fields():
    fields = request(nights=None, guests=None)
    result = assistant.process_message(assistant.new_conversation(scope="unit_test"),
        "Which neighbourhood should I stay in near museums for my March 12, 2027 trip?",
        extractor=lambda *_: fields, runner=lambda *_a, **_k: pytest.fail("Incomplete stay ran"), persist=False)
    assert result["status"] == "follow_up"
    assert "number of nights" in result["content"] and "adult guests" in result["content"]


def test_extraction_request_is_stable_across_days_but_validation_remains_current(monkeypatch):
    captured = []
    monkeypatch.setattr(assistant, "chat_json", lambda _system, user, *_a, **_k: captured.append(user) or request())
    details = assistant.new_conversation()["details"]
    assistant.extract_request("Hotels from 2027-03-12, two nights, two adults, under $150.", details)
    monkeypatch.setattr(assistant, "current_date", lambda: date(2026, 12, 3))
    assistant.extract_request("Hotels from 2027-03-12, two nights, two adults, under $150.", details)
    assert captured[0] == captured[1] and "today" not in json.loads(captured[0])
    monkeypatch.setattr(assistant, "current_date", lambda: date(2027, 3, 12))
    with pytest.raises(ValueError, match="future"):
        assistant.validate_request(request())


def test_grounding_removes_only_volatile_display_metadata():
    base = {"hotel_query": {"check_in": "2027-03-12", "guests": 2},
            "hotel": {"price": 100, "retrieved_at": "2026-12-02T10:00:00+00:00",
                      "from_cache": False, "stale": False, "age_seconds": 0},
            "limitations": ["Taxes are unconfirmed."]}
    cached = json.loads(json.dumps(base))
    cached["hotel"].update(from_cache=True, stale=True, age_seconds=999)
    cached["limitations"].append("Offline mode: using a saved response.")
    assert assistant.grounding_evidence(base) == assistant.grounding_evidence(cached)
    assert assistant.grounding_evidence(cached)["hotel"]["retrieved_at"] == base["hotel"]["retrieved_at"]
    cached["hotel"]["price"] = 101
    assert assistant.grounding_evidence(base) != assistant.grounding_evidence(cached)


def test_extraction_metadata_and_raw_invalid_fields_survive_validation(monkeypatch):
    monkeypatch.setattr(assistant, "extract_request", lambda *_a, **_k: request(guests=0))
    monkeypatch.setattr(assistant, "last_call_metadata", lambda: {"provider": "groq", "call_id": "fixture-extraction"})
    result = assistant.process_message(assistant.new_conversation(scope="unit_test"), "Find a Chicago hotel.",
        runner=lambda *_a, **_k: pytest.fail("Invalid fields ran"), persist=False)
    assert result["status"] == "follow_up"
    assert result["raw_extraction"]["guests"] == 0
    assert result["extracted"] is None
    assert result["extraction_metadata"]["call_id"] == "fixture-extraction"
    assert result["summary_metadata"] == {} and result["numerical_check_passed"] is None


def test_invalid_json_raw_response_is_recorded(monkeypatch):
    def invalid(*_args, **_kwargs):
        raise llm.LLMJSONError("Invalid JSON response.", '{"city":', {"provider": "groq", "call_id": "fixture-invalid"})
    monkeypatch.setattr(assistant, "extract_request", invalid)
    result = assistant.process_message(assistant.new_conversation(scope="unit_test"), "Find a Chicago hotel.", persist=False)
    assert result["status"] == "follow_up"
    assert result["extraction_raw_response"] == '{"city":'
    assert result["extraction_metadata"]["call_id"] == "fixture-invalid"


def test_live_model_can_use_offline_data_with_separate_phase_evidence(monkeypatch):
    seen = []
    metadata = iter([{"provider": "groq", "call_id": "extract"}, {"provider": "groq", "call_id": "answer"}])
    monkeypatch.setattr(assistant, "last_call_metadata", lambda: next(metadata))
    def extract(*args, **kwargs):
        seen.append(("model-extract", kwargs["offline"]))
        return request()
    def summary(*args, **kwargs):
        seen.append(("model-summary", kwargs["offline"]))
        return "The nightly quote is $100.", 1
    def run(*args, **kwargs):
        seen.append(("data", kwargs["offline"]))
        return {"facts": {"price": 100, "age_seconds": 123, "from_cache": True},
                "tables": {"hotels": [{"price": 100, "retrieved_at": "2026-12-02T10:00:00+00:00"}]}}
    monkeypatch.setattr(assistant, "extract_request", extract)
    monkeypatch.setattr(assistant, "grounded_summary", summary)
    result = assistant.process_message(assistant.new_conversation(scope="unit_test"), "Find a Chicago hotel.",
        runner=run, offline=False, data_offline=True, persist=False)
    assert seen == [("model-extract", False), ("data", True), ("model-summary", False)]
    assert result["extraction_metadata"]["call_id"] == "extract"
    assert result["summary_metadata"]["call_id"] == "answer"
    assert result["llm_metadata"]["call_id"] == "answer"
    assert result["numerical_check_passed"] is True
    assert result["grounding_evidence"] == {"price": 100}
    assert result["facts"]["age_seconds"] == 123 and result["tables"]["hotels"]
    assert len(result["grounding_evidence_sha256"]) == 64


def test_export_only_requested_conversations_and_rejects_missing_ids(tmp_path):
    ids = []
    for word in ("include", "exclude"):
        state = assistant.new_conversation()
        state["messages"] = [{"role": "user", "content": word},
                             {"role": "assistant", "content": word + " reply", "status": "declined"}]
        (tmp_path / (state["id"] + ".json")).write_text(json.dumps(state))
        ids.append(state["id"])
    output = assistant.export_transcripts(tmp_path, tmp_path / "selected.md", conversation_ids=[ids[0]]).read_text()
    assert "include reply" in output and "exclude reply" not in output
    with pytest.raises(ValueError, match="missing or incomplete"):
        assistant.export_transcripts(tmp_path, tmp_path / "bad.md", conversation_ids=["absent"])
