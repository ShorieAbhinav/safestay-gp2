# SafeStay conventions (Group 53, Chicago)

Paste this file at the start of every AI chat so both of us build code that fits together.
Project: CS4371 Group Project 2. Due Dec 5, 11:59 pm. City: Chicago.

## Ownership

Abhinav: Tasks 1, 2, 3, 6, 7. Modules: llm.py, numcheck.py, outlook.py, categories.py, t1_*.py.
Sarah: Tasks 4, 5, 8. Modules: cache.py, geo.py, hotels, attractions, app.py.

## Shared rules

1. Every constant (URLs, paths, dates, field names) lives in src/config.py. Nothing else hardcodes them.
2. Keys come from environment variables only: SOCRATA_APP_TOKEN, GROQ_API_KEY, GEMINI_API_KEY, SERPAPI_KEY. Each of us keeps our own keys in a local .env file (copy .env.example). config.py loads it with python-dotenv, so scripts never need export. .env is git ignored. Never commit a key.
3. Every API response is cached to disk with its retrieval time. Wait 1 second between calls to the same service.
4. Every number shown to a user comes from our data or an API response. LLM estimates are labelled as such. Hotel prices show when they were retrieved.
5. Say "reported incidents", never "dangerous" or "safe". Never use demographic fields.
6. No LangChain, LlamaIndex, CrewAI or similar. No real bookings or payment handling.
7. No comments that only restate the code. Tests check behaviour, never internals.
8. Pull from main before each session. Push small commits often. Work on main unless we agree otherwise.

## Data conventions

* month is an int 1 to 12 everywhere.
* Neighbourhood names are the uppercase community names from the Chicago community areas GeoJSON, for example ROGERS PARK, exactly as spelled there.
* Temperatures in degrees F, distances in km.
* Category values: "crimes against persons", "crimes against property", "other".

## Data contract: outputs/neighbourhood_month.parquet

One row per neighbourhood, year (2022 to 2024) and month. 77 neighbourhoods, 2772 rows, zero months included.
Columns: neighbourhood, year, month, total, persons, property, other, top1_offence, top2_offence, top3_offence.
total = persons + property + other.

## Function signatures

src/outlook.py (Abhinav)
* outlook(month) -> DataFrame: neighbourhood, month_avg, persons_avg, property_avg, overall_avg, share_pct, seasonal_ratio
* top_lists(o) -> DataFrame: list, neighbourhood, month_avg, share_pct, seasonal_ratio, persons_avg, property_avg (15 rows, rounded)

src/llm.py (Abhinav)
* chat(system, user, provider="groq", model="openai/gpt-oss-120b", max_tokens=8000, **extra) -> str, temperature 0. Extra keyword args such as reasoning_effort="low" are added to the request body. Raises RuntimeError if the reply was cut off (gpt-oss spends tokens on reasoning, so long answers need a big max_tokens).
* Endpoints for groq, openrouter and ollama live in config.LLM_ENDPOINTS
* chat_json(system, user, required_keys, provider=..., model=...) -> dict, validated, raises on bad JSON or missing keys. Extra keyword args go to chat.

src/numcheck.py (Abhinav)
* numbers_ok(summary_text, data_text, allowed=()) -> (bool, list of numbers not found in the data). allowed lists harmless numbers such as years or the 5 in top 5. Commas in data_text are treated as separators, so pass data as CSV or JSON text.

src/grounded.py (Abhinav)
* grounded_summary(system, user_intro, data_text, allowed=(), tries=3) -> (summary or None, attempts)
* Sends data_text (CSV or JSON text) to the main LLM, runs numbers_ok on the reply, retries with the unmatched numbers named, returns None if it never passes. Tasks 2, 5 and 8 all use it. When it returns None, show the table alone.

config.OUTPUTS is the outputs/ folder path.

src/cache.py (Sarah)
* cached_get(url, params=None, headers=None) -> (data, retrieved_at, from_cache)
* cached_json(key_parts, fetch) -> (data, retrieved_at, from_cache): generic disk cache. key_parts is a list of strings that identify the call, fetch is a function that returns JSON data when nothing is cached. cached_get is built on it. llm.py uses it for every LLM call, so LLM responses are cached too.

src/geo.py (Sarah)
* point_in_polygon(lon, lat, rings) -> bool, ray casting written by us
* find_neighbourhood(lon, lat, features) -> str or None
* haversine_km(lat1, lon1, lat2, lon2) -> float

Task 4 (Sarah)
* find_hotels(check_in, nights, guests, max_price, month) -> DataFrame
* Columns: hotel_key, hotel, lat, lon, neighbourhood, one price column per booking site, cheapest_site, cheapest_nightly, total_stay, retrieved_at, from_cache

src/best_months.py (Abhinav, Task 6)
* best_months() -> DataFrame sorted by rank: month, avg_temp_f, avg_incidents, distance_from_70f, score, rank. Score is 60% temperature comfort plus 40% low incidents (weights in config.py).

Task 8 (Sarah)
* attractions(month) -> DataFrame, neighbourhood_ranking(month, max_price) -> DataFrame

## Outputs (all in outputs/)

t1_summary.txt, neighbourhood_month.parquet, t2_outlook_<month>.csv, t2_summary_<month>.md,
t3_llm_answers.json, t3_comparison.csv, t3_metrics.txt, t4_hotels.csv, t4_nearby.csv,
t5_transcripts.md, t6_best_months.csv, t7_evaluation.csv,
t8_attractions_<month>.csv, t8_neighbourhoods_<month>.csv, t8_summary_<month>.md

## Run order (from src/)

python3 t1_download.py, t1_ingest.py, t1_boundaries.py, t1_clean.py, t1_categorize.py, t1_summarise.py, t1_write_summary.py
