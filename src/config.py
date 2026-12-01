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