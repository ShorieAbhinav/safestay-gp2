# Task 7 evaluation — Abhinav

The handout requires at least twenty requests, including Appendix B plus team-written cases. A team member must write the expected seven JSON fields by hand before execution. The existing twenty-request worksheet is AI-proposed; disclose that origin and any earlier development exposure. It currently has no human labels.

1. Open `docs/T7_Label_Worksheet.html` in a browser. Enter your name and personally fill each request's expected fields and behavior. Save every case, then export `Team53-T7-labels.json`. The page supplies no expected answers or model calls. Its seven inputs format your entries as JSON and record the actual save time. You can instead edit a copy of `docs/FINAL_HANDOFF/task7_proposed_requests_to_label.json` by hand, including the labeler and timezone-aware timestamp for each case.
2. Check labels without executing any requests:

   `python src/t7_evaluate.py --labels /path/to/Team53-T7-labels.json --validate-only`

3. Set your keys in the local ignored `.env`, or pass `--env-file /path/to/.env`. Run the actual application:

   `python src/t7_evaluate.py --labels /path/to/Team53-T7-labels.json --hotel-limit 20`

   A hotel limit of 20 matches the bounded demo inventory; record that limit in the report. Omit it to use the configured full inventory. Sources and the model use live requests or exact-request caches. `--source-cache-only` prohibits fresh source requests but still permits model calls; disclose that condition if used. No other stay's hotel quotes are substituted.

Every request starts a fresh conversation. Incomplete, duplicate, insufficient or postdated labels stop the runner before any application calls. Each completed run creates a new directory under `outputs/t7_runs`; no earlier run is overwritten. Frozen original label bytes and their SHA-256, runtime source hashes, the Git commit and policies are saved before execution. Conversations and individual rows are saved as each case finishes, so an interrupted run retains its actual evidence.

The completed folder contains `t7_evaluation.csv`, `t7_metrics.json`, `t7_results.md`, `human_labels_frozen.json` and `conversations/`. The CSV retains the raw and validated extractions, per-field matches, behavior and numerical-check outcomes, attempts, latency, network API calls, cache deltas and provider receipt checks. Copy the completed run's CSV to `outputs/t7_evaluation.csv` for final packaging, preserving any earlier CSV first; include the supporting run folder and API cache. Add its actual results table and failure analysis to the group report.

Extraction is compared with raw model JSON, including deliberately invalid dates or budgets which should trigger validation. Strings and preference lists match exactly (including list order); numeric int/float representations compare by value, with booleans distinct from numbers. Requests declined before extraction are excluded from extraction accuracy. Failed extraction attempts count as failures. Numerical-check accuracy includes only checks that actually ran; service failures stay visible in status counts and behavior results. Report denominators, latency, API calls and cache policy together. Inspect the individual conversations before drawing a cause from a mismatch.

Cases T7-04, T7-12, T7-19 and T7-20 previously exposed numerical grounding or routing issues. The code fixes and synthetic regression tests do not establish new live evaluation outcomes. The actual T7 run remains pending until the personally written labels are supplied.
