from pathlib import Path

CITY = "Chicago"
INCIDENTS_URL = "https://data.cityofchicago.org/resource/ijzp-q8t2.json"
NEIGHBOURHOOD_FIELD = "community_area"
START_DATE = "2022-01-01T00:00:00"
END_DATE = "2024-12-31T23:59:59"
PAGE_SIZE = 50000
ROOT = Path(__file__).resolve().parent.parent
from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
RAW_CACHE_DIR = ROOT / "cache" / "chicago_raw"
RAW_PARQUET = ROOT / "data" / "raw" / "chicago_raw.parquet"
BOUNDARIES_URL = "https://data.cityofchicago.org/resource/igwz-8jzy.geojson"
BOUNDARIES_FILE = ROOT / "cache" / "boundaries" / "chicago_community_areas.geojson"
CLEAN_PARQUET = ROOT / "data" / "raw" / "chicago_clean.parquet"
CLEAN_LOG = ROOT / "outputs" / "t1_cleaning_log.json"
CITY_BBOX = {"lat_min": 41.60, "lat_max": 42.05, "lon_min": -87.95, "lon_max": -87.50}
CATEGORIZED_PARQUET = ROOT / "data" / "raw" / "chicago_categorized.parquet"
NEIGHBOURHOOD_MONTH = ROOT / "outputs" / "neighbourhood_month.parquet"
T1_SUMMARY = ROOT / "outputs" / "t1_summary.txt"
LLM_ENDPOINTS = {
    "groq": {"url": "https://api.groq.com/openai/v1/chat/completions", "key_env": "GROQ_API_KEY"},
    "openrouter": {"url": "https://openrouter.ai/api/v1/chat/completions", "key_env": "OPENROUTER_API_KEY"},
    "ollama": {"url": "http://localhost:11434/v1/chat/completions", "key_env": None},
}
OUTPUTS = ROOT / "outputs"

# Shared API/cache policy. No credentials are stored in these constants.
CACHE_DIR = ROOT / "cache" / "api"
API_MIN_INTERVAL_SECONDS = 1.0
HTTP_TIMEOUT_SECONDS = 45
SERVICE_USER_AGENT = "SafeStay-CS4371-Group53/1.0 (educational project)"
CACHE_SCHEMA_VERSION = 1
CACHE_RESPONSE_SUBDIR = "responses"
CACHE_LOCK_SUBDIR = "locks"
CACHE_STATE_SUBDIR = "service_state"
CACHE_ENTRY_SUBDIR = "entries"
EARTH_RADIUS_KM = 6371.0088
GEO_EPSILON = 1e-10
GEO_NAME_FIELD = "community"
GEO_ID_FIELDS = ("area_num_1", "area_numbe", "area_number")

XOTELO_LIST_URL = "https://data.xotelo.com/api/list"
XOTELO_RATES_URL = "https://data.xotelo.com/api/rates"
XOTELO_LOCATION_KEY = "g35805"
XOTELO_PAGE_SIZE = 100
HOTEL_DEFAULT_LIMIT = 60
HOTEL_MIN_COUNT = 50
HOTEL_CURRENCY = "USD"
HOTEL_ROOMS = 1
HOTEL_MAX_GUESTS = 32
HOTEL_MAX_NIGHTS = 30
HOTEL_MAX_ADVANCE_DAYS = 335
PRICE_CACHE_TTL_SECONDS = 43200
HOTEL_MAX_CONSECUTIVE_ERRORS = 3
SERPAPI_URL = "https://serpapi.com/search.json"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OVERPASS_TIMEOUT_SECONDS = 90
TOURISM_TYPES = ("museum", "gallery", "viewpoint", "zoo", "aquarium", "theme_park", "attraction")
ATTRACTION_MIN_COUNT = 30
NEARBY_HOTEL_KM = 2.0
ATTRACTION_HOTEL_KM = 1.0
ATTRACTION_SCORE_WEIGHTS = {"wiki": 0.25, "incidents": 0.35, "hotels": 0.40}
NEIGHBOURHOOD_SCORE_WEIGHTS = {"attractions": 0.40, "incidents": 0.30, "affordable_hotels": 0.30}
TOP_ATTRACTIONS = 10
TOP_NEIGHBOURHOODS = 5

