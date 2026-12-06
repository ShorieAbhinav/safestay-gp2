# SafeStay — Group 53, Chicago

CS4371 Fall 2026, Group Project 2. Local Streamlit trip-planning application.

This integration package combines Abhinav's latest supplied Task 1/2/3 code and outputs with Sarah's ChatGPT-assisted Tasks 4/5/8 implementation, shared cache/geography, tests, documentation, and a Task 6 integration helper for Abhinav's review. Read `docs/TEAM_MERGE_NOTES.md` for the merge evidence and `START_HERE.txt` for next steps. The final group report is `report/Group53-Chicago-Report.pdf` (built by `python scripts/build_group_report.py` from `docs/GROUP_REPORT_ABHINAV.md` and `docs/SARAH_REPORT_SECTIONS.md`). Task 7 results are in `outputs/t7_evaluation.csv` and `outputs/t7_runs/`. Development AI chats are PDFs in `ai_transcripts/`.

API response cache: the submitted `cache/` holds the saved hotel, attraction, boundary and model responses (about 8 MB) so the app and the offline checks replay without keys. The raw incident pages (`cache/chicago_raw`, about 500 MB) are not included; `outputs/neighbourhood_month.parquet` is the processed result and `src/t1_download.py` retrieves the raw pages again. Create the archive with `python scripts/make_submission_zip.py`.

The app uses actual processed incident counts, the supplied temperature file, Xotelo hotel quotes, and OpenStreetMap attractions. It makes no reservations. Prices describe one room for adult guests in USD and carry exact stay dates and retrieval timestamps. Null taxes/fees are unknown, not confirmed zero.

## Quick start on Windows

Install Python 3.11 or 3.12 if needed. Extract the complete folder first. Double-click `START_WINDOWS.cmd`, or run these commands in PowerShell from the project folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Do not overwrite an existing `.env` containing your own keys. No activation or PowerShell execution-policy change is needed. The browser opens at `http://localhost:8501`. Keep the terminal open. Run the app on the laptop used for the demo; the rubric prohibits public deployment.

### macOS/Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
.venv/bin/python -m streamlit run app.py
```

The commands below use `python` for brevity. Substitute your environment's Python executable, such as `.\.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on macOS/Linux.

## Finish Sarah's live evidence on Windows

Double-click `FINISH_SARAH_WINDOWS.cmd` after extracting the project. It installs the report/runtime dependencies, opens the local `.env` in Notepad only if the required Groq key is missing, then executes the actual evidence steps. Create your own free key at https://console.groq.com/keys, save it locally, and close Notepad. Never share the key or `.env`.

The runner records **six actual conversations**, including the missing hotel details, nearby continuation, museum/neighbourhood missing-month request, and unsupported-city decline. It generates both checked Task 8 summaries, updates `report/Sarah-Tasks-4-5-8-Report.pdf`, and writes `outputs/sarah_check.json`. The separate Sarah checker does not blame her scope for missing partner Task 3/7 outputs; it still explicitly does not certify the whole team submission.

`Sarah-Live-Evidence.zip` is the return package for reviewing the actual run. It includes results, model receipts and logs, with source hashes linking the run to this code. It excludes `.env`, keys, virtual environments and full raw incident data. Failed runs remain visibly failed; a data-only fallback does not count as a checked model summary. Rerunning reuses matching actual API responses.

```bash
python src/finish_sarah.py
python src/sarah_check.py
```

Use `--check-only` with the finisher to inspect existing evidence without making API calls. Use `--offline` to replay only actual cached model and source responses. The app's map still needs a visual check on the demo laptop, and complete development-chat PDFs and your own understanding must be verified personally.

## Environment variables

