import os, json, time, requests
from config import BOUNDARIES_URL, BOUNDARIES_FILE

headers = {"X-App-Token": os.environ["SOCRATA_APP_TOKEN"]}
r = requests.get(BOUNDARIES_URL, headers=headers, timeout=120)
r.raise_for_status()

BOUNDARIES_FILE.parent.mkdir(parents=True, exist_ok=True)
BOUNDARIES_FILE.write_text(r.text)
BOUNDARIES_FILE.with_suffix(".retrieved_at").write_text(time.strftime("%Y-%m-%dT%H:%M:%S"))

features = r.json()["features"]
print(len(features), "areas")
print(json.dumps(features[0]["properties"], indent=2))
