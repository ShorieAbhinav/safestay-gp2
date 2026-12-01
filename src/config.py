from pathlib import Path

CITY = "Chicago"
INCIDENTS_URL = "https://data.cityofchicago.org/resource/ijzp-q8t2.json"
NEIGHBOURHOOD_FIELD = "community_area"
START_DATE = "2022-01-01T00:00:00"
END_DATE = "2024-12-31T23:59:59"
PAGE_SIZE = 50000
ROOT = Path(__file__).resolve().parent.parent
RAW_CACHE_DIR = ROOT / "cache" / "chicago_raw"
RAW_PARQUET = ROOT / "data" / "raw" / "chicago_raw.parquet"