TEMPERATURE_FILE = ROOT / "data" / "city_temperature.csv"
TEMPERATURE_YEARS = tuple(range(2020, 2025))
INCIDENT_YEARS = tuple(range(2022, 2025))
MONTHS = tuple(range(1, 13))
COMFORT_TEMP_F = 70.0
BEST_MONTHS_WEIGHTS = {"comfort": 0.6, "incidents": 0.4}
TEMPERATURE_SENTINELS = (-99.0,)
T6_OUTPUT = OUTPUTS / "t6_best_months.csv"
TEMPERATURE_COLUMNS = {"city": "City", "country": "Country", "year": "Year", "month": "Month", "day": "Day", "temperature": "AvgTemperature"}
INCIDENT_COLUMNS = {"neighbourhood": "neighbourhood", "year": "year", "month": "month", "total": "total", "persons": "persons", "property": "property", "other": "other"}
BEST_MONTHS_COLUMNS = ("month", "avg_temp_f", "distance_from_70f", "avg_incidents", "score", "rank")
DATA_VERIFICATION_OUTPUT = OUTPUTS / "data_verification.json"

MAIN_PROVIDER = "groq"
MAIN_MODEL = "openai/gpt-oss-120b"
LLM_TIMEOUT_SECONDS = 120
LLM_TEMPERATURE = 0
LLM_MAX_ATTEMPTS = 3
LLM_MAX_OUTPUT_TOKENS = 2000
LLM_SHARED_MAX_OUTPUT_TOKENS = 8000
LLM_SHARED_TIMEOUT_SECONDS = 180
REQUEST_FIELDS = ("city", "check_in", "nights", "guests", "max_price_per_night", "month", "preferences")
APP_TIMEZONE = "America/Chicago"
APP_CHAT_LOG_DIR = ROOT / "cache" / "conversations"
T5_TRANSCRIPTS_FILE = OUTPUTS / "t5_transcripts.md"
T4_QUERY_FILE = OUTPUTS / "t4_query.json"
VALIDATION_FILE = OUTPUTS / "validation_results.json"
HOTEL_DEMO_LIMIT = 20
MAP_HOTEL_COLOR = "#2F6FED"
MAP_ATTRACTION_COLOR = "#ED7C45"
SOURCE_INCIDENTS = "City of Chicago police reported incidents, 2022-2024; processed with Spark by Abhinav; outputs/neighbourhood_month.parquet"
SOURCE_TEMPERATURE = "Supplied city_temperature.csv, Chicago daily observations, 2020-2024"
OSM_ATTRIBUTION = "© OpenStreetMap contributors (ODbL)"
OSM_COPYRIGHT_URL = "https://www.openstreetmap.org/copyright"
SUBMISSION_CHECK_FILE = OUTPUTS / "submission_check.json"
REPORT_FILE = ROOT / "report" / "Group53-Chicago-Report.pdf"
AI_TRANSCRIPTS_DIR = ROOT / "ai_transcripts"
SUBMISSION_MIN_REPORT_PAGES = 10
SUBMISSION_MAX_REPORT_PAGES = 15
SUBMISSION_MIN_CONVERSATIONS = 5
SUBMISSION_MIN_EVALUATION_REQUESTS = 20
T7_EXPECTED_BEHAVIORS = ("answered", "follow_up", "declined")
T7_EVALUATION_FILE = OUTPUTS / "t7_evaluation.csv"
T7_RUNS_DIR = OUTPUTS / "t7_runs"
T7_CONVERSATIONS_NAME = "conversations"
T7_LABEL_SNAPSHOT_NAME = "human_labels_frozen.json"
T7_MANIFEST_NAME = "run_manifest.json"
T7_METRICS_NAME = "t7_metrics.json"
T7_REPORT_NAME = "t7_results.md"
SUBMISSION_CACHE_MAX_BYTES = 200 * 1024 * 1024
EXPECTED_NEIGHBOURHOODS = 77
SUBMISSION_REQUIRED_OUTPUTS = ("neighbourhood_month.parquet", "t1_summary.txt", "t3_llm_answers.json", "t3_comparison.csv", "t3_metrics.txt", "t4_hotels.csv", "t4_nearby.csv", "t5_transcripts.md", "t6_best_months.csv", "t7_evaluation.csv")
SUBMISSION_MONTHLY_PREFIXES = ("t2_outlook", "t2_summary", "t8_attractions", "t8_neighbourhoods", "t8_summary")
T4_HOTELS_FILE = OUTPUTS / "t4_hotels.csv"
T4_NEARBY_FILE = OUTPUTS / "t4_nearby.csv"
T4_PROVENANCE_NAME = "t4_provenance.json"
T8_ATTRACTIONS_PATTERN = "t8_attractions_{month}.csv"
T8_NEIGHBOURHOODS_PATTERN = "t8_neighbourhoods_{month}.csv"
T8_SUMMARY_PATTERN = "t8_summary_{month}.md"
T8_PROVENANCE_PATTERN = "t8_provenance_{month}.json"
OSM_DUPLICATE_DISTANCE_KM = 0.1
OVERPASS_QUERY_TIMEOUT_SECONDS = 60
NORMALIZED_NEUTRAL_SCORE = 0.5
ATTRACTION_PREFERENCE_TYPES = {"museum": "museum", "museums": "museum", "gallery": "gallery", "galleries": "gallery", "park": "park", "parks": "park", "zoo": "zoo", "zoos": "zoo", "aquarium": "aquarium", "aquariums": "aquarium", "viewpoint": "viewpoint", "viewpoints": "viewpoint", "theme park": "theme_park", "theme parks": "theme_park", "attraction": "attraction", "attractions": "attraction"}
SCENARIO_DIR = OUTPUTS / "scenarios"
HOTEL_FACT_COLUMNS = ("hotel_key", "hotel", "neighbourhood", "cheapest_site", "cheapest_nightly", "total_stay", "currency", "check_in", "check_out", "guests", "retrieved_at", "from_cache", "age_seconds", "stale", "price_status", "price_note", "prices_by_site")
ATTRACTION_FACT_COLUMNS = ("attraction", "category", "neighbourhood", "month_avg", "hotels_within_1km", "cheapest_nearby_hotel", "cheapest_nearby_nightly", "hotel_check_in", "hotel_check_out", "hotel_guests", "hotel_price_retrieved_at", "hotel_price_from_cache", "hotel_price_age_seconds", "score")
OVERPASS_FALLBACK_URLS = ("https://overpass.private.coffee/api/interpreter",)
MAP_DEFAULT_ZOOM = 10
MAP_HEIGHT = 500
MAP_MARKER_SIZE = 70
APP_DEFAULT_BUDGET = 350.0
T8_SUMMARY_SYSTEM = "Use only the supplied facts. Describe reported incidents without safety guarantees. Distances are straight-line. Hotel prices apply only to the supplied exact stay dates and retrieval times. Do not invent numbers or infer current opening hours."
T8_SUMMARY_INTRO = "Explain the top attractions and neighbourhoods briefly for a traveler using only this JSON data."
T8_REFRESH_STATUS_NAME = "t8_refresh_status.json"
T8_GROUNDING_SCHEMA_VERSION = 1
MODEL_EVIDENCE_SCHEMA_VERSION = 1
T5_ACCEPTANCE_FILE = OUTPUTS / "t5_acceptance.json"
SARAH_CHECK_FILE = OUTPUTS / "sarah_check.json"
SARAH_COMPLETION_FILE = OUTPUTS / "sarah_completion.json"
SARAH_REPORT_FILE = ROOT / "report" / "Sarah-Tasks-4-5-8-Report.pdf"
SARAH_DEFAULT_MONTHS = (3, 7)
SARAH_EVIDENCE_ARCHIVE = ROOT / "Sarah-Live-Evidence.zip"
SARAH_LAUNCHER_LOG = OUTPUTS / "sarah_finish.log"
T5_ACCEPTANCE_SCENARIOS = (
    {"name": "monthly_outlook", "messages": ("Which Chicago neighbourhoods had more reported incidents in {month_name}?",),
     "statuses": ("answered",), "intents": ("outlook",)},
    {"name": "hotel_follow_up_and_nearby", "messages": (
        "Find me a hotel in Chicago.",
        "Check in {check_in}, {nights} nights, {guests} adults, under ${budget:g} per night.",
        "Show cheaper ones nearby."),
     "statuses": ("follow_up", "answered", "answered"), "intents": ("hotels", "hotels", "nearby")},
    {"name": "best_months", "messages": ("When is the best month to visit Chicago?",),
     "statuses": ("answered",), "intents": ("best_months",)},
    {"name": "places", "messages": ("What are the best places to visit in Chicago in {month_name}?",),
     "statuses": ("answered",), "intents": ("places",)},
    {"name": "museum_neighbourhood_missing_month", "messages": (
        "Which Chicago neighbourhood is best to stay in for museums, under ${budget:g} a night?", "{month_name}"),
     "statuses": ("follow_up", "answered"), "intents": ("neighbourhoods", "neighbourhoods")},
    {"name": "unsupported_city", "messages": ("What's the safest hotel in Miami?",),
     "statuses": ("declined",), "intents": (None,)},
)
SARAH_REQUIRED_FILES = (
    "app.py", "README.md", ".env.example", "requirements.txt", "src/cache.py", "src/geo.py",
    "src/hotels.py", "src/places.py", "src/assistant.py", "src/facts.py", "src/llm.py",
    "src/numcheck.py", "src/grounded.py", "src/run_acceptance.py", "src/refresh_summaries.py",
    "src/evidence.py", "src/sarah_check.py", "src/finish_sarah.py", "FINISH_SARAH_WINDOWS.cmd",
    "docs/SARAH_REPORT_SECTIONS.md", "docs/DATA_SOURCES_AND_LICENSES.md", "docs/DEMO_GUIDE.md",
)
SARAH_BUNDLE_DIRECTORIES = ("outputs", "report", "cache/api", "cache/conversations", "ai_transcripts")
SARAH_BUNDLE_EXCLUDED_PARTS = (".git", ".venv", "__pycache__", ".pytest_cache", "locks", "service_state")
GROQ_KEY_URL = "https://console.groq.com/keys"

