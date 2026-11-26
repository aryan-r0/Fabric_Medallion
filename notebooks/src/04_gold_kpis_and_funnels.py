# %% [markdown]
# # 04 · Gold — KPI table, conversion funnels, cohorts and data-quality scorecard
#
# **Layer:** Gold (business metrics)
# **Default lakehouse for this notebook:** `LH_Gold`
# **Reads:** `LH_Gold.model.*` (from notebook 03) and `LH_Silver.dq.dq_results`
# **Writes:** `LH_Gold` → schema `kpi`
#
# | Table | What it is |
# |---|---|
# | `kpi_definitions` | the KPI catalogue: name, category, formula, unit, direction, target rule, Power BI format |
# | `kpi_monthly` | **the KPI table**: one row per KPI per month with actual, target, prior month, prior year, variance and RAG status |
# | `funnel_monthly` | stage counts and conversion % for the three funnels, by cohort month |
# | `customer_cohorts` | monthly retention matrix (cohort = month of first purchase) |
# | `dq_scorecard` | latest Silver data-quality results, ready for a Power BI page |
#
# **Targets.** Olist never published targets, so this notebook uses two transparent rules:
# * *fixed* benchmark targets for rates (for example on-time delivery 93%, average review 4.1);
# * *run-rate* targets for volumes: the trailing 3-month average + 5% growth.
#
# Status: **On Track** when the target is met, **At Risk** when within the KPI's tolerance, else **Off Track**.

# %% tags=["parameters"]
# ---- Parameters ----
SILVER_LAKEHOUSE = "LH_Silver"
DQ_SCHEMA = "dq"
GOLD_SCHEMA = "model"
KPI_SCHEMA = "kpi"
EXPECTED_DEFAULT_LAKEHOUSE = "LH_Gold"
RUN_RATE_GROWTH = 0.05            # volume targets = trailing 3-month average * (1 + growth)
MAX_COHORT_MONTHS = 12            # retention matrix width

# %%
# ---- Helpers ----
from functools import reduce
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

spark.conf.set("spark.fabric.resourceProfile", "readHeavyForPBI")
spark.conf.set("spark.sql.parquet.vorder.default", "true")


def check_default_lakehouse(expected):
    if not expected:
        return
    try:
        actual = notebookutils.runtime.context.get("defaultLakehouseName")  # noqa: F821 (Fabric built-in)
    except NameError:
        print("notebookutils not found (not running in Fabric) - skipping the lakehouse check")
        return
    if actual != expected:
        raise RuntimeError(f"This notebook must use '{expected}' as its DEFAULT lakehouse (current: {actual}).")
    print(f"OK - default lakehouse is {actual}")


def gold(table):
    return f"{GOLD_SCHEMA}.{table}"


def tgt(table):
    return f"{KPI_SCHEMA}.{table}"


def silver_dq(table):
    return f"{SILVER_LAKEHOUSE}.{DQ_SCHEMA}.{table}" if SILVER_LAKEHOUSE else f"{DQ_SCHEMA}.{table}"


def safe_div(numerator, denominator):
    """Division that returns null for 0 or null denominators (ANSI-safe, like DAX DIVIDE)."""
    n = F.col(numerator) if isinstance(numerator, str) else numerator
    d = F.col(denominator) if isinstance(denominator, str) else denominator
    return F.when(d != 0, n / d)


def write_kpi(df: DataFrame, table: str):
    df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(tgt(table))
    print(f"{tgt(table):<28} {spark.table(tgt(table)).count():>8,} rows")


check_default_lakehouse(EXPECTED_DEFAULT_LAKEHOUSE)
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {KPI_SCHEMA}")

dim_date = spark.table(gold("dim_date"))
months = (dim_date.filter("is_in_analysis_window")
          .select("month_start_date").distinct())

cal = dim_date.select("date_key", "month_start_date")
fo = spark.table(gold("fact_orders")).join(cal, F.col("order_date_key") == F.col("date_key")).drop("date_key")
foi = spark.table(gold("fact_order_items")).join(cal, F.col("order_date_key") == F.col("date_key")).drop("date_key")
leads = spark.table(gold("fact_leads"))
leads_by_contact = leads.join(cal, F.col("first_contact_date_key") == F.col("date_key")).drop("date_key")
leads_by_won = leads.join(cal, F.col("won_date_key") == F.col("date_key")).drop("date_key")

# %% [markdown]
# ## KPI catalogue
# `format_string` is used by Power BI (dynamic format string) so every KPI shows in its own unit.

