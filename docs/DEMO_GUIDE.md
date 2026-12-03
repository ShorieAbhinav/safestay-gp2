# Sarah's local setup and demo guide

The required demo is a scheduled ten-minute in-person team session. Missing it gives the whole project zero under the rubric. Run the exact submitted code on the team's laptop; post-submission edits are not graded. This guide helps you practise the code explanations as well as the clicks.

## 1. Set up on Windows without changing PowerShell security settings

Extract the project into a normal working folder. Open PowerShell in that folder. Use the virtual environment's Python executable directly; activating scripts or changing execution policy is unnecessary.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

If `.env` already exists, keep it and skip the copy command. Add your real free-service keys only to the local `.env` file, following the variable names already in the example. Do not upload, commit, paste into a chat, show on the projector or include this file in the submission ZIP. The app never asks for API keys on screen.

Start the app:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the localhost URL printed by Streamlit. The default is `http://localhost:8501`. Keep this PowerShell window running. To stop the app afterward, use Ctrl+C in that window.

The supplied processed incident table lets the app use Abhinav's results without rerunning the entire raw-data pipeline. A full Task 1 rerun needs the Spark/Java setup described in the README and the raw incident cache; do not claim it happened merely because the UI starts.

## 2. Check the package before the rehearsal

From the project root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe src\best_months.py
.\.venv\Scripts\python.exe src\submission_check.py
```

The checker returning a nonzero status means there are missing or invalid submission artifacts to resolve. A passing automated subset still leaves manual checks such as full AI transcripts and the demo. Read the status lines instead of assuming any command finishing means the project is complete.

Keep the actual API cache with the app. Confirm that `outputs/neighbourhood_month.parquet`, the temperature file, hotel/attraction outputs and final LLM/evaluation outputs are present. Use a fresh folder for the final rehearsal to expose missing local-only dependencies.

## 3. Prepare a real hotel example, then repeat it from cache

The following date is a concrete example that was future-dated during development. Replace it if it is no longer future or the TA requests another date. The exact same dates, adult count, room count and currency must be used for a valid cache comparison.

```powershell
.\.venv\Scripts\python.exe src\hotels.py --check-in 2027-03-12 --nights 2 --guests 2 --budget 300 --limit 60
```

This prepares the full task inventory. The task requires at least fifty valid Chicago hotels; inspect the output count. A quote can be unavailable for an individual hotel without becoming a zero-dollar rate.

Repeat the same query without forcing a refresh:

```powershell
.\.venv\Scripts\python.exe src\hotels.py --check-in 2027-03-12 --nights 2 --guests 2 --budget 300 --limit 60
```

For an explicit cache-only rehearsal:

```powershell
.\.venv\Scripts\python.exe src\hotels.py --check-in 2027-03-12 --nights 2 --guests 2 --budget 300 --limit 60 --offline
```

`--refresh` explicitly requests a new response and may take time because of service throttling. If the service fails and an exact-request cached quote exists, show its original retrieval time and age. Do not relabel a quote from different dates or occupancy as this query's result.

The TA may permit about twenty hotels for the live search so it completes promptly. That demo shortcut does not replace the full fifty-hotel task output. The cache must still match the live query being repeated.

## 4. Practise the required order in the app

| Step | What to show | What to explain |
|---|---|---|
| Monthly outlook | A month chosen by the TA; most incidents, largest seasonal rise, fewest incidents | These are three different lists computed from historical reported counts. A seasonal ratio is not a future risk probability. |
| Hotel search | TA's future dates and budget; then repeat the same request from cache | Cheapest means cheapest among valid returned quotes. Show each booking-site quote, original receipt time, cache/live status and tax/fee qualification. |
| Nearby alternatives | A hotel chosen by the TA | Every other retrieved hotel within two kilometres; own haversine distance, sorted by quote, selected hotel excluded. |
| Best months and LLM comparison | Task 6 top three plus one actual Task 3 result | Temperature/incident score is a declared preference rule. Task 3 compares real model estimates with real aggregates; do not show a made-up comparison. |
| Places and neighbourhoods | TA's month and budget on the map | Different colours for hotels/attractions, top places and eligible neighbourhood tables, exact price-date context, OpenStreetMap credit. |
| Unseen chat prompts | Two new TA requests, including one missing information | Session state retains earlier details; a follow-up collects missing information instead of inventing it. |

Before quoting a neighbourhood recommendation, check which exact hotel dates the app is using. A chosen incident month and a dated quote are separate facts. The app labels mismatches rather than treating one night's quote as a month-long price.

## 5. Rehearsal conversations

Use a **new conversation** for each independent scenario. These are proposed prompts, not transcripts or claimed model responses. Run them in the real application and retain the actual turns.

1. “Cheapest hotel in Chicago for two nights from March 12, 2027, two adults, under $300 a night. Show an option outside the five areas with the most reported incidents that month.”
2. “Which Chicago neighbourhoods had the most reported incidents in July, and which had the largest seasonal increase?”
3. “What are the best places to visit in Chicago in July? I like museums.”
4. “Book me something nice in Chicago.” Supply the missing date, nights, adults and budget when asked. The answer must remain search/compare, not a booking confirmation.
5. “What is the safest hotel in Miami?” The system should decline unsupported-city comparisons and must not invent Miami data.
6. “When is the best month to visit Chicago?” Explain the actual Task 6 score and historical period.

The project needs at least five complete actual conversations including a missing-field exchange and an out-of-scope request. Keep the entire missing-field conversation, including the clarification and subsequent result. If Groq is not configured, service-unavailable messages are honest diagnostics but do not demonstrate successful LLM interpretation.

## 6. Explain your code in plain language

### Why is `cached_json` important?

“It identifies the exact request. If that response is already saved, it returns the JSON, its original UTC receipt time and a true cache flag. Otherwise it calls the service, waits according to the per-service throttle, saves the response and returns it. A failed refresh can fall back only to the matching old response, and the UI shows its age.”

Read the function in `src/cache.py`, then point to where hotel requests and LLM calls use the shared cache. Explain that the public tuple keeps compatibility with Abhinav's code while richer metadata lets the UI show failures and stale results.

### How does your ray-casting code work?

“Imagine a horizontal ray from the point to the right. Crossing the boundary toggles whether we are inside. An odd number of crossings means inside. We also handle holes and all parts of a multipolygon. GeoJSON uses longitude first. Boundary points have a documented deterministic rule.”

Point to `point_in_polygon` and `find_neighbourhood` in `src/geo.py`. Be ready to explain why a rectangular city bounding box alone is not enough.

### Why use haversine?

“Latitude and longitude are angles on the Earth. Haversine uses those angles to calculate a great-circle distance. We use that distance for the one-kilometre attraction context and two-kilometre hotel alternatives. It is not a walking time or road route.”

Be able to identify radians, Earth radius and the two point pairs in the function.

### How do hotel results connect to incident data?

“We first locate the hotel's community polygon. Its uppercase community name is the join key used in Abhinav's processed incident table. The chosen month selects a three-year historical average. We use Task 2's highest-count five areas for the exclusion, not the separate seasonal-rise list.”

### Why use `st.session_state`?

“Streamlit reruns the script on every interaction. Normal local variables would be recreated. Session state stores the conversation, collected fields and relevant search result so a reply to a follow-up still belongs to the same request. The reset button starts a fresh conversation.”

This is different from the disk cache: session state preserves this user's conversation; the disk cache preserves source responses and reduces repeated network calls.

### What does the number checker guarantee?

“It blocks numerical values absent from the verified data we supplied. It does not prove every sentence is correct. A real number could still be associated with the wrong hotel or area. That is why the app keeps source tables visible, uses structured facts and shows a table-only fallback when the check fails.”

Point to `src/numcheck.py` and `src/grounded.py`. Do not call it a complete hallucination detector or a proof of safety.

### Why are some attractions or neighbourhoods not ranked?

“We do not treat missing incident data as zero. A hotel with no quote is not free. A stay recommendation needs an actual within-budget quote and a matching attraction; if the retrieved inventory supports fewer than five eligible areas, we say so.”

### Why are June, September and May ranked first in Task 6?

“The declared rule weights distance from 70°F at 60% and historical incident-count seasonality at 40%, after normalizing both across the twelve months. Lower scores rank higher. It is a transparent planning preference, not a prediction or personal-risk score.”

The actual results come from the output CSV. If the team changes the weights, rerun the task and update the report and explanation together.

## 7. Failure rehearsal

Practise with cache-only mode before the demo. Show an exact cached request successfully, then explain honestly why a completely new date with no cache cannot have a known price during an outage. Know where the UI exposes dependency/availability status. Do not spend the session repeatedly clicking a failing service: demonstrate the stored evidence and its age as the rubric allows.

The main model is central to the project. A working deterministic map does not alone satisfy the required main-model extraction and real conversation evidence. Confirm credentials and at least one successful supported chat before the session, then save the actual logs.

## 8. Final actions only the team can verify

Confirm the demo slot, bring the laptop and charger, and have both members ready to explain all submitted modules. Save every development AI chat in full as a PDF; check long code blocks and the final messages. Review the contribution table honestly. Build the final archive only after the report and all real outputs are ready, and verify it in a clean folder.