`src/config.py` loads the local `.env` using python-dotenv. The example file has empty values. Never commit or include a real `.env`, API key, or credential in the submission ZIP.

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Main model, `openai/gpt-oss-120b`; needed for new request extraction and grounded explanations. |
| `SOCRATA_APP_TOKEN` | Original incident download and pipeline. Not needed to view the supplied aggregate outputs. |
| `GEMINI_API_KEY` | Abhinav's optional second-provider Task 3 work. No Gemini runner is included in the uploaded snapshot. |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | Optional backup only after Groq fails. Select a currently available free model ending in `:free` or `openrouter/free`. An empty model disables this backup. |
| `SERPAPI_KEY` | Optional hotel backup; Xotelo itself needs no key. |

Get the main key at `https://console.groq.com/keys` using your own free account. Follow the assignment's free-service-only rule; do not enter payment details. Keys belong on the server, never in an app widget or chat message. The setup page displays only whether a key is present.

The factual hotel/map/month pages can use included outputs and caches without a Groq key. A new supported natural-language request requires Groq or an exact previously cached model response. The code reports that limitation and never fabricates a model answer.

## Project layout and compatibility

```text
app.py                       Local Streamlit entry point
src/config.py                Shared paths, URLs, policy values and schema fields
src/cache.py                 Shared tuple wrappers plus robust HTTP/JSON cache
src/geo.py                   Custom ray casting and haversine
src/hotels.py                Task 4 catalogue, site quotes, nearby alternatives
src/places.py                Task 8 OSM retrieval, joins, ranking and output writers
src/attractions.py           Task 8 compatibility exports
src/assistant.py             Task 5 schema, dialogue, orchestration and transcripts
src/facts.py                 Data-backed Task 2/4/6/8 routing
src/llm.py                   Plain HTTPS model calls and strict JSON parsing
src/grounded.py              Checked summaries, retries and table-only fallback
src/numcheck.py              Numerical value screening
src/best_months.py           Task 6 integration helper using supplied data
src/run_acceptance.py        Records and verifies six real application conversations
src/refresh_summaries.py     Generates actual Task 8 explanations from saved data
src/submission_check.py      Whole-team evidence and file readiness checks
src/sarah_check.py           Sarah-only implementation/evidence checks
src/evidence.py              Verify model responses against actual API receipts
src/finish_sarah.py          Complete evidence steps and create return ZIP
src/t1_*.py, src/outlook.py   Abhinav's supplied incident pipeline/outlook
data/city_temperature.csv    Supplied course dataset
outputs/                     Required outputs and explicit verification evidence
outputs/scenarios/july/      Separate July hotel stay; never mixed with March prices
cache/api/                   Timestamped responses, valid entries and service locks
cache/conversations/         Actual application conversation records, when run
docs/                        Handoff, report sections and demo explanation guide
tests/                       Behavioral tests with isolated mock data
```

The original `CONVENTIONS.md` is preserved. In particular, `cached_json(key_parts, fetch)` and `cached_get(...)` still return `(data, retrieved_at, from_cache)`; neighbourhood values use uppercase Chicago community names; months are integers. Shared LLM/grounding code was updated only to integrate caching, provide the documented JSON interface, and fix numerical/fallback defects. Compare against the uploaded baseline before merging newer partner work.

## Run each task

### Task 1: original Spark pipeline (Abhinav)

The included `outputs/neighbourhood_month.parquet` is the existing processed dependency; it is not the full raw incident data. Its structure and totals were verified without claiming a fresh Spark run. To rebuild from the APIs, install Java appropriate for your PySpark version and `requirements-pipeline.txt`, set the Socrata token, then run in order:

```bash
python src/t1_download.py
python src/t1_ingest.py
python src/t1_boundaries.py
python src/t1_clean.py
python src/t1_categorize.py
python src/t1_summarise.py
python src/t1_write_summary.py
```

Review the original cleaner with Abhinav before a final rerun: its inside-city filter is a bounding box, not the community polygons. This package preserves his supplied code/output pairing and documents that limitation rather than silently changing the dataset and reported cleaning counts.

### Task 2: monthly outlook (Abhinav)

```bash
python src/t2_run.py 7
python src/t2_run.py 12
```

Existing July/December outputs are retained. A new prose summary uses the main model and shared checker; the question itself is not accepted as numerical evidence.

