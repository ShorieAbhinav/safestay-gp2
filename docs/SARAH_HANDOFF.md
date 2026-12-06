# Sarah's SafeStay integration handoff

Group 53 · Chicago · CS4371 Group Project 2

This work is built against Abhinav's supplied `safestay-gp2-main.zip` and its `CONVENTIONS.md`. The original Task 1 and Task 2 output files are retained. Use `python src/submission_check.py` for the current evidence checklist after running the tasks. A runnable application does not by itself establish that all group submission requirements have been met.

## Ownership and compatibility

| Area | Agreed owner | Integration notes |
|---|---|---|
| Tasks 1, 2, 3, 6, 7 | Abhinav | The uploaded snapshot includes Task 1 and Task 2 code/results. It does not include completed Task 3 or Task 7 results. |
| Tasks 4, 5, 8 | Sarah | Hotel API, attractions, custom geography, shared cache, local Streamlit interface, and corresponding report sections. |
| `src/best_months.py` | Abhinav's Task 6; integration helper supplied with Sarah's work | Implements the agreed `best_months()` interface so the app can use the real temperature and incident tables. Review together before integrating with any newer Task 6 work. |
| Final report, disclosure, README, demo and archive | Both | The team must merge final evidence, complete the AI appendix, include every development chat PDF, and attend the demo. |

Keep the conventions intact when merging:

- Neighbourhood identifiers are the **uppercase Chicago community names**, not the numeric community-area IDs.
- Months are integers from 1 through 12; temperatures use degrees Fahrenheit and distances use kilometres.
- `cached_json(key_parts, fetch)` and `cached_get(url, params=None, headers=None)` keep the tuple interface `(data, retrieved_at, from_cache)` required by Abhinav's modules.
- Geometry uses GeoJSON longitude/latitude order for ray casting; haversine accepts latitude/longitude pairs in its documented argument order.
- `find_hotels(check_in, nights, guests, max_price, month)` preserves the agreed hotel columns. A missing quote is unavailable, not a zero-dollar room.
- The main model remains Groq `openai/gpt-oss-120b` at temperature zero. Provider credentials belong in local environment variables or the ignored `.env` file, never a chat field or the repository.
- The project runs locally with `streamlit run app.py`; the rubric prohibits public deployment.

## Verified source data

The checks in `outputs/data_verification.json` describe validation of the supplied files, **not an independent rerun of Abhinav's Spark pipeline**. SHA-256 hashes identify the exact supplied inputs.

| Check | Observed result |
|---|---:|
| Processed neighbourhood-month rows | 2,772 |
| Distinct community areas | 77 |
| Historical incident years | 2022–2024 |
| Calendar months represented for every area/year | 12 |
| Duplicate neighbourhood/year/month keys | 0 |
| Missing values in the supplied aggregate table | 0 |
| Aggregate reported incidents | 751,392 |
| Chicago daily temperature observations | 1,827 |
| Temperature years | 2020–2024 |
| Missing or `-99` Chicago temperatures | 0 |

The persons/property/other category counts sum to the total in every row. The table includes all 36 historical year-month combinations for every community area. The incident grand total agrees with the supplied `t1_summary.txt`.

The source API retrieval date for Abhinav's original incident download is **not included in the supplied snapshot**. Use his original cache metadata to fill this date in the report; do not substitute the date these files were uploaded or inspected.

## Task 6 method and actual result

The integration helper computes the monthly temperature mean from all valid daily Chicago observations in 2020–2024. Each valid daily observation receives equal weight, so February's leap days count as observations. Values marked `-99`, missing or nonfinite are excluded and their count is retained in the returned DataFrame metadata. The function requires valid coverage for every historical year/month and rejects duplicate daily dates.

For incident context it sums community-area counts into a city total for each year/month, then averages the corresponding calendar month across 2022–2024. It requires the complete neighbourhood/year/month grid, including zero months. It does **not** average neighbourhood averages and call that a city total.

The ranking rule is:

`score = 0.60 × minmax(abs(avg_temp_f − 70)) + 0.40 × minmax(avg_incidents)`

Lower scores rank first. Each `minmax` term uses the minimum and maximum across the twelve calendar months. If a criterion is constant, its penalty is zero for every month. Ties use calendar-month order. Rankings use the unrounded values; the CSV writes six decimal places.

The 60% comfort weight gives a modest preference to comfortable weather while still including the observed incident-count seasonality. These are transparent team preference weights, not probabilities, measured safety scores, or guarantees. Review the choice with Abhinav and use the same rule in the final report and demo. Monthly reported counts are affected by month length and reporting patterns; they are not per-visitor risk estimates.

| Rank | Month | Average temperature (°F) | Distance from 70°F | Average city reported incidents | Score |
|---|---|---:|---:|---:|---:|
| 1 | June | 73.146000 | 3.146000 | 22,067.000000 | 0.336780 |
| 2 | September | 68.556000 | 1.444000 | 22,464.000000 | 0.340161 |
| 3 | May | 62.177419 | 7.822581 | 21,417.333333 | 0.359068 |

