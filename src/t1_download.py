import os, json, time, requests
from config import INCIDENTS_URL, START_DATE, END_DATE, PAGE_SIZE, RAW_CACHE_DIR

headers = {"X-App-Token": os.environ["SOCRATA_APP_TOKEN"]}
where = f"date between '{START_DATE}' and '{END_DATE}'"
RAW_CACHE_DIR.mkdir(parents=True, exist_ok=True)

offset = 0

def fetch_page(params, attempts=5):
    for attempt in range(attempts):
        try:
            r = requests.get(INCIDENTS_URL, headers=headers, params=params, timeout=300)
            r.raise_for_status()
            return r.json()
        except requests.exceptions.RequestException:
            if attempt == attempts - 1:
                raise
            time.sleep(10 * (attempt + 1))
while True:
    page_file = RAW_CACHE_DIR / f"page_{offset:07d}.json"
    if page_file.exists():
        rows = json.loads(page_file.read_text())["rows"]
    else:
        params = {"$where": where, "$order": "id", "$limit": PAGE_SIZE, "$offset": offset}
        rows = fetch_page(params)
        page_file.write_text(json.dumps({"retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "rows": rows}))
        time.sleep(1)
    print(offset, len(rows))
    if len(rows) < PAGE_SIZE:
        break
    offset += PAGE_SIZE
