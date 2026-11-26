# %% [markdown]
# # 02 · Silver — Cleanse, standardise, validate and conform
#
# **Layer:** Silver (clean, typed, de-duplicated, one row per business entity)
# **Default lakehouse for this notebook:** `LH_Silver`
# **Reads:** `LH_Bronze.olist.*` (latest batch)
# **Writes:** `LH_Silver` → schema `olist` (11 clean tables) and schema `dq` (`dq_results`, `quarantine`)
#
# Every rule below comes from profiling the raw files (see `docs/01_dataset.md`):
#
# | Problem found in the raw data | Silver rule |
# |---|---|
# | Everything is text; `""`, `\N`, `NULL` used for missing values | trim, map null tokens to real nulls, cast with `try_cast` (bad values become null and are counted) |
# | Zip prefixes lose leading zeros if read as numbers | keep as 5-character text, left-pad with `0` |
# | 1,000,163 geolocation rows for 19,015 zip prefixes; 42 points outside Brazil; 8,556 zips with several spellings (`são paulo`, `sao paulo`, `sa£o paulo`) | drop out-of-bounds points, one row per zip (median lat/lng, most frequent clean city) |
# | Seller cities like `sp / sp`, `04482255`, `vendas@creditparts.com.br`, `sbc/sp` | normalise accents and punctuation, keep text before `/ \ ,`, fall back to the geolocation city for the zip |
# | Column typos `product_name_lenght`, `product_description_lenght` | renamed to `..._length` |
# | 610 products without category, 2 categories without English translation, English typos (`fashio_female_clothing`, `costruction_tools_*`, `home_confort`) | `uncategorized`, manual translations, spelling fixes |
# | 1,359 orders handed to the carrier *before* approval, 23 delivered before pickup, 8 "delivered" orders without a delivery date, 6 cancelled orders with a delivery date | kept, but flagged with `dq_*` columns so Gold can exclude them from timing KPIs |
# | Payment type `not_defined` (3 rows, value 0), 2 credit-card payments with 0 installments | standardised and flagged |
# | 789 review ids reused across orders; 547 orders with 2–3 reviews; comments with line breaks | key = (review_id, order_id); `is_latest_review` flag; line breaks removed |
# | Marketing: origin missing (60), `declared_monthly_revenue = 0` for 797 of 842 deals, sparse attributes | `unknown` / null, flags; one deal "won" before first contact is flagged |
#
# **Data-quality framework:** each table runs a list of rules. *Error* rules (missing or duplicate key,
# broken foreign key, impossible values) send rows to `dq.quarantine`; *warn* rules only count and flag.
# All results are appended to `dq.dq_results`, so you can chart data quality in Power BI.

# %% tags=["parameters"]
# ---- Parameters ----
BRONZE_LAKEHOUSE = "LH_Bronze"            # upstream lakehouse (read only)
BRONZE_SCHEMA = "olist"
SILVER_SCHEMA = "olist"                   # clean tables are written to the DEFAULT lakehouse (LH_Silver)
DQ_SCHEMA = "dq"
EXPECTED_DEFAULT_LAKEHOUSE = "LH_Silver"
LOAD_MODE = "overwrite"                   # "overwrite" = full refresh | "merge" = upsert on the primary key
FAIL_ON_QUARANTINE = False                # True = stop the run if any row is quarantined

# %%
# ---- Helpers ----
from datetime import datetime, timezone
from functools import reduce
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

RUN_ID = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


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


def ensure_schema(schema):
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {schema}")


def src(table, schema=BRONZE_SCHEMA):
    """Upstream table. An empty lakehouse name means 'the default lakehouse'."""
    return f"{BRONZE_LAKEHOUSE}.{schema}.{table}" if BRONZE_LAKEHOUSE else f"{schema}.{table}"


def tgt(table, schema=SILVER_SCHEMA):
    return f"{schema}.{table}"


def read_bronze(table):
    """Latest Bronze batch only, with every value trimmed and null tokens turned into real nulls."""
    df = spark.table(src(table))
    latest = df.agg(F.max("_batch_id")).first()[0]
    df = df.filter(F.col("_batch_id") == latest)
    data_cols = [c for c in df.columns if not c.startswith("_")]
    return df.select(*[clean_text(c).alias(c) for c in data_cols])


NULL_TOKENS = ["", "\\n", "null", "none", "nan", "n/a"]   # compared in lower case ("\N" -> "\n")


def clean_text(col_name):
    c = F.trim(F.col(f"`{col_name}`"))
    return F.when(c.isNull() | F.lower(c).isin(NULL_TOKENS), F.lit(None)).otherwise(c)