### Task 3: model comparison (Abhinav; latest supplied results retained)

The partner's `src/t3_run.py`, `src/t3_lib.py`, `outputs/t3_llm_answers.json`, `outputs/t3_comparison.csv`, and `outputs/t3_metrics.txt` are preserved exactly from the latest uploaded ZIP. All four metric lines and the comparison CSV were independently recomputed from those supplied answers; this was not a new live model experiment. The Ollama run with data omits three neighbourhoods, as the original metrics disclose.

After installing `requirements.txt`, Abhinav can run `python src/t3_run.py` on his machine with his existing Groq configuration and local Ollama `llama3.2` service. This makes model calls and rewrites the Task 3 outputs; preserve his earlier results first. New calls now use the timestamped response cache. Original raw HTTP receipts were not supplied in the partner ZIP and have not been reconstructed. Shared calls retain his 8000-token default and extra request settings; the app explicitly retains its verified 2000-token setting.

### Task 4: hotels and nearby alternatives

```bash
python src/hotels.py --check-in 2027-03-12 --nights 2 --guests 2 --budget 350 --limit 60
python src/hotels.py --check-in 2027-07-12 --nights 2 --guests 2 --budget 350 --limit 60 --output-dir outputs/scenarios/july
```

Use future dates within about eleven months at execution time. The first command creates `t4_hotels.csv`, `t4_nearby.csv` for two chosen hotels, and source metadata. The second keeps a separate date-specific snapshot for July. Each row retains all returned booking-site quotes, coordinates, neighbourhood, cheapest site, quoted stay total, receipt time and cache state.

Repeating the same command reuses the cache. Add `--offline` to prohibit network calls. Add `--refresh` to attempt fresh quotes and fall back to matching older entries if a service fails. Rate entries expire after twelve hours for ordinary online searches; offline/stale displays retain original dates and visible ages. No quote for a different date, occupancy or currency can satisfy the request.

### Task 5: the local app and real conversations

```bash
python -m streamlit run app.py
```

The chat keeps conversation history and collected fields in session state. Hotel searches ask for exact dates, nights, adult guests and budget. Month-only outlook/places questions do not invent a stay. Missing/ambiguous fields trigger a follow-up; unsupported cities/topics are declined. Only checked model prose is displayed as the generated answer; verified tables remain available after a failed summary.

After the Groq key is configured, record six actual conversations with the helper (or use the chat page interactively and export on Data & setup):

```bash
python src/run_acceptance.py --check-in 2027-03-12 --nights 2 --guests 2 --budget 350
```

This makes actual provider calls, records full messages and metadata, and writes `outputs/t5_transcripts.md`. It includes a missing hotel field, nearby follow-up, missing-month museum/neighbourhood request, and the Miami decline. Each scenario has expected statuses and task routing; an inappropriate decline cannot count as success. It exits unsuccessfully when a scenario cannot complete or its actual provider receipt and numerical check cannot be verified. The successful transcript export contains only this run's accepted sessions; failed attempt logs remain available separately. It is **not** Task 7's manually labelled evaluation.

### Task 6: best months (integration helper for Abhinav's review)

```bash
python src/best_months.py
```

This uses daily Chicago temperatures over 2020–2024 and city monthly incident averages over 2022–2024. The lower-is-better score weights normalized distance from 70°F at 0.6 and normalized incident counts at 0.4. `t6_best_months.csv` records all twelve months and ranks. Review the scoring choice with Abhinav before the final report.

### Task 7: system evaluation (Abhinav)

Fill the twenty requests in `docs/T7_Label_Worksheet.html` personally and export the human labels before running the evaluation. Then run `python src/t7_evaluate.py --labels /path/to/Team53-T7-labels.json --validate-only`, followed by the same command without `--validate-only` (with local API credentials available). See `docs/TASK7_EVALUATION.md` for options and evidence requirements. The runner saves a new timestamped run folder with `t7_evaluation.csv`, metrics, a results table, frozen labels, and actual conversations. Complete human labels and a real run are still required; unit tests and the acceptance helper do not complete Task 7.

