"""Record and verify actual Task 5 conversations, including demo follow-ups."""
from __future__ import annotations

import argparse
import calendar
import json
import os
from datetime import datetime, timezone

import config
from assistant import export_transcripts, new_conversation, process_message
from evidence import verify_conversation
from hotels import validate_stay


def run_acceptance(check_in, nights, guests, budget, *, offline=False, data_offline=True):
    arrival, _ = validate_stay(check_in, nights, guests, budget)
    if not offline and not os.environ.get("GROQ_API_KEY"):
        raise ValueError("Set GROQ_API_KEY in your local .env first. No conversations were fabricated.")
    context = {"check_in": arrival.isoformat(), "month_name": calendar.month_name[arrival.month],
               "nights": nights, "guests": guests, "budget": budget}
    outcomes = []
    for index, scenario in enumerate(config.T5_ACCEPTANCE_SCENARIOS, 1):
        state = new_conversation()
        state["recording_origin"] = "scripted_acceptance_actual_provider_or_cache"
        state["acceptance_scenario"] = scenario["name"]
        print(f"Conversation {index}: {scenario['name']}", flush=True)
        for template in scenario["messages"]:
            reply = process_message(state, template.format(**context), offline=offline, data_offline=data_offline)
            print(f"  {reply['status']}", flush=True)
            if reply["status"] == "service_unavailable":
                break
        result = verify_conversation(state, expected_statuses=scenario["statuses"], expected_intents=scenario["intents"])
        result["scenario"] = scenario["name"]
        outcomes.append(result)
    passed = all(item["passed"] for item in outcomes)
    report = {"schema_version": config.MODEL_EVIDENCE_SCHEMA_VERSION,
              "recorded_at": datetime.now(timezone.utc).isoformat(),
              "scope": "Actual application execution; not the hand-labelled Task 7 evaluation.",
              "data_policy": "exact saved source responses" if data_offline else "live or cached sources",
              "model_policy": "exact cached model responses only" if offline else "main model live or exact cached responses",
              "passed": passed, "query": context, "scenarios": outcomes,
              "transcripts_written": False}
    if passed:
        export_transcripts(conversation_ids=[item["conversation_id"] for item in outcomes])
        report["transcripts_written"] = True
    config.T5_ACCEPTANCE_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.T5_ACCEPTANCE_FILE.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-in", required=True)
    parser.add_argument("--nights", type=int, default=2)
    parser.add_argument("--guests", type=int, default=2)
    parser.add_argument("--budget", type=float, default=config.APP_DEFAULT_BUDGET)
    parser.add_argument("--offline", action="store_true", help="Replay exact cached model and data responses; make no HTTP calls.")
    parser.add_argument("--data-online", action="store_true", help="Allow source API requests; default reuses the included dated source cache.")
    args = parser.parse_args()
    try:
        result = run_acceptance(args.check_in, args.nights, args.guests, args.budget,
                                offline=args.offline, data_offline=not args.data_online)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Verified {sum(item['passed'] for item in result['scenarios'])}/{len(result['scenarios'])} conversations.")
    print(f"Evidence status: {config.T5_ACCEPTANCE_FILE}")
    if not result["passed"]:
        print("Some scenarios are incomplete. Actual attempt logs are preserved; no successful transcript was fabricated.")
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