def to_num(col_name, dtype):
    """Safe cast: invalid text becomes null instead of failing the job (works with ANSI on or off)."""
    return F.expr(f"try_cast(`{col_name}` AS {dtype})")


def to_ts(col_name):
    return F.coalesce(F.expr(f"try_to_timestamp(`{col_name}`, 'yyyy-MM-dd HH:mm:ss')"),
                      F.expr(f"try_to_timestamp(`{col_name}`, 'yyyy-MM-dd')"))


def to_bool(col_name):
    v = F.lower(F.col(col_name))
    return (F.when(v.isin("1", "1.0", "true", "t", "yes", "y"), F.lit(True))
             .when(v.isin("0", "0.0", "false", "f", "no", "n"), F.lit(False)))


def zip5(col_name):
    digits = F.regexp_replace(F.col(col_name), r"[^0-9]", "")
    return F.when(F.length(digits).between(1, 5), F.lpad(digits, 5, "0"))


# --- text normalisation (no Python UDFs, so it runs on the native engine) ---
ACCENTS_FROM = "áàâãäåéèêëíìîïóòôõöúùûüçñý"
ACCENTS_TO = "aaaaaaeeeeiiiiooooouuuucny"
assert len(ACCENTS_FROM) == len(ACCENTS_TO)

BRAZIL_UF = ["AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR",
             "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"]
CITY_ALIASES = {"sbc": "sao bernardo do campo"}   # abbreviations found in the seller file


def normalize_city(col):
    """Lower-case, strip accents and junk, keep the part before / \\ , and drop invalid values."""
    raw = F.lower(F.trim(col))
    c = F.translate(raw, ACCENTS_FROM, ACCENTS_TO)
    c = F.regexp_replace(c, "[´`’‘]", "'")
    c = F.regexp_replace(c, r"\(.*?\)", " ")                  # 'arraial d'ajuda (porto seguro)'
    c = F.split(c, r"[/\\,]").getItem(0)                      # 'sao paulo / sao paulo', 'maua/sao paulo'
    c = F.regexp_replace(c, r"[^a-z0-9' \-]", "")             # mojibake such as 'sa£o paulo'
    c = F.trim(F.regexp_replace(c, r"\s+", " "))
    for alias, full in CITY_ALIASES.items():
        c = F.when(c == alias, F.lit(full)).otherwise(c)
    invalid = (raw.contains("@") | (c == "") | c.rlike(r"^[0-9 \-]+$") | F.upper(c).isin(BRAZIL_UF))
    return F.when(invalid, F.lit(None)).otherwise(c)


def valid_uf(col):
    s = F.upper(F.trim(col))
    return F.when(s.isin(BRAZIL_UF), s)


# --- data-quality framework ---
DQ_RESULTS = []
QUARANTINE = []


def run_rules(df: DataFrame, table: str, keys: list, rules: list) -> DataFrame:
    """rules = [(rule_name, dimension, severity, failing_condition)]. Error rows are quarantined."""
    flagged = df
    for name, _dim, _sev, cond in rules:
        flagged = flagged.withColumn(f"__dq_{name}", F.coalesce(cond, F.lit(False)))
    flagged = flagged.cache()
    total = flagged.count()
    counts = flagged.agg(*[F.sum(F.col(f"__dq_{n}").cast("int")).alias(n) for n, *_ in rules]).first().asDict()
    now = datetime.now(timezone.utc)
    for name, dim, sev, _ in rules:
        failed = int(counts[name] or 0)
        status = "PASS" if failed == 0 else ("FAIL" if sev == "error" else "WARN")
        DQ_RESULTS.append((RUN_ID, "silver", table, name, dim, sev, failed, total,
                           round(100.0 * (total - failed) / total, 4) if total else 100.0, status, now))
    error_rules = [n for n, _d, s, _c in rules if s == "error"]
    dq_cols = [f"__dq_{n}" for n, *_ in rules]
    if error_rules:
        any_error = reduce(lambda a, b: a | b, [F.col(f"__dq_{n}") for n in error_rules])
        bad = flagged.filter(any_error)
        if bad.limit(1).count():
            failed_list = F.concat_ws(",", *[F.when(F.col(f"__dq_{n}"), F.lit(n)) for n in error_rules])
            record_cols = [c for c in df.columns]
            QUARANTINE.append(bad.select(
                F.lit(RUN_ID).alias("run_id"), F.lit(table).alias("table_name"),
                failed_list.alias("failed_rules"),
                F.concat_ws("|", *[F.col(k).cast("string") for k in keys]).alias("record_key"),
                F.to_json(F.struct(*record_cols)).alias("record_json"),
                F.current_timestamp().alias("quarantined_at")).cache())
        flagged = flagged.filter(~any_error)
    clean = flagged.drop(*dq_cols)
    failed_rows = [(n, int(counts[n] or 0)) for n, *_ in rules if counts[n]]
    print(f"[DQ] {table:<26} rows={total:>9,}  issues: " + (", ".join(f"{n}={v:,}" for n, v in failed_rows) or "none"))
    return clean


