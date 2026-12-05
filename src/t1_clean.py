import json
from pyspark.sql import functions as F
from config import RAW_PARQUET, CLEAN_PARQUET, CLEAN_LOG, BOUNDARIES_FILE, CITY_BBOX
from spark_session import get_spark
import os
from pathlib import Path
import pandas as pd

os.environ["PYTHONPATH"] = str(Path(__file__).parent) + os.pathsep + os.environ.get("PYTHONPATH", "")
from geo import prepare_boundaries, find_neighbourhood

spark = get_spark()
df = spark.read.parquet(str(RAW_PARQUET))
log = [("rows at start", df.count())]

def step(name, frame):
    log.append((name, frame.count()))
    return frame

df = step("after dropping duplicate ids", df.dropDuplicates(["id"]))

df = df.withColumn("incident_time", F.to_timestamp("date"))
df = step("after dropping rows without a date", df.filter(F.col("incident_time").isNotNull()))

features = json.loads(BOUNDARIES_FILE.read_text())["features"]
areas = spark.createDataFrame(
    [(int(f["properties"]["area_numbe"]), f["properties"]["community"]) for f in features],
    ["area_num", "neighbourhood"],
)
df = df.withColumn("area_num", F.col("community_area").cast("int"))
df = step("after dropping rows without a neighbourhood", df.join(areas, "area_num", "inner"))

df = df.withColumn("lat", F.col("latitude").cast("double")).withColumn("lon", F.col("longitude").cast("double"))
df = step("after dropping rows without coordinates", df.filter(F.col("lat").isNotNull() & F.col("lon").isNotNull()))

b = CITY_BBOX
inside = F.col("lat").between(b["lat_min"], b["lat_max"]) & F.col("lon").between(b["lon_min"], b["lon_max"])
df = step("after dropping rows outside the bounding box", df.filter(inside))

prepared = prepare_boundaries(json.loads(BOUNDARIES_FILE.read_text()))
shared = spark.sparkContext.broadcast(prepared)

@F.pandas_udf("string")
def polygon_area(lat: pd.Series, lon: pd.Series) -> pd.Series:
    features = shared.value
    return pd.Series([find_neighbourhood(lo, la, features) for la, lo in zip(lat, lon)])

df = df.withColumn("polygon_area", polygon_area("lat", "lon")).filter(F.col("polygon_area").isNotNull()).persist()
df = step("after dropping rows outside the Chicago polygons", df)
disagree = df.filter(F.col("polygon_area") != F.upper(F.col("neighbourhood"))).count()

clean = df.select(
    "id", "incident_time",
    F.year("incident_time").alias("year"), F.month("incident_time").alias("month"),
    "neighbourhood", "primary_type", "description", "lat", "lon",
)
CLEAN_LOG.parent.mkdir(parents=True, exist_ok=True)
clean.write.mode("overwrite").parquet(str(CLEAN_PARQUET))

prev = None
for name, n in log:
    print(f"{name}: {n}" + (f" (removed {prev - n})" if prev is not None else ""))
    prev = n
print(f"rows whose point falls in a different community area than reported: {disagree}")
CLEAN_LOG.with_name("t1_polygon_check.json").write_text(json.dumps({"rows_point_in_different_area_than_reported": disagree}, indent=2))
CLEAN_LOG.write_text(json.dumps(log, indent=2))