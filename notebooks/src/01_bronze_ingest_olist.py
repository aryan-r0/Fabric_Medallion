# %% [markdown]
# # 01 · Bronze — Ingest raw Olist files into Delta tables
#
# **Layer:** Bronze (raw, immutable, "as received")
# **Default lakehouse for this notebook:** `LH_Bronze`
# **Reads:** the 11 raw CSV files you uploaded to `LH_Bronze` → `Files/landing/olist/`
# **Writes:** `LH_Bronze` → schema `olist` (11 raw tables) and schema `audit` (`ingestion_log`)
#
# What this notebook does:
# 1. Reads every CSV **as text** (no type inference), so nothing is lost or silently changed
#    (e.g. zip code `01037` stays `01037` instead of becoming the number `1037`).
# 2. Uses `multiLine=True`, because customer review comments contain line breaks inside quoted text.
#    Without it the reviews file parses into 104,162 broken rows instead of the true 99,224.
# 3. Checks every file against a **schema contract** (expected columns) and the published row counts.
# 4. Adds audit columns: `_source_file`, `_source_modified_at`, `_ingested_at`, `_batch_id`, `_record_hash`.
# 5. Writes one Delta table per file and appends a row per table to `audit.ingestion_log`.
#
# > Bronze keeps the data exactly as delivered. Only column *names* are made safe (trimmed, lower-case,
# > BOM removed). Typos such as `product_name_lenght` are kept here and fixed in Silver.

# %% tags=["parameters"]
# ---- Parameters (a pipeline can override these) ----
LANDING_PATH = "Files/landing/olist"       # folder (in LH_Bronze) that holds the 11 raw CSV files
BRONZE_SCHEMA = "olist"                    # schema for the raw tables
AUDIT_SCHEMA = "audit"                     # schema for the ingestion log
EXPECTED_DEFAULT_LAKEHOUSE = "LH_Bronze"   # safety check: the notebook must be attached to this lakehouse
WRITE_MODE = "overwrite"                   # "overwrite" = full refresh of the raw snapshot, "append" = keep every batch
BATCH_ID = ""                              # leave empty to auto-generate (UTC timestamp)

# %%
# ---- Helpers ----
import re
from datetime import datetime, timezone
from pyspark.sql import functions as F
from pyspark.errors import AnalysisException

BATCH_ID = BATCH_ID or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def check_default_lakehouse(expected):
    """Fail fast if the notebook is attached to the wrong default lakehouse."""
    if not expected:
        return
    try:
        actual = notebookutils.runtime.context.get("defaultLakehouseName")  # noqa: F821 (Fabric built-in)
    except NameError:
        print("notebookutils not found (not running in Fabric) - skipping the lakehouse check")
        return
    if actual != expected:
        raise RuntimeError(
            f"This notebook must use '{expected}' as its DEFAULT lakehouse (current: {actual}). "
            "In the Explorer pane, add the lakehouse and set it as default, then run again."
        )
    print(f"OK - default lakehouse is {actual}")