def duplicate_key(keys, order_cols=None):
    w = Window.partitionBy(*keys).orderBy(*(order_cols or [F.col(k) for k in keys]))
    return F.row_number().over(w) > 1


def mark_missing_parent(df, fk_cols, parent_df, parent_cols, flag_name):
    """Adds boolean column flag_name = True when the foreign key has no parent row."""
    parent_keys = parent_df.select(*[F.col(p).alias(f"__p_{i}") for i, p in enumerate(parent_cols)]).distinct() \
                           .withColumn(f"__exists_{flag_name}", F.lit(True))
    cond = [df[f] == parent_keys[f"__p_{i}"] for i, f in enumerate(fk_cols)]
    out = df.join(F.broadcast(parent_keys), cond, "left")
    fk_present = reduce(lambda a, b: a & b, [F.col(f).isNotNull() for f in fk_cols])
    out = out.withColumn(flag_name, F.col(f"__exists_{flag_name}").isNull() & fk_present)
    return out.drop(*[f"__p_{i}" for i in range(len(parent_cols))], f"__exists_{flag_name}")


def write_table(df: DataFrame, table: str, keys: list, schema=SILVER_SCHEMA):
    full = tgt(table, schema)
    df = df.withColumn("_silver_loaded_at", F.current_timestamp())
    if LOAD_MODE == "merge" and spark.catalog.tableExists(full):
        from delta.tables import DeltaTable
        spark.conf.set("spark.databricks.delta.schema.autoMerge.enabled", "true")
        cond = " AND ".join(f"t.`{k}` = s.`{k}`" for k in keys)
        (DeltaTable.forName(spark, full).alias("t").merge(df.alias("s"), cond)
            .whenMatchedUpdateAll().whenNotMatchedInsertAll().execute())
    else:
        df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(full)
    print(f"      -> {full}: {spark.table(full).count():,} rows")


check_default_lakehouse(EXPECTED_DEFAULT_LAKEHOUSE)
ensure_schema(SILVER_SCHEMA)
ensure_schema(DQ_SCHEMA)
print("Run id:", RUN_ID)

# %% [markdown]
# ## 1 · Product category translation (reference data)
# 71 official translations + manual translations for the 2 categories Olist forgot, and fixes for
# spelling mistakes in the English names.

# %%
MANUAL_TRANSLATIONS = {
    "pc_gamer": "pc_gamer",
    "portateis_cozinha_e_preparadores_de_alimentos": "portable_kitchen_and_food_preparers",
}
ENGLISH_FIXES = {
    "fashio_female_clothing": "fashion_female_clothing",
    "costruction_tools_garden": "construction_tools_garden",
    "costruction_tools_tools": "construction_tools_tools",
    "home_confort": "home_comfort",
}

tr = read_bronze("product_category_name_translation").select(
    F.lower(F.col("product_category_name")).alias("category_name_pt"),
    F.lower(F.col("product_category_name_english")).alias("category_name_en_raw"))
manual = spark.createDataFrame([(k, v) for k, v in MANUAL_TRANSLATIONS.items()], "category_name_pt string, category_name_en_raw string")
tr = (tr.withColumn("translation_source", F.lit("olist"))
        .unionByName(manual.withColumn("translation_source", F.lit("manual"))))
fix_map = F.create_map(*[F.lit(x) for kv in ENGLISH_FIXES.items() for x in kv])
tr = tr.withColumn("category_name_en", F.coalesce(fix_map[F.col("category_name_en_raw")], F.col("category_name_en_raw")))

tr = run_rules(tr, "product_category_translation", ["category_name_pt"], [
    ("pk_missing", "completeness", "error", F.col("category_name_pt").isNull()),
    ("pk_duplicate", "uniqueness", "error", duplicate_key(["category_name_pt"], [F.col("translation_source").desc()])),
    ("english_name_missing", "completeness", "warn", F.col("category_name_en").isNull()),
    ("english_spelling_fixed", "validity", "warn", F.col("category_name_en") != F.col("category_name_en_raw")),
])
write_table(tr.select("category_name_pt", "category_name_en", "translation_source"),
            "product_category_translation", ["category_name_pt"])
category_translation = spark.table(tgt("product_category_translation"))

