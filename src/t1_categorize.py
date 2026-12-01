from pyspark.sql import functions as F
from categories import PERSONS, PROPERTY
from config import CLEAN_PARQUET, CATEGORIZED_PARQUET
from spark_session import get_spark

spark = get_spark()
df = spark.read.parquet(str(CLEAN_PARQUET))

category = (
    F.when(F.col("primary_type").isin(PERSONS), "crimes against persons")
    .when(F.col("primary_type").isin(PROPERTY), "crimes against property")
    .otherwise("other")
)
df = df.withColumn("category", category)
df.write.mode("overwrite").parquet(str(CATEGORIZED_PARQUET))

result = spark.read.parquet(str(CATEGORIZED_PARQUET))
result.groupBy("category", "primary_type").count().orderBy("category", F.desc("count")).show(60, truncate=False)
result.groupBy("category").count().show()