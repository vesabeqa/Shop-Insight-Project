"""Spark batch job: monthly report by category (ETL).

Extract   read sales, sale_items, products and categories from MySQL (JDBC)
Transform check the rows, join them, aggregate per business, month and
          category, then add the share of revenue, the growth compared with
          the previous month and the rank (window functions)
Load      write the result to the table monthly_category_report
Check     compare the totals with the daily_totals table that the API keeps

Run it from the project folder:
  docker compose exec spark-master /opt/spark/bin/spark-submit \
    --master spark://spark-master:7077 \
    --packages com.mysql:mysql-connector-j:8.4.0 \
    --conf spark.jars.ivy=/tmp/.ivy2 \
    --conf spark.sql.shuffle.partitions=8 \
    /opt/spark-apps/jobs/monthly_report.py

Add --dry-run at the end to calculate and show the report without saving it.
"""
import argparse
import os
import sys
import time

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

DRIVER = "com.mysql.cj.jdbc.Driver"
PARTITIONS = 4


def setting(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        sys.exit(f"Environment variable {name} is not set (see compose.yaml).")
    return value


HOST = setting("MYSQL_HOST")
PORT = os.environ.get("MYSQL_PORT", "3306")
DATABASE = setting("MYSQL_DATABASE")
USER = setting("MYSQL_USER")
PASSWORD = setting("MYSQL_PASSWORD")

# Development settings: no TLS inside the Docker network
URL = (
    f"jdbc:mysql://{HOST}:{PORT}/{DATABASE}"
    "?useSSL=false&allowPublicKeyRetrieval=true"
)


def reader(spark, query: str):
    return (
        spark.read.format("jdbc")
        .option("url", URL)
        .option("driver", DRIVER)
        .option("user", USER)
        .option("password", PASSWORD)
        .option("dbtable", f"({query}) AS t")
        .option("fetchsize", "10000")
    )


def read_small(spark, query: str):
    return reader(spark, query).load()


def read_big(spark, query: str, table: str):
    """Read a big table in parallel, split by the id column."""
    bounds = read_small(
        spark, f"SELECT MIN(id) AS low, MAX(id) AS high FROM {table}"
    ).first()
    if bounds["low"] is None:
        return None
    return (
        reader(spark, query)
        .option("partitionColumn", "id")
        .option("lowerBound", str(bounds["low"]))
        .option("upperBound", str(bounds["high"] + 1))
        .option("numPartitions", str(PARTITIONS))
        .load()
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    started = time.perf_counter()
    spark = SparkSession.builder.appName("ShopInsightMonthlyReport").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")

    # ---------------- EXTRACT ----------------
    items = read_big(
        spark,
        "SELECT id, business_id, sale_id, product_id, quantity, unit_price, unit_cost "
        "FROM sale_items",
        "sale_items",
    )
    if items is None:
        print("There are no sales. Nothing to do.")
        spark.stop()
        return 0

    # The month is calculated by MySQL, so there is no time zone conversion
    sales = read_big(
        spark,
        "SELECT id, business_id, DATE_FORMAT(sale_date, '%Y-%m') AS report_month "
        "FROM sales",
        "sales",
    )
    products = read_small(spark, "SELECT id, business_id, category_id FROM products")
    categories = read_small(spark, "SELECT id, business_id, name FROM categories")
    daily_totals = read_small(
        spark,
        "SELECT business_id, sales_count, items_sold, revenue, cost FROM daily_totals",
    )

    items = items.cache()

    # ---------------- TRANSFORM ----------------
    # 1. Data quality: invalid rows are removed and counted
    valid_items = items.filter(
        (F.col("quantity") > 0)
        & (F.col("unit_price") >= 0)
        & (F.col("unit_cost") >= 0)
    )

    # 2. One row per sold product, with its month and category
    facts = (
        valid_items.alias("i")
        .join(
            sales.alias("s"),
            (F.col("i.sale_id") == F.col("s.id"))
            & (F.col("i.business_id") == F.col("s.business_id")),
            "inner",
        )
        .join(
            products.alias("p"),
            (F.col("i.product_id") == F.col("p.id"))
            & (F.col("i.business_id") == F.col("p.business_id")),
            "left",
        )
        .join(
            categories.alias("c"),
            (F.col("p.category_id") == F.col("c.id"))
            & (F.col("p.business_id") == F.col("c.business_id")),
            "left",
        )
        .select(
            F.col("i.business_id").alias("business_id"),
            F.col("s.report_month").alias("report_month"),
            F.col("i.sale_id").alias("sale_id"),
            F.col("p.category_id").alias("category_id"),
            F.coalesce(F.col("c.name"), F.lit("Uncategorized")).alias("category_name"),
            F.col("i.quantity").alias("quantity"),
            (F.col("i.quantity") * F.col("i.unit_price")).alias("revenue"),
            (F.col("i.quantity") * F.col("i.unit_cost")).alias("cost"),
        )
    ).cache()

    total_rows = items.count()
    valid_rows = valid_items.count()
    joined_rows = facts.count()
    print(f"Rows read from sale_items : {total_rows}")
    print(f"Invalid rows removed      : {total_rows - valid_rows}")
    print(f"Rows without a sale       : {valid_rows - joined_rows}")
    print(f"Rows used for the report  : {joined_rows}")

    # 3. Aggregate per business, month and category
    monthly = facts.groupBy(
        "business_id", "report_month", "category_id", "category_name"
    ).agg(
        F.countDistinct("sale_id").alias("sales_count"),
        F.sum("quantity").alias("items_sold"),
        F.sum("revenue").alias("revenue"),
        F.sum("cost").alias("cost"),
    )

    # 4. Window functions: share, growth and rank
    per_month = Window.partitionBy("business_id", "report_month")
    per_category = Window.partitionBy("business_id", "category_name").orderBy(
        "report_month"
    )

    report = (
        monthly.withColumn("profit", F.col("revenue") - F.col("cost"))
        .withColumn(
            "revenue_share_pct",
            F.col("revenue") / F.sum("revenue").over(per_month) * 100,
        )
        .withColumn("previous_revenue", F.lag("revenue").over(per_category))
        .withColumn(
            "revenue_growth_pct",
            F.when(
                F.col("previous_revenue") > 0,
                (F.col("revenue") - F.col("previous_revenue"))
                / F.col("previous_revenue")
                * 100,
            ),
        )
        .withColumn(
            "category_rank",
            F.row_number().over(
                Window.partitionBy("business_id", "report_month").orderBy(
                    F.col("revenue").desc()
                )
            ),
        )
        .withColumn("generated_at", F.current_timestamp())
        .select(
            F.col("business_id").cast("int").alias("business_id"),
            F.col("report_month").alias("report_month"),
            F.col("category_id").cast("int").alias("category_id"),
            F.col("category_name").alias("category_name"),
            F.col("sales_count").cast("int").alias("sales_count"),
            F.col("items_sold").cast("int").alias("items_sold"),
            F.col("revenue").cast("decimal(14,2)").alias("revenue"),
            F.col("cost").cast("decimal(14,2)").alias("cost"),
            F.col("profit").cast("decimal(14,2)").alias("profit"),
            F.col("revenue_share_pct").cast("decimal(5,2)").alias("revenue_share_pct"),
            F.col("revenue_growth_pct").cast("decimal(8,2)").alias("revenue_growth_pct"),
            F.col("category_rank").cast("int").alias("category_rank"),
            F.col("generated_at").alias("generated_at"),
        )
    )

    report = report.cache()
    report_rows = report.count()
    print(f"Report rows               : {report_rows}")
    report.orderBy(F.col("business_id"), F.col("report_month").desc(), "category_rank").show(
        10, truncate=False
    )

    # ---------------- LOAD ----------------
    if args.dry_run:
        print("Dry run: nothing was saved.")
    else:
        (
            report.write.format("jdbc")
            .option("url", URL)
            .option("driver", DRIVER)
            .option("dbtable", "monthly_category_report")
            .option("user", USER)
            .option("password", PASSWORD)
            .option("truncate", "true")
            .option("batchsize", "1000")
            .mode("overwrite")
            .save()
        )
        print(f"Saved {report_rows} rows to monthly_category_report.")

    # ---------------- CHECK ----------------
    spark_totals = facts.groupBy("business_id").agg(
        F.countDistinct("sale_id").alias("sales_count"),
        F.sum("quantity").alias("items_sold"),
        F.sum("revenue").alias("revenue"),
        F.sum("cost").alias("cost"),
    )
    db_totals = daily_totals.groupBy("business_id").agg(
        F.sum("sales_count").alias("db_sales_count"),
        F.sum("items_sold").alias("db_items_sold"),
        F.sum("revenue").alias("db_revenue"),
        F.sum("cost").alias("db_cost"),
    )

    check = spark_totals.join(db_totals, "business_id", "full_outer").select(
        "business_id",
        F.coalesce(F.col("sales_count"), F.lit(0)).alias("spark_sales"),
        F.coalesce(F.col("db_sales_count"), F.lit(0)).alias("daily_totals_sales"),
        F.coalesce(F.col("revenue"), F.lit(0)).alias("spark_revenue"),
        F.coalesce(F.col("db_revenue"), F.lit(0)).alias("daily_totals_revenue"),
        F.coalesce(F.col("cost"), F.lit(0)).alias("spark_cost"),
        F.coalesce(F.col("db_cost"), F.lit(0)).alias("daily_totals_cost"),
        F.coalesce(F.col("items_sold"), F.lit(0)).alias("spark_items"),
        F.coalesce(F.col("db_items_sold"), F.lit(0)).alias("daily_totals_items"),
    )

    print("Reconciliation with daily_totals:")
    check.orderBy("business_id").show(truncate=False)

    mismatches = check.filter(
        (F.col("spark_sales") != F.col("daily_totals_sales"))
        | (F.col("spark_items") != F.col("daily_totals_items"))
        | (F.abs(F.col("spark_revenue") - F.col("daily_totals_revenue")) > 0.005)
        | (F.abs(F.col("spark_cost") - F.col("daily_totals_cost")) > 0.005)
    ).count()

    seconds = time.perf_counter() - started
    print(f"Job finished in {seconds:.1f} seconds.")

    spark.stop()

    if mismatches:
        print(f"RECONCILIATION: MISMATCH in {mismatches} business(es)")
        return 1
    print("RECONCILIATION: OK, Spark and daily_totals give the same totals")
    return 0


if __name__ == "__main__":
    sys.exit(main())