# %% [markdown]
# ## 2 · Geolocation → one row per zip prefix

# %%
geo_raw = read_bronze("geolocation").select(
    zip5("geolocation_zip_code_prefix").alias("zip_code_prefix"),
    to_num("geolocation_lat", "DOUBLE").alias("lat"),
    to_num("geolocation_lng", "DOUBLE").alias("lng"),
    normalize_city(F.col("geolocation_city")).alias("city"),
    valid_uf(F.col("geolocation_state")).alias("state"),
)
in_brazil = F.col("lat").between(-33.75, 5.27) & F.col("lng").between(-73.99, -34.79)
geo_raw = run_rules(geo_raw, "geolocation_points", ["zip_code_prefix"], [
    ("zip_invalid", "validity", "error", F.col("zip_code_prefix").isNull()),
    ("coordinates_missing", "completeness", "error", F.col("lat").isNull() | F.col("lng").isNull()),
    ("coordinates_outside_brazil", "validity", "warn", ~in_brazil),
    ("city_invalid", "validity", "warn", F.col("city").isNull()),
])
geo_ok = geo_raw.filter(in_brazil)


def most_frequent(df, key, value, alias):
    counts = df.filter(F.col(value).isNotNull()).groupBy(key, value).count()
    w = Window.partitionBy(key).orderBy(F.desc("count"), F.asc(value))
    return counts.withColumn("rn", F.row_number().over(w)).filter("rn = 1").select(key, F.col(value).alias(alias))


geolocation = (
    geo_ok.groupBy("zip_code_prefix").agg(
        F.expr("percentile_approx(lat, 0.5)").alias("lat"),
        F.expr("percentile_approx(lng, 0.5)").alias("lng"),
        F.count("*").alias("points"),
        F.countDistinct("city").alias("city_spellings"))
    .join(most_frequent(geo_ok, "zip_code_prefix", "city", "city"), "zip_code_prefix", "left")
    .join(most_frequent(geo_ok, "zip_code_prefix", "state", "state"), "zip_code_prefix", "left")
)
write_table(geolocation, "geolocation", ["zip_code_prefix"])
geolocation = spark.table(tgt("geolocation"))

# %% [markdown]
# ## 3 · Customers

# %%
geo_lookup = geolocation.select(F.col("zip_code_prefix").alias("g_zip"), F.col("city").alias("g_city"),
                                F.col("state").alias("g_state"))

cust = read_bronze("customers").select(
    "customer_id", "customer_unique_id",
    zip5("customer_zip_code_prefix").alias("zip_code_prefix"),
    F.col("customer_city").alias("city_raw"),
    normalize_city(F.col("customer_city")).alias("city_clean"),
    valid_uf(F.col("customer_state")).alias("state_clean"),
)
cust = cust.join(F.broadcast(geo_lookup), cust.zip_code_prefix == geo_lookup.g_zip, "left")
cust = cust.select(
    "customer_id", "customer_unique_id", "zip_code_prefix",
    F.coalesce("city_clean", "g_city").alias("city"),
    F.coalesce("state_clean", "g_state").alias("state"),
    F.col("g_zip").isNotNull().alias("is_geo_matched"),
    (F.col("city_clean").isNull() & F.col("city_raw").isNotNull()).alias("dq_city_repaired"),
)
cust = run_rules(cust, "customers", ["customer_id"], [
    ("pk_missing", "completeness", "error", F.col("customer_id").isNull()),
    ("pk_duplicate", "uniqueness", "error", duplicate_key(["customer_id"])),
    ("unique_id_missing", "completeness", "error", F.col("customer_unique_id").isNull()),
    ("zip_invalid", "validity", "warn", F.col("zip_code_prefix").isNull()),
    ("state_invalid", "validity", "warn", F.col("state").isNull()),
    ("zip_not_in_geolocation", "consistency", "warn", ~F.col("is_geo_matched")),
    ("city_repaired_from_geolocation", "validity", "warn", F.col("dq_city_repaired")),
])
write_table(cust, "customers", ["customer_id"])
customers = spark.table(tgt("customers"))

# %% [markdown]
# ## 4 · Sellers