def ensure_schema(schema):
    try:
        spark.sql(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    except Exception as e:  # pragma: no cover - only if the lakehouse does not allow it
        raise RuntimeError(
            f"Could not create schema '{schema}'. Create it in the lakehouse UI "
            f"(Tables > ... > New schema) and run again. Details: {e}"
        )


def tgt(table, schema=BRONZE_SCHEMA):
    return f"{schema}.{table}"


def safe_column_name(name):
    """Trim, drop BOM / zero-width chars, lower-case, non-alphanumerics -> underscore."""
    name = name.replace("﻿", "").replace("​", "").strip().lower()
    name = re.sub(r"[^0-9a-z_]+", "_", name)
    return re.sub(r"_+", "_", name).strip("_")


check_default_lakehouse(EXPECTED_DEFAULT_LAKEHOUSE)
ensure_schema(BRONZE_SCHEMA)
ensure_schema(AUDIT_SCHEMA)
print("Batch id:", BATCH_ID)

# %% [markdown]
# ## Source contract
# One entry per raw file: target table, expected columns (in the original spelling) and the row count
# published on Kaggle. A missing column stops the run. A row-count difference is logged as a warning.

# %%
SOURCES = [
    # ---- Brazilian E-Commerce Public Dataset by Olist (kaggle.com/datasets/olistbr/brazilian-ecommerce)
    dict(file="olist_customers_dataset.csv", table="customers", expected_rows=99_441,
         columns=["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"]),
    dict(file="olist_geolocation_dataset.csv", table="geolocation", expected_rows=1_000_163,
         columns=["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng", "geolocation_city", "geolocation_state"]),
    dict(file="olist_orders_dataset.csv", table="orders", expected_rows=99_441,
         columns=["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at",
                  "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"]),
    dict(file="olist_order_items_dataset.csv", table="order_items", expected_rows=112_650,
         columns=["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"]),
    dict(file="olist_order_payments_dataset.csv", table="order_payments", expected_rows=103_886,
         columns=["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"]),
    dict(file="olist_order_reviews_dataset.csv", table="order_reviews", expected_rows=99_224,
         columns=["review_id", "order_id", "review_score", "review_comment_title", "review_comment_message",
                  "review_creation_date", "review_answer_timestamp"]),
    dict(file="olist_products_dataset.csv", table="products", expected_rows=32_951,
         columns=["product_id", "product_category_name", "product_name_lenght", "product_description_lenght",
                  "product_photos_qty", "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"]),
    dict(file="olist_sellers_dataset.csv", table="sellers", expected_rows=3_095,
         columns=["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"]),
    dict(file="product_category_name_translation.csv", table="product_category_name_translation", expected_rows=71,
         columns=["product_category_name", "product_category_name_english"]),
    # ---- Marketing Funnel by Olist (kaggle.com/datasets/olistbr/marketing-funnel-olist)
    dict(file="olist_marketing_qualified_leads_dataset.csv", table="marketing_qualified_leads", expected_rows=8_000,
         columns=["mql_id", "first_contact_date", "landing_page_id", "origin"]),
    dict(file="olist_closed_deals_dataset.csv", table="closed_deals", expected_rows=842,
         columns=["mql_id", "seller_id", "sdr_id", "sr_id", "won_date", "business_segment", "lead_type",
                  "lead_behaviour_profile", "has_company", "has_gtin", "average_stock", "business_type",
                  "declared_product_catalog_size", "declared_monthly_revenue"]),
]

# Text-only CSV options. multiLine handles the line breaks inside quoted review comments.
CSV_OPTIONS = dict(header=True, inferSchema=False, multiLine=True, quote='"', escape='"', encoding="UTF-8")

# %% [markdown]
# ## Read, validate and land every file as a Delta table

# %%
log_rows = []
missing_files = []

for s in SOURCES:
    path = f"{LANDING_PATH}/{s['file']}"
    started = datetime.now(timezone.utc)
    try:
        raw = spark.read.options(**CSV_OPTIONS).csv(path)
    except AnalysisException:
        missing_files.append(s["file"])
        continue

    # 1) capture file metadata first, then make column names safe (original spelling is kept)
    raw = raw.select(
        *[F.col(f"`{c}`").alias(safe_column_name(c)) for c in raw.columns],
        F.col("_metadata.file_name").alias("_source_file"),
        F.col("_metadata.file_modification_time").alias("_source_modified_at"),
    )
    data_cols = [c for c in raw.columns if not c.startswith("_")]

    # 2) schema contract
    missing_cols = [c for c in s["columns"] if c not in data_cols]
    extra_cols = [c for c in data_cols if c not in s["columns"]]
    if missing_cols:
        raise ValueError(f"{s['file']}: missing expected columns {missing_cols}. Found: {data_cols}")

    # 3) audit columns
    bronze = (
        raw.withColumn("_ingested_at", F.current_timestamp())
           .withColumn("_batch_id", F.lit(BATCH_ID))
           .withColumn("_record_hash", F.sha2(F.concat_ws("||", *[F.coalesce(F.col(c), F.lit("<NULL>")) for c in data_cols]), 256))
    )

    # 4) write the raw snapshot
    (bronze.write.format("delta").mode(WRITE_MODE)
           .option("overwriteSchema", "true" if WRITE_MODE == "overwrite" else "false")
           .saveAsTable(tgt(s["table"])))

    rows = spark.table(tgt(s["table"])).filter(F.col("_batch_id") == BATCH_ID).count()
    row_check = "PASS" if rows == s["expected_rows"] else "WARN"
    log_rows.append((BATCH_ID, s["table"], s["file"], rows, s["expected_rows"], row_check,
                     "PASS" if not extra_cols else f"WARN: extra columns {extra_cols}",
                     started, datetime.now(timezone.utc), "SUCCEEDED"))
    print(f"{s['table']:<36} {rows:>10,} rows  (expected {s['expected_rows']:,}) -> {row_check}")

if missing_files:
    raise FileNotFoundError(
        f"These files were not found in {LANDING_PATH}: {missing_files}. "
        "Upload all 11 CSV files (both Kaggle downloads, unzipped) into that folder and run again."
    )

# %% [markdown]
# ## Ingestion log

# %%
log_schema = ("batch_id string, table_name string, source_file string, rows_ingested long, expected_rows long, "
              "row_count_check string, schema_check string, started_at timestamp, finished_at timestamp, status string")
log_df = spark.createDataFrame(log_rows, log_schema)
log_df.write.format("delta").mode("append").saveAsTable(tgt("ingestion_log", AUDIT_SCHEMA))
display(log_df.orderBy("table_name"))

# %% [markdown]
# ## Quick profile: null / empty values per column (raw)
# Useful for your data-quality write-up. Empty strings are read as null by the CSV reader.

# %%
profile_rows = []
for s in SOURCES:
    df = spark.table(tgt(s["table"])).filter(F.col("_batch_id") == BATCH_ID)
    cols = [c for c in df.columns if not c.startswith("_")]
    total = df.count()
    nulls = df.select([F.sum(F.col(c).isNull().cast("int")).alias(c) for c in cols]).first().asDict()
    for c in cols:
        profile_rows.append((s["table"], c, total, int(nulls[c] or 0), round(100.0 * (nulls[c] or 0) / total, 2) if total else 0.0))

profile_df = spark.createDataFrame(profile_rows, "table_name string, column_name string, total_rows long, null_rows long, null_pct double")
display(profile_df.filter("null_rows > 0").orderBy(F.desc("null_pct")))

# %%
print(f"Bronze ingestion complete - batch {BATCH_ID}: {len(log_rows)} tables written to schema '{BRONZE_SCHEMA}'.")