# %%
KPIS = [
    # id, name, category, description, formula, unit, direction, target_method, target, tolerance, format, order, dax_measure
    ("gmv", "GMV", "Sales", "Gross merchandise value of valid (not cancelled/unavailable) orders: item price + freight",
     "SUM(item_value) WHERE is_valid_order", "BRL", "higher", "run_rate", None, 0.05, "R$ #,0", 1, "GMV"),
    ("orders", "Valid Orders", "Sales", "Number of orders that were not cancelled or unavailable",
     "COUNT(order_id) WHERE is_valid_order", "count", "higher", "run_rate", None, 0.05, "#,0", 2, "Valid Orders"),
    ("aov", "Average Order Value", "Sales", "GMV divided by valid orders that contain items",
     "GMV / valid orders with items", "BRL", "higher", "fixed", 160.0, 0.05, "R$ #,0.00", 3, "AOV"),
    ("freight_ratio", "Freight % of GMV", "Sales", "Share of order value paid as freight",
     "SUM(freight_value) / SUM(order_value)", "%", "lower", "fixed", 0.15, 0.05, "0.0%", 4, "Freight % of GMV"),
    ("customers", "Active Customers", "Customers", "Distinct customers with at least one valid order in the month",
     "DISTINCTCOUNT(customer_sk) WHERE is_valid_order", "count", "higher", "run_rate", None, 0.05, "#,0", 5, "Active Customers"),
    ("new_customers", "New Customers", "Customers", "Customers whose first valid order happened in the month",
     "COUNT(orders) WHERE is_first_purchase", "count", "higher", "run_rate", None, 0.05, "#,0", 6, "New Customers"),
    ("returning_share", "Returning Customer %", "Customers", "Share of the month's customers who had bought before",
     "customers with a repeat purchase / active customers", "%", "higher", "fixed", 0.04, 0.10, "0.0%", 7, "Returning Customer %"),
    ("on_time_rate", "On-Time Delivery %", "Operations", "Delivered orders that arrived on or before the promised date",
     "COUNT(is_on_time) / COUNT(delivered with date)", "%", "higher", "fixed", 0.93, 0.03, "0.0%", 8, "On-Time Delivery %"),
    ("avg_delivery_days", "Avg Delivery Days", "Operations", "Average days from purchase to delivery (delivered orders)",
     "AVERAGE(delivery_days)", "days", "lower", "fixed", 12.0, 0.10, "0.0", 9, "Avg Delivery Days"),
    ("cancel_rate", "Cancellation %", "Operations", "Orders cancelled or unavailable as a share of all orders",
     "COUNT(is_cancelled) / COUNT(orders)", "%", "lower", "fixed", 0.01, 0.25, "0.00%", 10, "Cancellation %"),
    ("dispatch_sla", "Seller Dispatch SLA %", "Operations", "Items handed to the carrier before the seller's shipping limit",
     "COUNT(is_dispatched_on_time) / COUNT(dispatched items)", "%", "higher", "fixed", 0.92, 0.03, "0.0%", 11, "Seller Dispatch SLA %"),
    ("avg_review", "Avg Review Score", "Satisfaction", "Average of the latest review score per order (1-5)",
     "AVERAGE(review_score)", "score", "higher", "fixed", 4.10, 0.025, "0.00", 12, "Avg Review Score"),
    ("positive_review_rate", "Positive Review %", "Satisfaction", "Reviews with 4 or 5 stars",
     "COUNT(score >= 4) / COUNT(reviews)", "%", "higher", "fixed", 0.78, 0.03, "0.0%", 13, "Positive Review %"),
    ("perfect_order_rate", "Perfect Order %", "Satisfaction", "Delivered orders that were on time AND rated 4-5 stars",
     "COUNT(is_perfect_order) / COUNT(delivered)", "%", "higher", "fixed", 0.75, 0.05, "0.0%", 14, "Perfect Order %"),
    ("mqls", "Marketing Qualified Leads", "Marketing", "Leads that requested contact (by first-contact month)",
     "COUNT(mql_id)", "count", "higher", "run_rate", None, 0.05, "#,0", 15, "MQLs"),
    ("lead_conversion", "Lead Conversion %", "Marketing", "Share of the month's MQL cohort that became a won deal",
     "won deals / MQLs (by first-contact month)", "%", "higher", "fixed", 0.12, 0.15, "0.0%", 16, "Lead Conversion %"),
    ("deals_won", "Deals Won", "Marketing", "Sellers signed by the sales team (by won month)",
     "COUNT(is_won) by won date", "count", "higher", "run_rate", None, 0.05, "#,0", 17, "Deals Won"),
    ("days_to_close", "Avg Days to Close", "Marketing", "Average days from first contact to won deal (by won month)",
     "AVERAGE(days_to_close)", "days", "lower", "fixed", 45.0, 0.15, "0.0", 18, "Avg Days to Close"),
]
kpi_definitions = spark.createDataFrame(KPIS, (
    "kpi_id string, kpi_name string, category string, description string, formula string, unit string, "
    "direction string, target_method string, fixed_target double, tolerance_pct double, format_string string, "
    "display_order int, dax_measure string"))