# %%
sel = read_bronze("sellers").select(
    "seller_id",
    zip5("seller_zip_code_prefix").alias("zip_code_prefix"),
    F.col("seller_city").alias("city_raw"),
    normalize_city(F.col("seller_city")).alias("city_clean"),
    valid_uf(F.col("seller_state")).alias("state_clean"),
)
sel = sel.join(F.broadcast(geo_lookup), sel.zip_code_prefix == geo_lookup.g_zip, "left")
sel = sel.select(
    "seller_id", "zip_code_prefix",
    F.coalesce("city_clean", "g_city").alias("city"),
    F.coalesce("state_clean", "g_state").alias("state"),
    F.col("g_zip").isNotNull().alias("is_geo_matched"),
    (F.col("city_clean").isNull() & F.col("city_raw").isNotNull()).alias("dq_city_repaired"),
)
sel = run_rules(sel, "sellers", ["seller_id"], [
    ("pk_missing", "completeness", "error", F.col("seller_id").isNull()),
    ("pk_duplicate", "uniqueness", "error", duplicate_key(["seller_id"])),
    ("zip_invalid", "validity", "warn", F.col("zip_code_prefix").isNull()),
    ("state_invalid", "validity", "warn", F.col("state").isNull()),
    ("zip_not_in_geolocation", "consistency", "warn", ~F.col("is_geo_matched")),
    ("city_repaired_from_geolocation", "validity", "warn", F.col("dq_city_repaired")),
])
write_table(sel, "sellers", ["seller_id"])
sellers = spark.table(tgt("sellers"))

# %% [markdown]
# ## 5 · Products

# %%
prod = read_bronze("products")
prod = prod.select(
    "product_id",
    F.lower(F.col("product_category_name")).alias("category_name_pt"),
    to_num("product_name_lenght", "INT").alias("product_name_length"),            # typo fixed
    to_num("product_description_lenght", "INT").alias("product_description_length"),
    to_num("product_photos_qty", "INT").alias("product_photos_qty"),
    to_num("product_weight_g", "DOUBLE").alias("weight_g_raw"),
    to_num("product_length_cm", "DOUBLE").alias("length_cm"),
    to_num("product_height_cm", "DOUBLE").alias("height_cm"),
    to_num("product_width_cm", "DOUBLE").alias("width_cm"),
)
prod = (prod.join(F.broadcast(category_translation.select("category_name_pt", "category_name_en")), "category_name_pt", "left")
            .withColumn("category_name_en",
                        F.when(F.col("category_name_pt").isNull(), F.lit("uncategorized"))
                         .otherwise(F.coalesce("category_name_en", "category_name_pt")))
            .withColumn("weight_g", F.when(F.col("weight_g_raw") > 0, F.col("weight_g_raw")))
            .withColumn("volume_cm3", F.round(F.col("length_cm") * F.col("height_cm") * F.col("width_cm"), 1)))
prod = run_rules(prod, "products", ["product_id"], [
    ("pk_missing", "completeness", "error", F.col("product_id").isNull()),
    ("pk_duplicate", "uniqueness", "error", duplicate_key(["product_id"])),
    ("category_missing", "completeness", "warn", F.col("category_name_pt").isNull()),
    ("weight_zero_or_missing", "validity", "warn", F.col("weight_g").isNull()),
    ("dimensions_missing", "completeness", "warn", F.col("volume_cm3").isNull()),
])
write_table(prod.drop("weight_g_raw"), "products", ["product_id"])
products = spark.table(tgt("products"))

# %% [markdown]
# ## 6 · Orders (timestamps typed, status standardised, lifecycle anomalies flagged)

# %%
ORDER_STATUSES = ["created", "approved", "processing", "invoiced", "shipped", "delivered", "canceled", "unavailable"]

orders = read_bronze("orders").select(
    "order_id", "customer_id",
    F.lower(F.col("order_status")).alias("order_status"),
    to_ts("order_purchase_timestamp").alias("purchase_ts"),
    to_ts("order_approved_at").alias("approved_ts"),
    to_ts("order_delivered_carrier_date").alias("delivered_carrier_ts"),
    to_ts("order_delivered_customer_date").alias("delivered_customer_ts"),
    F.to_date(to_ts("order_estimated_delivery_date")).alias("estimated_delivery_date"),
)
def flag(condition):
    """Null-safe boolean flag (comparisons with a missing timestamp give null -> False)."""
    return F.coalesce(condition, F.lit(False))


orders = (orders
    .withColumn("dq_approved_before_purchase", flag(F.col("approved_ts") < F.col("purchase_ts")))
    .withColumn("dq_carrier_before_approved", flag(F.col("delivered_carrier_ts") < F.col("approved_ts")))
    .withColumn("dq_carrier_before_purchase", flag(F.col("delivered_carrier_ts") < F.col("purchase_ts")))
    .withColumn("dq_delivered_before_carrier", flag(F.col("delivered_customer_ts") < F.col("delivered_carrier_ts")))
    .withColumn("dq_delivered_before_purchase", flag(F.col("delivered_customer_ts") < F.col("purchase_ts")))
    .withColumn("dq_delivered_without_date", flag((F.col("order_status") == "delivered") & F.col("delivered_customer_ts").isNull()))
    .withColumn("dq_cancelled_with_delivery", flag(F.col("order_status").isin("canceled", "unavailable")
                                                   & F.col("delivered_customer_ts").isNotNull())))
