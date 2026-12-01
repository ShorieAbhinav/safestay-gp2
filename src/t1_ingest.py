from pyspark.sql import functions as F
from config import RAW_CACHE_DIR, RAW_PARQUET
from spark_session import get_spark

spark = get_spark()
pages = spark.read.option("multiLine", True).json(str(RAW_CACHE_DIR))
raw = pages.select(F.explode("rows").alias("r")).select("r.*").drop("location")

RAW_PARQUET.parent.mkdir(parents=True, exist_ok=True)
raw.write.mode("overwrite").parquet(str(RAW_PARQUET))

saved = spark.read.parquet(str(RAW_PARQUET))
print("rows:", saved.count())
saved.printSchema()