kpi_definitions = kpi_definitions.withColumn(
    "target_rule",
    F.when(F.col("target_method") == "fixed", F.concat(F.lit("Fixed benchmark: "), F.col("fixed_target").cast("string")))
     .otherwise(F.lit(f"Run rate: trailing 3-month average + {int(RUN_RATE_GROWTH * 100)}%")))
write_kpi(kpi_definitions, "kpi_definitions")

# %% [markdown]
# ## Monthly actuals → targets → variance → status  (`kpi_monthly`)

# %%
def i(c):
    return F.col(c).cast("int")


valid_orders = fo.filter("is_valid_order")
actual_parts = [
    ("gmv", foi.filter("is_valid_order"), F.sum("item_value")),
    ("orders", valid_orders, F.count("*")),
    ("aov", valid_orders.filter("has_items"), safe_div(F.sum("order_value"), F.count("*"))),
    ("freight_ratio", valid_orders.filter("has_items"), safe_div(F.sum("freight_value"), F.sum("order_value"))),
    ("customers", valid_orders, F.countDistinct("customer_sk")),
    ("new_customers", valid_orders.filter("is_first_purchase"), F.count("*")),
    ("returning_share", valid_orders,
     safe_div(F.countDistinct(F.when(F.col("is_repeat_purchase"), F.col("customer_sk"))), F.countDistinct("customer_sk"))),
    ("on_time_rate", fo.filter(F.col("is_on_time").isNotNull()), F.avg(i("is_on_time"))),
    ("avg_delivery_days", fo, F.avg("delivery_days")),
    ("cancel_rate", fo, F.avg(i("is_cancelled"))),
    ("dispatch_sla", foi.filter(F.col("is_dispatched_on_time").isNotNull()), F.avg(i("is_dispatched_on_time"))),
    ("avg_review", fo, F.avg("review_score")),
    ("positive_review_rate", fo.filter("has_review"), F.avg(i("is_positive_review"))),
    ("perfect_order_rate", fo.filter("reached_delivered"), F.avg(i("is_perfect_order"))),
    ("mqls", leads_by_contact, F.count("*")),
    ("lead_conversion", leads_by_contact, F.avg(i("is_won"))),
    ("deals_won", leads_by_won.filter("is_won"), F.count("*")),
    ("days_to_close", leads_by_won.filter("is_won"), F.avg("days_to_close")),
]
actuals = reduce(DataFrame.unionByName, [
    df.groupBy("month_start_date").agg(expr.cast("double").alias("actual_value")).withColumn("kpi_id", F.lit(kpi_id))
    for kpi_id, df, expr in actual_parts
]).join(months, "month_start_date")          # keep the analysis window only

w_kpi = Window.partitionBy("kpi_id").orderBy("month_start_date")
w_trailing = w_kpi.rowsBetween(-3, -1)

kpi = (actuals.join(kpi_definitions.select("kpi_id", "direction", "target_method", "fixed_target", "tolerance_pct"), "kpi_id")
    .withColumn("prior_month_value", F.lag("actual_value").over(w_kpi))
    .withColumn("trailing_3m_avg", F.when(F.count("actual_value").over(w_trailing) == 3, F.avg("actual_value").over(w_trailing)))
    .withColumn("target_value", F.when(F.col("target_method") == "fixed", F.col("fixed_target"))
                                 .otherwise(F.col("trailing_3m_avg") * (1 + RUN_RATE_GROWTH))))
prior_year = kpi.select("kpi_id", F.add_months("month_start_date", 12).alias("month_start_date"),
                        F.col("actual_value").alias("prior_year_value"))
kpi = kpi.join(prior_year, ["kpi_id", "month_start_date"], "left")

higher = F.col("direction") == "higher"
meets = F.when(higher, F.col("actual_value") >= F.col("target_value")).otherwise(F.col("actual_value") <= F.col("target_value"))
within = F.when(higher, F.col("actual_value") >= F.col("target_value") * (1 - F.col("tolerance_pct"))) \
          .otherwise(F.col("actual_value") <= F.col("target_value") * (1 + F.col("tolerance_pct")))
