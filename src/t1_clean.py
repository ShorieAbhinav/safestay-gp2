import json
from pyspark.sql import functions as F
from config import RAW_PARQUET, CLEAN_PARQUET, CLEAN_LOG, BOUNDARIES_FILE, CITY_BBOX
from spark_session import get_spark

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
df = step("after dropping rows outside Chicago", df.filter(inside))

clean = df.select(
    "id", "incident_time",
    F.year("incident_time").alias("year"), F.month("incident_time").alias("month"),
    "neighbourhood", "primary_type", "description", "lat", "lon",
)
CLEAN_LOG.parent.mkdir(parents=True, exist_ok=True)
clean.write.mode("overwrite").parquet(str(CLEAN_PARQUET))

CLEAN_LOG.write_text(json.dumps(log, indent=2))
prev = None
for name, n in log:
    print(f"{name}: {n}" + (f" (removed {prev - n})" if prev is not None else ""))
    prev = n