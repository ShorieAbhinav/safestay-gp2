import os, json, requests
from config import INCIDENTS_URL, START_DATE, END_DATE

headers = {"X-App-Token": os.environ.get("SOCRATA_APP_TOKEN", "")}
params = {
    "$where": f"date between '{START_DATE}' and '{END_DATE}'",
    "$limit": 1000,
    "$offset": 0,
}

r = requests.get(INCIDENTS_URL, headers=headers, params=params, timeout=60)
r.raise_for_status()
rows = r.json()
print(len(rows), "rows")
print(json.dumps(rows[0], indent=2))
print("columns:", sorted({k for row in rows for k in row}))