improved = F.when(higher, F.col("actual_value") > F.col("prior_month_value")).otherwise(F.col("actual_value") < F.col("prior_month_value"))

kpi_monthly = (kpi
    .withColumn("variance_to_target", F.col("actual_value") - F.col("target_value"))
    .withColumn("variance_to_target_pct", safe_div("variance_to_target", F.abs(F.col("target_value"))))
    .withColumn("mom_change_pct", safe_div(F.col("actual_value") - F.col("prior_month_value"), F.abs(F.col("prior_month_value"))))
    .withColumn("yoy_change_pct", safe_div(F.col("actual_value") - F.col("prior_year_value"), F.abs(F.col("prior_year_value"))))
    .withColumn("status", F.when(F.col("target_value").isNull(), "No Target")
                           .when(meets, "On Track").when(within, "At Risk").otherwise("Off Track"))
    .withColumn("status_rank", F.when(F.col("status") == "On Track", 1).when(F.col("status") == "At Risk", 2)
                                .when(F.col("status") == "Off Track", 3).otherwise(0))
    .withColumn("status_color", F.when(F.col("status") == "On Track", "#2E7D32").when(F.col("status") == "At Risk", "#F9A825")
                                 .when(F.col("status") == "Off Track", "#C62828").otherwise("#9E9E9E"))
    .withColumn("trend", F.when(F.col("prior_month_value").isNull(), "-")
                          .when(F.col("actual_value") == F.col("prior_month_value"), "Flat")
                          .when(improved, "Improving").otherwise("Worsening"))
    .withColumn("month_date_key", F.date_format("month_start_date", "yyyyMMdd").cast("int"))
    .withColumn("year_month", F.date_format("month_start_date", "yyyy-MM"))
    # latest month *with data* for each KPI (marketing data ends earlier than order data)
    .withColumn("is_latest_month", F.col("month_start_date") == F.max("month_start_date").over(Window.partitionBy("kpi_id")))
    .select("kpi_id", "month_date_key", "month_start_date", "year_month", "actual_value", "target_value",
            "prior_month_value", "prior_year_value", "variance_to_target", "variance_to_target_pct", "mom_change_pct",
            "yoy_change_pct", "status", "status_rank", "status_color", "trend", "is_latest_month"))
write_kpi(kpi_monthly, "kpi_monthly")

display(spark.table(tgt("kpi_monthly")).filter("is_latest_month")
        .join(kpi_definitions.select("kpi_id", "kpi_name", "display_order"), "kpi_id")
        .select("kpi_name", F.round("actual_value", 4).alias("actual"), F.round("target_value", 4).alias("target"), "status", "trend")
        .orderBy("display_order"))

# %% [markdown]
# ## Conversion funnels by cohort month (`funnel_monthly`)
# * **Seller Acquisition** (cohort = month of first contact): MQL → deal won → active seller
# * **Order Fulfilment** (cohort = purchase month): placed → approved → shipped → delivered → on time → perfect
# * **Customer Retention** (cohort = month of first purchase): 1st → 2nd → 3rd valid purchase

# %%
stages = spark.table(gold("funnel_stage"))

acq = leads_by_contact.groupBy("month_start_date").agg(
    F.count("*").alias("s1"), F.sum(i("is_won")).alias("s2"), F.sum(i("is_activated")).alias("s3"))
ful = fo.groupBy("month_start_date").agg(
    F.count("*").alias("s1"), F.sum(i("reached_approved")).alias("s2"), F.sum(i("reached_shipped")).alias("s3"),
    F.sum(i("reached_delivered")).alias("s4"), F.sum(i("reached_on_time")).alias("s5"), F.sum(i("is_perfect_order")).alias("s6"))
cust_orders = valid_orders.groupBy("customer_sk").agg(F.min("month_start_date").alias("month_start_date"),
                                                      F.max("customer_order_seq").alias("orders"))
ret = cust_orders.groupBy("month_start_date").agg(
    F.count("*").alias("s1"), F.sum((F.col("orders") >= 2).cast("int")).alias("s2"),
    F.sum((F.col("orders") >= 3).cast("int")).alias("s3"))


def unpivot(df, funnel, n):
    return reduce(DataFrame.unionByName, [
        df.select("month_start_date", F.lit(funnel).alias("funnel_name"), F.lit(k).alias("stage_order"),
                  F.col(f"s{k}").cast("long").alias("entities")) for k in range(1, n + 1)])