dq_flag_cols = [c for c in orders.columns if c.startswith("dq_")]
orders = orders.withColumn("dq_issue_count", reduce(lambda a, b: a + b, [F.col(c).cast("int") for c in dq_flag_cols]))
orders = mark_missing_parent(orders, ["customer_id"], customers, ["customer_id"], "__fk_customer")

orders = run_rules(orders, "orders", ["order_id"], [
    ("pk_missing", "completeness", "error", F.col("order_id").isNull()),
    ("pk_duplicate", "uniqueness", "error", duplicate_key(["order_id"])),
    ("fk_customer_missing", "integrity", "error", F.col("__fk_customer")),
    ("purchase_ts_missing", "completeness", "error", F.col("purchase_ts").isNull()),
    ("status_unknown", "validity", "warn", ~F.col("order_status").isin(ORDER_STATUSES)),
    ("approved_before_purchase", "consistency", "warn", F.col("dq_approved_before_purchase")),
    ("carrier_before_approved", "consistency", "warn", F.col("dq_carrier_before_approved")),
    ("carrier_before_purchase", "consistency", "warn", F.col("dq_carrier_before_purchase")),
    ("delivered_before_carrier", "consistency", "warn", F.col("dq_delivered_before_carrier")),
    ("delivered_before_purchase", "consistency", "warn", F.col("dq_delivered_before_purchase")),
    ("delivered_status_without_date", "consistency", "warn", F.col("dq_delivered_without_date")),
    ("cancelled_with_delivery_date", "consistency", "warn", F.col("dq_cancelled_with_delivery")),
])
write_table(orders.drop("__fk_customer"), "orders", ["order_id"])
orders_s = spark.table(tgt("orders"))

# %% [markdown]
# ## 7 · Order items

# %%
items = read_bronze("order_items").select(
    "order_id",
    to_num("order_item_id", "INT").alias("order_item_id"),
    "product_id", "seller_id",
    to_ts("shipping_limit_date").alias("shipping_limit_ts"),
    to_num("price", "DECIMAL(12,2)").alias("price"),
    to_num("freight_value", "DECIMAL(12,2)").alias("freight_value"),
)
items = mark_missing_parent(items, ["order_id"], orders_s, ["order_id"], "__fk_order")
items = mark_missing_parent(items, ["product_id"], products, ["product_id"], "__fk_product")
items = mark_missing_parent(items, ["seller_id"], sellers, ["seller_id"], "__fk_seller")
items = run_rules(items, "order_items", ["order_id", "order_item_id"], [
    ("pk_missing", "completeness", "error", F.col("order_id").isNull() | F.col("order_item_id").isNull()),
    ("pk_duplicate", "uniqueness", "error", duplicate_key(["order_id", "order_item_id"])),
    ("fk_order_missing", "integrity", "error", F.col("__fk_order")),
    ("fk_product_missing", "integrity", "error", F.col("__fk_product") | F.col("product_id").isNull()),
    ("fk_seller_missing", "integrity", "error", F.col("__fk_seller") | F.col("seller_id").isNull()),
    ("price_not_positive", "validity", "error", F.col("price").isNull() | (F.col("price") <= 0)),
    ("freight_negative", "validity", "error", F.col("freight_value") < 0),
    ("freight_zero", "validity", "warn", F.col("freight_value") == 0),
])
write_table(items.drop("__fk_order", "__fk_product", "__fk_seller"), "order_items", ["order_id", "order_item_id"])

# %% [markdown]
# ## 8 · Order payments

# %%
pay = read_bronze("order_payments").select(
    "order_id",
    to_num("payment_sequential", "INT").alias("payment_sequential"),
    F.lower(F.col("payment_type")).alias("payment_type_raw"),
    to_num("payment_installments", "INT").alias("installments_raw"),
    to_num("payment_value", "DECIMAL(12,2)").alias("payment_value"),
)
pay = (pay.withColumn("payment_type", F.when(F.col("payment_type_raw").isin("credit_card", "boleto", "voucher", "debit_card"),
                                             F.col("payment_type_raw")).otherwise(F.lit("not_defined")))
          .withColumn("payment_installments", F.when(F.col("installments_raw") >= 1, F.col("installments_raw")).otherwise(F.lit(1)))
          .withColumn("dq_installments_fixed", F.coalesce(F.col("installments_raw") < 1, F.lit(True))))