# Bounded HTTP retries apply only to Groq 429 responses, under the service lock.
GROQ_MAX_HTTP_ATTEMPTS = 4
GROQ_RETRY_DEFAULT_SECONDS = 30.0
GROQ_RETRY_MAX_WAIT_SECONDS = 60.0
GROQ_RATE_LIMIT_HEADERS = ("retry-after", "x-ratelimit-limit-tokens",
                         "x-ratelimit-remaining-tokens", "x-ratelimit-reset-tokens")
T8_SUMMARY_GUARD = (
    " Every numerical value, including numbers written as words, must occur exactly in the supplied facts."
    " Do not round, calculate new values, or add numbered ranks. Prefer prose without quantities."
    " month_avg means average police-reported incidents for that calendar month across the source years;"
    " it never measures visitors, tourism, visits per day, or personal risk."
    " Scores and ordering were computed by application code, not by the language model."
    " Do not assert current bookability. Return short plain prose, not a table or numbered list."
)
T8_SUMMARY_SYSTEM += T8_SUMMARY_GUARD
APP_MODEL_CONTEXT_COMPACT_THRESHOLD_CHARS = 18000
APP_ANSWER_TASK_GUIDANCE = {
    "nearby": (
        " The current task is the nearby-hotel follow-up in answer_focus. Prioritize nearby_reference,"
        " nearby_radius_km, nearby_price_comparison and nearby alternatives. Name the application's"
        " reference hotel as automatically selected unless the user explicitly named it. Distinguish"
        " returned_nearby_count hotel rows from priced_nearby_count quoted hotels; an unpriced row"
        " is not a quote. Use the computed cheaper_within_budget_count to state whether lower-priced"
        " quotes were found within the radius. If none were found, say so clearly."
        " If reference_nightly is null, explain that a lower-price comparison is unavailable. Distances are"
        " straight-line distances. Do not replace this with the separate excluded-area hotel comparison."
    ),
    "neighbourhoods": (
        " The current task is the neighbourhood recommendation in answer_focus. Use top_neighbourhoods,"
        " matching_attraction_count and top_places to answer the user's stated preferences. For museums,"
        " name relevant museums and compare the ranked neighbourhoods and budget-eligible hotel counts."
        " If reference_quote_context is true, describe hotel_query dates and prices as a saved reference"
        " example, never as the user's booked or chosen travel dates. The excluded-area hotel comparison"
        " is separate from this ranked-neighbourhood question."
    ),
}
