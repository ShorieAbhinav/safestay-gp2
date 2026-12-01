from pyspark.sql import SparkSession

def get_spark():
    return (
        SparkSession.builder.master("local[*]")
        .appName("safestay")
        .config("spark.driver.memory", "4g")
        .config("spark.sql.session.timeZone", "America/Chicago")
        .getOrCreate()
    )