### Task 8: attractions and neighbourhoods

```bash
python src/places.py --months 3 --budget 350 --hotels outputs/t4_hotels.csv
python src/places.py --months 7 --budget 350 --hotels outputs/scenarios/july/t4_hotels.csv
python src/refresh_summaries.py --months 3 7 --budget 350
```

The first two commands produce the attraction/neighbourhood CSVs and attempt a checked Groq explanation; `--table-only` deliberately skips generation. The final command requests explanations again from already saved data and applies the numerical check. If the model is missing or fails, the summary file states that fact and supplies a data-only fallback; it does not pretend to be a completed main-model run.

The Overpass query covers all required categories and named parks, credits © OpenStreetMap contributors (ODbL), and filters coordinates through actual community polygons. The main endpoint is tried with a timestamped cache; a configured public Overpass fallback is labelled if used. Scoring rules, missing-data handling and eligibility appear in the Task 8 provenance files and report material.

## Test and verify

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python src/submission_check.py
```

Behavioral tests cover cache identity/throttling/failure modes, geospatial edge cases, price filtering, site-rate normalization, OSM ranking, strict JSON, follow-up state, numerical screening, missing-provider behavior and Streamlit pages. Test fixtures stay separate from actual output evidence.

`submission_check.py` writes `outputs/submission_check.json` and returns a failure status while required outputs/evidence are missing. It distinguishes automatic checks from manual review. It cannot certify full AI transcripts, student understanding, or demo attendance.

The remote development browser could not reach this runtime's local Streamlit port. Automated Streamlit checks executed successfully, including map data/colors and offline behavior; verify visual map rendering on the team's demo laptop.

## Report, disclosure and final archive

Use `report/Sarah-Tasks-4-5-8-Report.pdf` and its editable `docs/SARAH_REPORT_SECTIONS.md` as Sarah's contribution, alongside the full group report draft. The final team PDF must contain 10–15 body pages plus the AI appendix, real Tasks 3/7 results and a truthful contribution table. It must not retain pending-result placeholders.

The included draft and its exact prompt catalog can be rebuilt from the current outputs:

```bash
python -m pip install -r requirements-report.txt
python scripts/build_report.py
```

The builder deliberately labels its output `DRAFT`; rebuilding it does not turn missing experiments or disclosure into completed evidence. Edit the report source after the team has produced and reviewed the remaining results, then verify the final page count and every rendered page.

Save complete unedited development chats as `ai_transcripts/Sarah-ChatGPT-01.pdf` and each partner's own tool chats using the required naming pattern. Browser print-to-PDF must include the entire conversation and long code blocks. Do not substitute the application's `t5_transcripts.md` for these development-chat PDFs.

The final team archive must be named `Group53-Chicago-GP2.zip`. Include source/README, all required task outputs, the report, AI PDFs, and the API cache if under 200 MB (otherwise provide a link). Exclude keys, `.env`, virtual environments, bytecode, full raw incident data, and raw incident cache pages. A Sarah integration ZIP is a handoff package until the remaining evidence is merged and verified.

The in-person ten-minute demo is mandatory and uses the exact submitted code. Rehearse it using `docs/DEMO_GUIDE.md`; every member should be able to explain the whole system.

## Sources

- Rubric: `Group Project 2_CS4371.pdf`, supplied by the course, pp. 1–9.
- City of Chicago incidents: https://data.cityofchicago.org/resource/ijzp-q8t2.json
- Community boundaries: https://data.cityofchicago.org/resource/igwz-8jzy.geojson
- Xotelo API contracts: https://xotelo.com/
- Overpass: https://overpass-api.de/api/interpreter
- OSM attribution/license: https://www.openstreetmap.org/copyright
- Groq API: https://console.groq.com/docs/openai
- Streamlit map documentation: https://docs.streamlit.io/develop/api-reference/charts/st.map