pay = mark_missing_parent(pay, ["order_id"], orders_s, ["order_id"], "__fk_order")
pay = run_rules(pay, "order_payments", ["order_id", "payment_sequential"], [
    ("pk_missing", "completeness", "error", F.col("order_id").isNull() | F.col("payment_sequential").isNull()),
    ("pk_duplicate", "uniqueness", "error", duplicate_key(["order_id", "payment_sequential"])),
    ("fk_order_missing", "integrity", "error", F.col("__fk_order")),
    ("value_negative_or_missing", "validity", "error", F.col("payment_value").isNull() | (F.col("payment_value") < 0)),
    ("payment_type_not_defined", "validity", "warn", F.col("payment_type") == "not_defined"),
    ("installments_fixed_to_1", "validity", "warn", F.col("dq_installments_fixed")),
    ("value_zero", "validity", "warn", F.col("payment_value") == 0),
])
write_table(pay.drop("__fk_order", "payment_type_raw", "installments_raw"), "order_payments", ["order_id", "payment_sequential"])

# %% [markdown]
# ## 9 · Order reviews

# %%
def clean_comment(col_name):
    c = F.trim(F.regexp_replace(F.col(col_name), r"[\r\n\t]+", " "))
    return F.when(c != "", c)


rev = read_bronze("order_reviews").select(
    "review_id", "order_id",
    to_num("review_score", "INT").alias("review_score"),
    clean_comment("review_comment_title").alias("review_comment_title"),
    clean_comment("review_comment_message").alias("review_comment_message"),
    F.to_date(to_ts("review_creation_date")).alias("review_creation_date"),
    to_ts("review_answer_timestamp").alias("review_answer_ts"),
)
rev = (rev.withColumn("has_comment", F.col("review_comment_message").isNotNull() | F.col("review_comment_title").isNotNull())
          .withColumn("is_latest_review", F.row_number().over(
              Window.partitionBy("order_id").orderBy(F.desc_nulls_last("review_answer_ts"), F.desc("review_creation_date"), "review_id")) == 1)
          .withColumn("reviews_on_order", F.count("*").over(Window.partitionBy("order_id")))
          .withColumn("orders_on_review_id", F.size(F.collect_set("order_id").over(Window.partitionBy("review_id")))))
rev = mark_missing_parent(rev, ["order_id"], orders_s, ["order_id"], "__fk_order")
rev = run_rules(rev, "order_reviews", ["review_id", "order_id"], [
    ("pk_missing", "completeness", "error", F.col("review_id").isNull() | F.col("order_id").isNull()),
    ("pk_duplicate", "uniqueness", "error", duplicate_key(["review_id", "order_id"])),
    ("fk_order_missing", "integrity", "error", F.col("__fk_order")),
    ("score_out_of_range", "validity", "error", ~F.col("review_score").between(1, 5) | F.col("review_score").isNull()),
    ("answer_before_creation", "consistency", "warn", F.to_date("review_answer_ts") < F.col("review_creation_date")),
    ("order_has_multiple_reviews", "uniqueness", "warn", F.col("reviews_on_order") > 1),
    ("review_id_reused_across_orders", "uniqueness", "warn", F.col("orders_on_review_id") > 1),
])
write_table(rev.drop("__fk_order", "orders_on_review_id"), "order_reviews", ["review_id", "order_id"])

# %% [markdown]
# ## 10 · Marketing qualified leads (MQLs)

# %%
leads = read_bronze("marketing_qualified_leads").select(
    "mql_id",
    F.to_date(to_ts("first_contact_date")).alias("first_contact_date"),
    "landing_page_id",
    F.coalesce(F.lower(F.col("origin")), F.lit("unknown")).alias("origin"),
    F.col("origin").isNull().alias("dq_origin_missing"),
)
leads = run_rules(leads, "marketing_qualified_leads", ["mql_id"], [
    ("pk_missing", "completeness", "error", F.col("mql_id").isNull()),
    ("pk_duplicate", "uniqueness", "error", duplicate_key(["mql_id"])),
    ("first_contact_date_missing", "completeness", "error", F.col("first_contact_date").isNull()),
    ("origin_missing", "completeness", "warn", F.col("dq_origin_missing")),
    ("landing_page_missing", "completeness", "warn", F.col("landing_page_id").isNull()),
])
write_table(leads, "marketing_qualified_leads", ["mql_id"])
leads_s = spark.table(tgt("marketing_qualified_leads"))

# %% [markdown]
# ## 11 · Closed deals (won leads → new sellers)

