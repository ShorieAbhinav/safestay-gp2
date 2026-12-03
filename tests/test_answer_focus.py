"""Synthetic task-focus and nearby-quote comparison regressions."""
from datetime import date
from copy import deepcopy

import pandas as pd

import assistant
import facts


def test_month_follow_up_retains_the_actual_museum_question_for_the_summary(monkeypatch):
    monkeypatch.setattr(assistant, "current_date", lambda: date(2026, 12, 3))
    state = assistant.new_conversation(scope="unit_test")
    fields = dict(city="Chicago", check_in=None, nights=None, guests=None,
                  max_price_per_night=350, month=None, preferences=["museums"])
    first_question = "Which Chicago neighbourhood is best for museums under $350 a night?"
    assistant.process_message(state, first_question, extractor=lambda *args: dict(fields), persist=False)
    fields["month"] = 3
    received = []
    answer = assistant.process_message(state, "March", extractor=lambda *args: dict(fields),
        runner=lambda *args, **kwargs: {"facts": {"top_neighbourhoods": [{"neighbourhood": "Fixture area"}]}},
        summarizer=lambda data: (received.append(data) or "Fixture area has museum options.", 1), persist=False)
    assert answer["status"] == "answered"
    assert received[0]["answer_focus"]["recent_user_messages"] == [first_question, "March"]
    assert received[0]["answer_focus"]["intent"] == "neighbourhoods"


def test_nearby_comparison_counts_cheaper_quotes_and_respects_budget(monkeypatch):
    rows = [dict(hotel_key=key, hotel=name, lat=0, lon=0.001*i, neighbourhood="A",
                 cheapest_nightly=price, cheapest_site="Synthetic site", total_stay=price*2 if price else None,
                 check_in="2027-03-12", check_out="2027-03-14", guests=2, currency="USD",
                 retrieved_at="2026-12-02T10:00:00+00:00", prices_by_site=[])
            for i,(key,name,price) in enumerate([
                ("reference","Chosen fixture",200),("cheap","Cheaper fixture",80),
                ("over-budget","Over budget fixture",180),("missing","No quote fixture",None)])]
    result = {"hotels": rows, "query": {}, "sources": [], "warnings": [],
              "cheapest": rows[1], "cheapest_outside_top5": None}
    class Service:
        def __init__(self, **kwargs): pass
        def search(self, *args, **kwargs): return deepcopy(result)
    monkeypatch.setattr(facts, "HotelService", Service)
    monthly = pd.DataFrame([dict(neighbourhood="A",month_avg=10,persons_avg=2,property_avg=5,
                                overall_avg=10,share_pct=100,seasonal_ratio=1)])
    monkeypatch.setattr(facts, "outlook", lambda month: monthly)
    request = dict(city="Chicago", month=3, check_in="2027-03-12", nights=2, guests=2,
                   max_price_per_night=100, preferences=["Chosen fixture"])
    answer = facts.run_tasks("nearby", request, offline=True)
    comparison = answer["facts"]["nearby_price_comparison"]
    assert comparison["cheaper_count"] == 2
    assert comparison["cheaper_within_budget_count"] == 1
    assert comparison["cheapest_cheaper_within_budget"]["hotel"] == "Cheaper fixture"
    request["preferences"] = ["Cheaper fixture"]
    comparison = facts.run_tasks("nearby", request, offline=True)["facts"]["nearby_price_comparison"]
    assert comparison["cheaper_within_budget_count"] == 0
    assert comparison["cheapest_cheaper_within_budget"] is None
