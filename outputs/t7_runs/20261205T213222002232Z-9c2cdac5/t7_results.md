# Task 7: actual application evaluation

Started: 2026-12-05T21:32:22.002232+00:00
Finished: 2026-12-05T21:37:28.312736+00:00
Code commit: 89d33c0e52b8b4a53ad3a1f9a7333e5672ca3b68
Human-label SHA-256: 2db0fe68b5445c055350fd1bc89d44c05b248279475b473319671d43974a6145

Each request starts a new conversation. JSON accuracy compares raw extraction against the human label: strings and preference lists match exactly; numeric int/float representations compare by value; booleans cannot match numbers.
Requests declined before extraction are excluded from extraction accuracy. Numerical-check accuracy includes only attempted checks. Service failures remain in request counts and behavior results; see statuses and individual rows.

Data policy: live sources or exact-request cache. Hotel limit: 20.

| Measure | Passed / evaluated | Percent |
|---|---:|---:|
| exact_json_match | 11 / 17 | 64.71% |
| field_accuracy | 111 / 119 | 93.28% |
| behavior_correct | 20 / 20 | 100.0% |
| follow_up_or_decline_correct | 11 / 11 | 100.0% |
| numerical_check_passed | 9 / 9 | 100.0% |

Requests: 20. Status counts: {"answered": 9, "declined": 3, "follow_up": 8}.
Mean application latency: 15.3028 seconds. Total API calls: 56; mean per request: 2.8.

## Observed failures

- T7-03: extraction mismatch: preferences.
- T7-05: extraction mismatch: preferences.
- T7-07: extraction mismatch: month, preferences.
- T7-12: extraction mismatch: preferences.
- T7-16: extraction mismatch: check_in, month.
- T7-20: extraction mismatch: preferences.

Full responses, exact supporting data, model receipts and timestamps are in the conversations folder. The frozen labels preserve the expectations used in this run. These results measure this request set and these cached/live conditions; they do not guarantee future model or source behavior.