# %%
deals = read_bronze("closed_deals")
deals = deals.select(
    "mql_id", "seller_id", "sdr_id", "sr_id",
    to_ts("won_date").alias("won_ts"),
    F.coalesce(F.lower("business_segment"), F.lit("unknown")).alias("business_segment"),
    F.coalesce(F.lower("lead_type"), F.lit("unknown")).alias("lead_type"),
    F.coalesce(F.lower("lead_behaviour_profile"), F.lit("unknown")).alias("lead_behaviour_profile"),
    to_bool("has_company").alias("has_company"),
    to_bool("has_gtin").alias("has_gtin"),
    F.coalesce(F.lower("average_stock"), F.lit("unknown")).alias("average_stock"),
    F.coalesce(F.lower("business_type"), F.lit("unknown")).alias("business_type"),
    to_num("declared_product_catalog_size", "DOUBLE").alias("declared_product_catalog_size"),
    to_num("declared_monthly_revenue", "DOUBLE").alias("declared_monthly_revenue_raw"),
)
deals = (deals
    .withColumn("won_date", F.to_date("won_ts"))
    .withColumn("lead_behaviour_primary", F.trim(F.split("lead_behaviour_profile", ",").getItem(0)))
    .withColumn("declared_monthly_revenue", F.when(F.col("declared_monthly_revenue_raw") > 0, F.col("declared_monthly_revenue_raw")))
    .join(leads_s.select("mql_id", "first_contact_date"), "mql_id", "left")
    .withColumn("dq_won_before_first_contact", F.coalesce(F.col("won_date") < F.col("first_contact_date"), F.lit(False))))
deals = mark_missing_parent(deals, ["mql_id"], leads_s, ["mql_id"], "__fk_mql")
deals = run_rules(deals, "closed_deals", ["mql_id"], [
    ("pk_missing", "completeness", "error", F.col("mql_id").isNull()),
    ("pk_duplicate", "uniqueness", "error", duplicate_key(["mql_id"])),
    ("fk_mql_missing", "integrity", "error", F.col("__fk_mql")),
    ("seller_id_missing", "completeness", "error", F.col("seller_id").isNull()),
    ("seller_id_duplicate", "uniqueness", "error", duplicate_key(["seller_id"], [F.col("won_ts")])),
    ("won_date_missing", "completeness", "error", F.col("won_date").isNull()),
    ("won_before_first_contact", "consistency", "warn", F.col("dq_won_before_first_contact")),
    ("monthly_revenue_not_declared", "completeness", "warn", F.col("declared_monthly_revenue").isNull()),
    ("has_company_missing", "completeness", "warn", F.col("has_company").isNull()),
    ("lead_type_unknown", "completeness", "warn", F.col("lead_type") == "unknown"),
])
write_table(deals.drop("__fk_mql", "first_contact_date", "declared_monthly_revenue_raw"), "closed_deals", ["mql_id"])

# %% [markdown]
# ## Data-quality results and quarantine

# %%
dq_schema = ("run_id string, layer string, table_name string, rule_name string, dimension string, severity string, "
             "failed_rows long, total_rows long, pass_rate_pct double, status string, checked_at timestamp")
dq_df = spark.createDataFrame(DQ_RESULTS, dq_schema)
dq_df.write.format("delta").mode("append").saveAsTable(tgt("dq_results", DQ_SCHEMA))

if QUARANTINE:
    q_df = reduce(DataFrame.unionByName, QUARANTINE)
    q_count = q_df.count()
    q_df.write.format("delta").mode("append").saveAsTable(tgt("quarantine", DQ_SCHEMA))
else:
    q_count = 0
    q_schema = ("run_id string, table_name string, failed_rules string, record_key string, record_json string, "
                "quarantined_at timestamp")
    if not spark.catalog.tableExists(tgt("quarantine", DQ_SCHEMA)):
        spark.createDataFrame([], q_schema).write.format("delta").saveAsTable(tgt("quarantine", DQ_SCHEMA))

summary = dq_df.groupBy("status").count().orderBy("status")
display(summary)
display(dq_df.filter("failed_rows > 0").select("table_name", "rule_name", "severity", "failed_rows", "total_rows", "pass_rate_pct", "status")
             .orderBy("table_name", F.desc("failed_rows")))
print(f"Rules evaluated: {dq_df.count()} | quarantined rows: {q_count}")
if FAIL_ON_QUARANTINE and q_count:
    raise RuntimeError(f"{q_count} rows were quarantined - see {tgt('quarantine', DQ_SCHEMA)}")

# %%
print("Silver complete. Tables:", [t.name for t in spark.catalog.listTables(SILVER_SCHEMA)])
