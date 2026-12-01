from pyspark.sql import functions as F, Window
from config import CATEGORIZED_PARQUET, NEIGHBOURHOOD_MONTH
from spark_session import get_spark

spark = get_spark()
df = spark.read.parquet(str(CATEGORIZED_PARQUET))
keys = ["neighbourhood", "year", "month"]

def count_if(category):
    return F.sum(F.when(F.col("category") == category, 1).otherwise(0))

counts = df.groupBy(*keys).agg(
    F.count("*").alias("total"),
    count_if("crimes against persons").alias("persons"),
    count_if("crimes against property").alias("property"),
    count_if("other").alias("other"),
)

by_rank = Window.partitionBy(*keys).orderBy(F.desc("n"), "primary_type")
top = (
    df.groupBy(*keys, "primary_type").agg(F.count("*").alias("n"))
    .withColumn("rank", F.row_number().over(by_rank))
    .filter(F.col("rank") <= 3)
    .groupBy(*keys).pivot("rank", [1, 2, 3]).agg(F.first("primary_type"))
    .withColumnRenamed("1", "top1_offence")
    .withColumnRenamed("2", "top2_offence")
    .withColumnRenamed("3", "top3_offence")
)

grid = (
    df.select("neighbourhood").distinct()
    .crossJoin(spark.createDataFrame([(y,) for y in (2022, 2023, 2024)], ["year"]))
    .crossJoin(spark.createDataFrame([(m,) for m in range(1, 13)], ["month"]))
)
table = (
    grid.join(counts, keys, "left").join(top, keys, "left")
    .fillna(0, subset=["total", "persons", "property", "other"])
    .orderBy(*keys)
)

out = table.toPandas()
assert (out["total"] == out["persons"] + out["property"] + out["other"]).all()
assert out["total"].sum() == df.count()
NEIGHBOURHOOD_MONTH.parent.mkdir(parents=True, exist_ok=True)
out.to_parquet(NEIGHBOURHOOD_MONTH, index=False)
print(len(out), "rows,", out["neighbourhood"].nunique(), "neighbourhoods")
print(out.head(6).to_string())