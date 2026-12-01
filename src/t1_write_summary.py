import json
from pyspark.sql import functions as F
from config import CLEAN_LOG, CATEGORIZED_PARQUET, NEIGHBOURHOOD_MONTH, T1_SUMMARY
from spark_session import get_spark
import pandas as pd

log = json.loads(CLEAN_LOG.read_text())
df = get_spark().read.parquet(str(CATEGORIZED_PARQUET))
first, last = df.agg(F.min("incident_time"), F.max("incident_time")).first()
table = pd.read_parquet(NEIGHBOURHOOD_MONTH)

lines = ["Task 1 summary: Chicago incident reports", ""]
prev = None
for name, n in log:
    removed = f" (removed {prev - n})" if prev is not None else ""
    lines.append(f"{name}: {n}{removed}")
    prev = n
lines += [
    "",
    f"Neighbourhoods (community areas): {table['neighbourhood'].nunique()}",
    f"Table rows (neighbourhood x year x month): {len(table)}",
    f"Date range: {first:%Y-%m-%d} to {last:%Y-%m-%d}",
]
T1_SUMMARY.write_text("\n".join(lines) + "\n")
print(T1_SUMMARY.read_text())