w_f = Window.partitionBy("funnel_name", "month_start_date").orderBy("stage_order")
funnel_monthly = (reduce(DataFrame.unionByName, [unpivot(acq, "Seller Acquisition", 3), unpivot(ful, "Order Fulfilment", 6),
                                                unpivot(ret, "Customer Retention", 3)])
    .join(stages.select("funnel_name", "stage_order", "stage_name"), ["funnel_name", "stage_order"])
    .withColumn("first_stage_entities", F.first("entities").over(w_f))
    .withColumn("previous_stage_entities", F.lag("entities").over(w_f))
    .withColumn("pct_of_first_stage", safe_div("entities", "first_stage_entities"))
    .withColumn("pct_of_previous_stage", F.when(F.col("stage_order") == 1, F.lit(1.0))
                                          .otherwise(safe_div("entities", "previous_stage_entities")))
    .withColumn("cohort_month_key", F.date_format("month_start_date", "yyyyMMdd").cast("int"))
    .withColumnRenamed("month_start_date", "cohort_month")
    .select("funnel_name", "cohort_month", "cohort_month_key", "stage_order", "stage_name", "entities",
            "pct_of_previous_stage", "pct_of_first_stage"))
write_kpi(funnel_monthly, "funnel_monthly")

display(spark.table(tgt("funnel_monthly")).groupBy("funnel_name", "stage_order", "stage_name")
        .agg(F.sum("entities").alias("entities")).orderBy("funnel_name", "stage_order"))

# %% [markdown]
# ## Customer retention cohorts (`customer_cohorts`)

# %%
first_month = valid_orders.filter("is_first_purchase").select("customer_sk", F.col("month_start_date").alias("cohort_month"))
activity = valid_orders.select("customer_sk", F.col("month_start_date").alias("activity_month")).distinct()
cohorts = (activity.join(first_month, "customer_sk")
    .withColumn("months_since_first", F.months_between("activity_month", "cohort_month").cast("int"))
    .filter(F.col("months_since_first").between(0, MAX_COHORT_MONTHS))
    .groupBy("cohort_month", "months_since_first").agg(F.countDistinct("customer_sk").alias("active_customers")))
sizes = cohorts.filter("months_since_first = 0").select("cohort_month", F.col("active_customers").alias("cohort_size"))
customer_cohorts = (cohorts.join(sizes, "cohort_month")
    .join(months.withColumnRenamed("month_start_date", "cohort_month"), "cohort_month")     # analysis-window cohorts
    .withColumn("retention_pct", safe_div("active_customers", "cohort_size"))
    .withColumn("cohort_month_key", F.date_format("cohort_month", "yyyyMMdd").cast("int"))
    .withColumn("cohort_label", F.date_format("cohort_month", "yyyy-MM"))
    .select("cohort_month", "cohort_month_key", "cohort_label", "months_since_first", "cohort_size", "active_customers", "retention_pct"))
write_kpi(customer_cohorts, "customer_cohorts")

# %% [markdown]
# ## Data-quality scorecard (latest Silver run)

# %%
dq = spark.table(silver_dq("dq_results"))
latest_run = dq.agg(F.max("run_id")).first()[0]
dq_scorecard = (dq.filter(F.col("run_id") == latest_run)
    .withColumn("passed_rows", F.col("total_rows") - F.col("failed_rows"))
    .withColumn("pass_rate", F.col("pass_rate_pct") / 100.0)
    .select("run_id", "table_name", "rule_name", "dimension", "severity", "status", "total_rows", "failed_rows",
            "passed_rows", "pass_rate", "checked_at"))
write_kpi(dq_scorecard, "dq_scorecard")

# %% [markdown]
# ## Sanity checks

# %%
km = spark.table(tgt("kpi_monthly"))
n_months = months.count()
problems = []
for kpi_id, *_ in KPIS:
    n = km.filter(F.col("kpi_id") == kpi_id).count()
    if n == 0:
        problems.append(f"{kpi_id}: no rows")
rates = [k[0] for k in KPIS if k[5] == "%"]
bad_rates = km.filter(F.col("kpi_id").isin(rates) & ~F.col("actual_value").between(0, 1)).count()
if bad_rates:
    problems.append(f"{bad_rates} rate values outside 0-1")
dupes = km.groupBy("kpi_id", "month_date_key").count().filter("count > 1").count()
if dupes:
    problems.append(f"{dupes} duplicate KPI-month rows")
if problems:
    raise AssertionError("KPI checks failed: " + "; ".join(problems))
print(f"KPI table OK: {km.count()} rows for {len(KPIS)} KPIs over {n_months} months.")
display(km.groupBy("status").count().orderBy("status"))