Source: `outputs/t6_best_months.csv`, computed from `data/city_temperature.csv` and `outputs/neighbourhood_month.parquet`. This is a historical comparison, not a prediction of future weather or incidents.

Run it again from the repository root:

```bash
python src/best_months.py
```

## Review one Task 1 boundary issue together

The supplied `src/t1_clean.py` labels a bounding-box filter as dropping rows outside Chicago. Its box is latitude 41.60–42.05 and longitude −87.95–−87.50. That rectangle contains locations outside the actual city boundary. Joining a valid community-area field helps, but does not prove the incident coordinate lies inside Chicago.

The rubric requires retaining only incidents inside the city. Review the exact polygon check with Abhinav before finalizing the results. A suitable correction would use a broad bounding box as an inexpensive first filter, then apply the shared custom ray-casting implementation to the Chicago community-area polygons and record how many additional rows were removed. Rebuild downstream aggregates if counts change. The supplied aggregate Parquet alone cannot determine the number affected, so no correction count is invented here and the original Task 1 outputs are not silently relabelled as polygon-verified.

## What the submission checker establishes

Run:

```bash
python src/submission_check.py
```

If the report has a different filename:

```bash
python src/submission_check.py --report report/your-final-report.pdf
```

The checker writes `outputs/submission_check.json` and returns a nonzero exit code when machine-verifiable outputs are missing or invalid. It checks named files, two matching monthly output sets, minimum hotel/attraction coverage, two selected-hotel nearby examples, processed-data integrity, Task 6 reproducibility, report-page information when readable, empty example credentials, timestamped cache records and AI transcript filenames.

It reports manual review requirements separately. It cannot prove that an AI transcript is complete merely from a PDF filename, that Task 7 labels were written before model execution, that a report accurately interprets a model comparison, or that the team will attend its demo. Automated test conversations are not counted as actual Task 5 live conversations.

## Evidence still requires real execution or team action

The supplied snapshot did not contain final Task 3 results, Task 7 evaluation, five completed Task 5 conversations, the 10–15-page final report, or the development AI chat PDFs. Other work in this package may add outputs after this handoff was drafted; the current checker is the authoritative inventory, and each result still needs its source provenance.

1. Run the real main LLM with a locally configured free Groq key. Complete at least five actual system conversations, including a missing-field follow-up and an unsupported-city/topic decline. Export the full turns to `t5_transcripts.md`. A unit test that mocks the LLM is useful validation but is not this deliverable.
2. Have Abhinav merge/run Task 3 with the main model and a second provider, both without and with real data. Include the returned JSON, numerical comparisons, metrics and honest conclusion.
3. Have the team hand-label at least twenty Task 7 requests **before** running them, then record actual extraction accuracy, number-check outcomes, follow-up/decline behaviour, elapsed time and API-call counts. Do not create retrospective “hand labels” from model answers.
4. Complete the report with real output tables, source retrieval dates, all prompts and checks, scoring rules, limitations, responsible use and an accurate contribution table. A draft with pending metrics is not the final report.
5. Save this entire development chat as `ai_transcripts/Sarah-ChatGPT-01.pdf` after work finishes, using the browser's print-to-PDF feature. Verify the first and last messages and long code blocks are present. Add Sarah's other relevant chats and Abhinav's Claude/other chats separately. The Task 5 app transcript is a different requirement and does not replace these PDFs.
6. Rehearse the required demo in the exact submitted version on a team member's laptop. Show a live hotel search and its repeated cached result, nearby alternatives, the monthly outlook, best months, a real Task 3 comparison, and the attractions/neighbourhood map. Practise an unseen request with missing details.

## Disclosure wording to adapt honestly

Sarah used ChatGPT to inspect the assignment and repository conventions, implement and test the cache/geography/API/application integration, draft documentation, and provide a Task 6 integration helper. The team must list the final changed files and tasks in the AI-use appendix. Distinguish checks run automatically during development from checks Sarah or Abhinav personally performed; do not claim a human review that has not happened. Abhinav's screenshots mention Claude, so he must supply his actual usage details and complete transcripts rather than having Sarah invent them.

## Final archive

After the group has completed the evidence and manual review, create `Group53-Chicago-GP2.zip` containing source, README, required outputs, the final report and its AI appendix, `ai_transcripts`, and the response cache if it is below 200 MB (otherwise an accessible cache link).

Exclude real API keys, `.env`, virtual environments, full raw incident data, and machine-specific temporary files. Keep the required processed `neighbourhood_month.parquet`. Verify the archive in a fresh folder with the same code that will be demonstrated.

## Updated completion route

Use `FINISH_SARAH_WINDOWS.cmd` for the locally configured Groq runs and updated contribution PDF. It records six acceptance conversations, including both hotel-detail and museum-month follow-ups plus nearby continuation, and verifies exact model receipts. `python src/sarah_check.py` reports Sarah-only implementation/data and live evidence separately from partner tasks. `docs/SARAH_REPORT_SECTIONS.md` is the current filled report contribution source; the older report-section filename now points to it.
