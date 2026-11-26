# %% [markdown]
# # 03 · Gold — Star schema for Power BI (dimensions + facts)
#
# **Layer:** Gold (business-ready, modelled for reporting)
# **Default lakehouse for this notebook:** `LH_Gold`
# **Reads:** `LH_Silver.olist.*`
# **Writes:** `LH_Gold` → schema `model`
#
# | Table | Grain | Purpose |
# |---|---|---|
# | `dim_date` | one row per calendar day | time intelligence (mark as date table) |
# | `dim_customer` | one row per real customer (`customer_unique_id`) | who buys, where, one-time vs repeat |
# | `dim_seller` | one row per seller (marketplace sellers + won deals that never sold) | where sellers are, how they were acquired, are they active |
# | `dim_product` | one row per product | category (EN), category group, size band |
# | `fact_orders` | one row per order | order lifecycle, delivery performance, payment, review, funnel flags |
# | `fact_order_items` | one row per order item | GMV by product / seller / category, dispatch SLA, distance |
# | `fact_payments` | one row per payment | payment mix and instalments |
# | `fact_leads` | one row per marketing qualified lead | seller-acquisition conversion funnel |
# | `funnel_stage` | one row per funnel stage | axis for the funnel visuals (no calculated tables needed in Direct Lake) |
# | `measures` | 1 row | home table for DAX measures |
#
# Design choices worth explaining in your presentation:
# * **Surrogate keys** are `xxhash64(natural key)`: stable BIGINT keys that compress well in VertiPaq.
#   Every dimension has an **Unknown** member (`-1`).
# * **All derived columns are computed here, not in DAX.** Direct Lake models cannot use regular calculated
#   columns, so Gold delivers ready-to-use flags (`is_on_time`, `is_valid_order`, ...) and durations.
# * **V-Order** is switched on for this session (the `readHeavyForPBI` profile) because Direct Lake reads these tables.

# %% tags=["parameters"]
# ---- Parameters ----
SILVER_LAKEHOUSE = "LH_Silver"
SILVER_SCHEMA = "olist"
GOLD_SCHEMA = "model"
EXPECTED_DEFAULT_LAKEHOUSE = "LH_Gold"
ANALYSIS_START = "2017-01-01"     # order data starts in Sep 2016 but is sparse until Jan 2017 (329 orders in 2016)
ANALYSIS_END = "2018-08-31"       # order data stops in Sep/Oct 2018 (only 20 orders after this date)
ACTIVATION_WINDOW_DAYS = 30       # a won seller needs this many days of data to be judged "activated or not"

# %%
# ---- Helpers ----
from functools import reduce
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F
from pyspark.sql.types import StructField, StructType

# Direct Lake reads Gold: write V-Ordered parquet with large files (Fabric resource profile for Power BI).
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


def src(table, schema=SILVER_SCHEMA):
    return f"{SILVER_LAKEHOUSE}.{schema}.{table}" if SILVER_LAKEHOUSE else f"{schema}.{table}"


def tgt(table, schema=GOLD_SCHEMA):
    return f"{schema}.{table}"


def write_gold(df: DataFrame, table: str):
    full = tgt(table)
    df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(full)
    print(f"{full:<32} {spark.table(full).count():>10,} rows")


def sk(col):
    """Surrogate key: deterministic 64-bit hash of the natural key."""
    return F.xxhash64(F.col(col))


def date_key(col):
    """yyyymmdd integer key for dim_date from a date or timestamp column (null stays null)."""
    return F.date_format(F.col(col) if isinstance(col, str) else col, "yyyyMMdd").cast("int")


def with_unknown_member(df: DataFrame, values: dict) -> DataFrame:
    """Append the 'Unknown' (-1) member row; columns not listed in `values` are null."""
    schema = StructType([StructField(f.name, f.dataType, True) for f in df.schema.fields])
    row = spark.createDataFrame([tuple(values.get(f.name) for f in schema.fields)], schema)
    return df.unionByName(row)


def days_between(later, earlier):
    """Fractional days between two timestamps; null when either is missing or the order is impossible."""
    secs = F.unix_timestamp(F.col(later)) - F.unix_timestamp(F.col(earlier))
    return F.when(secs >= 0, F.round(secs / 86400.0, 2))


STATE_INFO = {  # UF: (state name, region)
    "AC": ("Acre", "North"), "AL": ("Alagoas", "Northeast"), "AP": ("Amapá", "North"), "AM": ("Amazonas", "North"),
    "BA": ("Bahia", "Northeast"), "CE": ("Ceará", "Northeast"), "DF": ("Distrito Federal", "Central-West"),
    "ES": ("Espírito Santo", "Southeast"), "GO": ("Goiás", "Central-West"), "MA": ("Maranhão", "Northeast"),
    "MT": ("Mato Grosso", "Central-West"), "MS": ("Mato Grosso do Sul", "Central-West"), "MG": ("Minas Gerais", "Southeast"),
    "PA": ("Pará", "North"), "PB": ("Paraíba", "Northeast"), "PR": ("Paraná", "South"), "PE": ("Pernambuco", "Northeast"),
    "PI": ("Piauí", "Northeast"), "RJ": ("Rio de Janeiro", "Southeast"), "RN": ("Rio Grande do Norte", "Northeast"),
    "RS": ("Rio Grande do Sul", "South"), "RO": ("Rondônia", "North"), "RR": ("Roraima", "North"),
    "SC": ("Santa Catarina", "South"), "SP": ("São Paulo", "Southeast"), "SE": ("Sergipe", "Northeast"), "TO": ("Tocantins", "North"),
}
states_df = spark.createDataFrame([(k, v[0], v[1]) for k, v in STATE_INFO.items()], "state string, state_name string, region string")


def add_geography(df, state_col="state"):
    out = df.join(F.broadcast(states_df.withColumnRenamed("state", state_col)), state_col, "left")
    return (out.withColumn("state_name", F.coalesce("state_name", F.lit("Unknown")))
               .withColumn("region", F.coalesce("region", F.lit("Unknown")))
               .withColumn("country", F.lit("Brazil"))
               .withColumn("state_geo", F.when(F.col("state_name") != "Unknown", F.concat_ws(", ", "state_name", "country"))))


def title(col):
    return F.initcap(F.regexp_replace(F.col(col), "_", " "))


check_default_lakehouse(EXPECTED_DEFAULT_LAKEHOUSE)
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {GOLD_SCHEMA}")

# Silver inputs
s_orders = spark.table(src("orders"))
s_items = spark.table(src("order_items"))
s_pay = spark.table(src("order_payments"))
s_rev = spark.table(src("order_reviews"))
s_cust = spark.table(src("customers"))
s_sel = spark.table(src("sellers"))
s_prod = spark.table(src("products"))
s_geo = spark.table(src("geolocation"))
s_leads = spark.table(src("marketing_qualified_leads"))
s_deals = spark.table(src("closed_deals"))

# %% [markdown]
# ## dim_date
# Covers every date that appears in any fact (purchases, deliveries, estimates, leads, deals), extended to
# whole years so it can be marked as a date table.

# %%
date_bounds = reduce(DataFrame.unionByName, [
    s_orders.select(F.to_date("purchase_ts").alias("d")),
    s_orders.select(F.to_date("delivered_customer_ts").alias("d")),
    s_orders.select(F.col("estimated_delivery_date").alias("d")),
    s_leads.select(F.col("first_contact_date").alias("d")),
    s_deals.select(F.col("won_date").alias("d")),
    s_rev.select(F.to_date("review_answer_ts").alias("d")),
]).agg(F.min("d").alias("min_d"), F.max("d").alias("max_d")).first()
start = f"{date_bounds.min_d.year}-01-01"
end = f"{date_bounds.max_d.year}-12-31"
BLACK_FRIDAYS = ["2016-11-25", "2017-11-24", "2018-11-23"]

dim_date = (spark.sql(f"SELECT explode(sequence(to_date('{start}'), to_date('{end}'), interval 1 day)) AS date")
    .withColumn("date_key", date_key("date"))
    .withColumn("year", F.year("date"))
    .withColumn("quarter_num", F.quarter("date"))
    .withColumn("quarter", F.concat(F.lit("Q"), F.col("quarter_num")))
    .withColumn("year_quarter", F.concat_ws("-", F.col("year").cast("string"), F.col("quarter")))
    .withColumn("month_num", F.month("date"))
    .withColumn("month_name", F.date_format("date", "MMMM"))
    .withColumn("month_short", F.date_format("date", "MMM"))
    .withColumn("year_month", F.date_format("date", "yyyy-MM"))
    .withColumn("year_month_key", (F.col("year") * 100 + F.col("month_num")).cast("int"))
    .withColumn("month_label", F.date_format("date", "MMM yyyy"))
    .withColumn("month_start_date", F.trunc("date", "month"))
    .withColumn("week_of_year", F.weekofyear("date"))
    .withColumn("day_of_month", F.dayofmonth("date"))
    .withColumn("day_of_week_num", ((F.dayofweek("date") + 5) % 7 + 1).cast("int"))   # 1 = Monday ... 7 = Sunday
    .withColumn("day_name", F.date_format("date", "EEEE"))
    .withColumn("day_short", F.date_format("date", "EEE"))
    .withColumn("is_weekend", F.col("day_of_week_num") >= 6)
    .withColumn("is_black_friday", F.col("date").isin(*[F.to_date(F.lit(d)) for d in BLACK_FRIDAYS]))
    .withColumn("is_in_analysis_window", F.col("date").between(F.to_date(F.lit(ANALYSIS_START)), F.to_date(F.lit(ANALYSIS_END))))
    .withColumn("months_from_analysis_end",
                F.months_between(F.trunc(F.to_date(F.lit(ANALYSIS_END)), "month"), F.col("month_start_date")).cast("int")))
write_gold(dim_date, "dim_date")

# %% [markdown]
# ## Shared order facts (used by several tables below)

# %%
geo = s_geo.select("zip_code_prefix", "lat", "lng")

# customer_id is per order; customer_unique_id is the real person
cust_orders = s_cust.select("customer_id", "customer_unique_id", "zip_code_prefix", "city", "state")

item_agg = s_items.groupBy("order_id").agg(
    F.count("*").alias("item_count"),
    F.countDistinct("product_id").alias("distinct_products"),
    F.countDistinct("seller_id").alias("distinct_sellers"),
    F.sum("price").alias("product_value"),
    F.sum("freight_value").alias("freight_value"))

pay_w = Window.partitionBy("order_id").orderBy(F.desc("payment_value"), "payment_sequential")
pay_agg = (s_pay.withColumn("rn", F.row_number().over(pay_w))
    .groupBy("order_id").agg(
        F.sum("payment_value").alias("payment_value"),
        F.max("payment_installments").alias("payment_installments"),
        F.count("*").alias("payment_count"),
        F.max(F.when(F.col("rn") == 1, F.col("payment_type"))).alias("payment_type_primary")))

latest_review = s_rev.filter("is_latest_review").select(
    "order_id", "review_score", "has_comment",
    F.col("review_creation_date").alias("review_date"))

VALID = ~F.col("order_status").isin("canceled", "unavailable")
STATUS_GROUP = (F.when(F.col("order_status") == "delivered", "Delivered")
                 .when(F.col("order_status").isin("canceled", "unavailable"), "Cancelled / Unavailable")
                 .otherwise("In Progress"))

orders_base = (s_orders
    .join(cust_orders, "customer_id", "left")
    .join(item_agg, "order_id", "left")
    .join(pay_agg, "order_id", "left")
    .join(latest_review, "order_id", "left")
    .withColumn("is_valid_order", VALID)
    .withColumn("status_group", STATUS_GROUP)
    .withColumn("purchase_date", F.to_date("purchase_ts"))
    .withColumn("delivered_date", F.to_date("delivered_customer_ts")))

# customer purchase sequence over VALID orders only (first purchase = new customer)
seq_w = Window.partitionBy("customer_unique_id").orderBy("purchase_ts", "order_id")
valid_seq = (orders_base.filter("is_valid_order")
    .withColumn("customer_order_seq", F.row_number().over(seq_w))
    .select("order_id", "customer_order_seq"))
orders_base = orders_base.join(valid_seq, "order_id", "left").cache()

# %% [markdown]
# ## dim_customer — grain: customer_unique_id

# %%
last_w = Window.partitionBy("customer_unique_id").orderBy(F.desc("purchase_ts"), F.desc("order_id"))
cust_latest = (orders_base.withColumn("rn", F.row_number().over(last_w)).filter("rn = 1")
    .select("customer_unique_id", "zip_code_prefix", "city", "state"))
cust_stats = orders_base.groupBy("customer_unique_id").agg(
    F.min("purchase_date").alias("first_order_date"),
    F.max("purchase_date").alias("last_order_date"),
    F.count("*").alias("total_orders"),
    F.sum(F.col("is_valid_order").cast("int")).alias("valid_orders"))

dim_customer = (cust_latest.join(cust_stats, "customer_unique_id")
    .join(geo, "zip_code_prefix", "left")
    .withColumn("customer_sk", sk("customer_unique_id"))
    .withColumn("customer_type", F.when(F.col("valid_orders") >= 2, "Repeat").otherwise("One-time"))
    .withColumn("city", F.coalesce(F.initcap("city"), F.lit("Unknown")))
    .withColumn("first_order_month", F.trunc("first_order_date", "month")))
dim_customer = add_geography(dim_customer).select(
    "customer_sk", "customer_unique_id", "city", "state", "state_name", "region", "country", "state_geo",
    "zip_code_prefix", "lat", "lng", "first_order_date", "first_order_month", "last_order_date",
    "total_orders", "valid_orders", "customer_type")
write_gold(with_unknown_member(dim_customer, {
    "customer_sk": -1, "customer_unique_id": "UNKNOWN", "city": "Unknown", "state": "NA", "state_name": "Unknown",
    "region": "Unknown", "country": "Brazil", "total_orders": 0, "valid_orders": 0, "customer_type": "Unknown"}),
    "dim_customer")

# %% [markdown]
# ## dim_product

# %%
CATEGORY_GROUPS = {
    "Home & Furniture": ["bed_bath_table", "furniture_bedroom", "furniture_decor", "furniture_living_room",
                         "furniture_mattress_and_upholstery", "office_furniture", "kitchen_dining_laundry_garden_furniture",
                         "home_comfort", "home_comfort_2", "housewares", "la_cuisine", "christmas_supplies",
                         "party_supplies", "flowers"],
    "Home Appliances": ["home_appliances", "home_appliances_2", "small_appliances", "small_appliances_home_oven_and_coffee",
                        "air_conditioning", "portable_kitchen_and_food_preparers"],
    "Electronics & Tech": ["computers", "computers_accessories", "electronics", "telephony", "fixed_telephony",
                           "tablets_printing_image", "consoles_games", "audio", "cine_photo", "pc_gamer"],
    "Health & Beauty": ["health_beauty", "perfumery", "diapers_and_hygiene"],
    "Fashion & Accessories": ["fashion_bags_accessories", "fashion_childrens_clothes", "fashion_male_clothing",
                              "fashion_female_clothing", "fashion_shoes", "fashion_sport", "fashion_underwear_beach",
                              "luggage_accessories", "watches_gifts"],
    "Sports & Leisure": ["sports_leisure", "cool_stuff"],
    "Toys & Baby": ["toys", "baby"],
    "Books, Media & Arts": ["books_general_interest", "books_imported", "books_technical", "cds_dvds_musicals",
                            "dvds_blu_ray", "music", "musical_instruments", "art", "arts_and_craftmanship", "stationery"],
    "Construction & Garden": ["construction_tools_construction", "construction_tools_lights", "construction_tools_safety",
                              "construction_tools_garden", "construction_tools_tools", "garden_tools", "home_construction",
                              "signaling_and_security"],
    "Food & Drinks": ["food", "food_drink", "drinks"],
    "Auto & Pets": ["auto", "pet_shop"],
    "Business & Industry": ["agro_industry_and_commerce", "industry_commerce_and_business", "market_place",
                            "security_and_services"],
    "Uncategorized": ["uncategorized"],
}
group_map = spark.createDataFrame([(c, g) for g, cats in CATEGORY_GROUPS.items() for c in cats],
                                  "category_name_en string, category_group string")

dim_product = (s_prod.join(F.broadcast(group_map), "category_name_en", "left")
    .withColumn("product_sk", sk("product_id"))
    .withColumn("category_group", F.coalesce("category_group", F.lit("Other")))
    .withColumn("category", title("category_name_en"))
    .withColumn("size_band", F.when(F.col("weight_g").isNull(), "Unknown")
                              .when(F.col("weight_g") < 1000, "Small (<1 kg)")
                              .when(F.col("weight_g") < 5000, "Medium (1-5 kg)")
                              .when(F.col("weight_g") < 15000, "Large (5-15 kg)")
                              .otherwise("Extra large (15 kg+)"))
    .withColumn("size_band_order", F.when(F.col("weight_g").isNull(), 5).when(F.col("weight_g") < 1000, 1)
                                    .when(F.col("weight_g") < 5000, 2).when(F.col("weight_g") < 15000, 3).otherwise(4))
    .select("product_sk", "product_id", "category", "category_name_en", "category_name_pt", "category_group",
            "size_band", "size_band_order", "weight_g", "length_cm", "height_cm", "width_cm", "volume_cm3",
            "product_photos_qty", "product_name_length", "product_description_length"))
write_gold(with_unknown_member(dim_product, {
    "product_sk": -1, "product_id": "UNKNOWN", "category": "Unknown", "category_name_en": "unknown",
    "category_group": "Unknown", "size_band": "Unknown", "size_band_order": 5}),
    "dim_product")

# %% [markdown]
# ## dim_seller — marketplace sellers **plus** sellers won through marketing that never sold
# The sellers file only contains sellers with at least one sale. 462 of the 842 won deals never appear
# there, so a conformed seller dimension must union both sources (this is what makes the
# lead → seller → sales funnel possible).

# %%
leads_origin = s_leads.select("mql_id", F.col("origin").alias("lead_origin"), "first_contact_date")
deal_attrs = s_deals.join(leads_origin, "mql_id", "left").select(
    "seller_id", "mql_id", "lead_origin", "first_contact_date", "won_date", "business_segment", "lead_type",
    "business_type", "lead_behaviour_primary", "sdr_id", "sr_id")

sales_w = (s_items.join(s_orders.select("order_id", "purchase_ts", "order_status"), "order_id")
    .filter(~F.col("order_status").isin("canceled", "unavailable"))
    .groupBy("seller_id").agg(F.min(F.to_date("purchase_ts")).alias("first_sale_date"),
                              F.max(F.to_date("purchase_ts")).alias("last_sale_date")))

dim_seller = (s_sel.select("seller_id", "zip_code_prefix", "city", "state")
    .join(deal_attrs, "seller_id", "full")
    .join(sales_w, "seller_id", "left")
    .join(geo, "zip_code_prefix", "left")
    .withColumn("seller_sk", sk("seller_id"))
    .withColumn("city", F.coalesce(F.initcap("city"), F.lit("Unknown")))
    .withColumn("is_marketing_acquired", F.col("mql_id").isNotNull())
    .withColumn("is_active", F.col("first_sale_date").isNotNull())
    .withColumn("seller_status", F.when(F.col("is_active"), "Active")
                                  .when(F.col("is_marketing_acquired"), "Won - not yet selling")
                                  .otherwise("Inactive (only cancelled sales)"))
    .withColumn("acquisition_channel", F.when(F.col("is_marketing_acquired"), F.initcap(F.regexp_replace("lead_origin", "_", " ")))
                                        .otherwise("Pre-existing / not tracked"))
    .withColumn("business_segment", title("business_segment"))
    .withColumn("lead_type", title("lead_type"))
    .withColumn("business_type", title("business_type")))
dim_seller = add_geography(dim_seller).select(
    "seller_sk", "seller_id", "city", "state", "state_name", "region", "country", "state_geo", "zip_code_prefix",
    "lat", "lng", "seller_status", "is_active", "is_marketing_acquired", "acquisition_channel", "mql_id",
    "first_contact_date", "won_date", "business_segment", "lead_type", "business_type", "lead_behaviour_primary",
    "sdr_id", "sr_id", "first_sale_date", "last_sale_date")
write_gold(with_unknown_member(dim_seller, {
    "seller_sk": -1, "seller_id": "UNKNOWN", "city": "Unknown", "state": "NA", "state_name": "Unknown",
    "region": "Unknown", "country": "Brazil", "seller_status": "Unknown", "is_active": False,
    "is_marketing_acquired": False, "acquisition_channel": "Unknown"}),
    "dim_seller")

# %% [markdown]
# ## fact_orders — grain: order
# Lifecycle timings use the Silver `dq_*` flags so impossible sequences (e.g. pickup before approval) do
# not distort the averages. The `reached_*` flags build a strict funnel: each stage is a subset of the previous one.

# %%
cust_keys = s_cust.select("customer_id", F.xxhash64("customer_unique_id").alias("customer_sk"))

fo = (orders_base.join(cust_keys, "customer_id", "left")
    .withColumn("customer_sk", F.coalesce("customer_sk", F.lit(-1).cast("bigint")))
    .withColumn("order_date_key", date_key("purchase_date"))
    .withColumn("approved_date_key", date_key("approved_ts"))
    .withColumn("shipped_date_key", date_key("delivered_carrier_ts"))
    .withColumn("delivered_date_key", date_key("delivered_date"))
    .withColumn("estimated_delivery_date_key", date_key("estimated_delivery_date"))
    .withColumn("review_date_key", date_key("review_date"))
    # money (NULL -> 0 for orders without items / payments)
    .withColumn("item_count", F.coalesce("item_count", F.lit(0)))
    .withColumn("product_value", F.coalesce("product_value", F.lit(0)).cast("decimal(14,2)"))
    .withColumn("freight_value", F.coalesce("freight_value", F.lit(0)).cast("decimal(14,2)"))
    .withColumn("order_value", (F.col("product_value") + F.col("freight_value")).cast("decimal(14,2)"))
    .withColumn("payment_value", F.coalesce("payment_value", F.lit(0)).cast("decimal(14,2)"))
    .withColumn("has_items", F.col("item_count") > 0)
    # lifecycle timings (null when a timestamp is missing or the sequence is impossible)
    .withColumn("approval_hours", F.when(~F.col("dq_approved_before_purchase"),
                F.round((F.unix_timestamp("approved_ts") - F.unix_timestamp("purchase_ts")) / 3600.0, 2)))
    .withColumn("handling_days", F.when(~F.col("dq_carrier_before_approved"), days_between("delivered_carrier_ts", "approved_ts")))
    .withColumn("transit_days", F.when(~F.col("dq_delivered_before_carrier"), days_between("delivered_customer_ts", "delivered_carrier_ts")))
    .withColumn("delivery_days", F.when((F.col("order_status") == "delivered") & ~F.col("dq_delivered_before_purchase"),
                                        days_between("delivered_customer_ts", "purchase_ts")))
    .withColumn("promised_days", F.datediff("estimated_delivery_date", "purchase_date"))
    .withColumn("delay_days", F.when(F.col("delivery_days").isNotNull(), F.datediff("delivered_date", "estimated_delivery_date")))
    .withColumn("is_delivered", (F.col("order_status") == "delivered"))
    .withColumn("is_on_time", F.when(F.col("delivery_days").isNotNull(), F.col("delivered_date") <= F.col("estimated_delivery_date")))
    .withColumn("is_late", F.when(F.col("is_on_time").isNotNull(), ~F.col("is_on_time")))
    .withColumn("is_cancelled", F.col("order_status").isin("canceled", "unavailable"))
    .withColumn("has_review", F.col("review_score").isNotNull())
    .withColumn("is_positive_review", F.when(F.col("has_review"), F.col("review_score") >= 4))
    .withColumn("is_negative_review", F.when(F.col("has_review"), F.col("review_score") <= 2))
    .withColumn("is_first_purchase", F.coalesce(F.col("customer_order_seq") == 1, F.lit(False)))
    .withColumn("is_repeat_purchase", F.coalesce(F.col("customer_order_seq") > 1, F.lit(False)))
    .withColumn("is_in_analysis_window", F.col("purchase_date").between(F.to_date(F.lit(ANALYSIS_START)), F.to_date(F.lit(ANALYSIS_END))))
    # strict order-fulfilment funnel
    .withColumn("reached_delivered", F.col("is_delivered"))
    .withColumn("reached_shipped", F.col("reached_delivered") | F.col("delivered_carrier_ts").isNotNull()
                | F.col("order_status").isin("shipped"))
    .withColumn("reached_approved", F.col("reached_shipped") | F.col("approved_ts").isNotNull())
    .withColumn("reached_on_time", F.col("reached_delivered") & F.coalesce(F.col("is_on_time"), F.lit(False)))
    .withColumn("is_perfect_order", F.col("reached_on_time") & F.coalesce(F.col("review_score") >= 4, F.lit(False)))
    .withColumn("order_status", F.initcap("order_status"))
    .withColumn("payment_type_primary", F.coalesce(title("payment_type_primary"), F.lit("No Payment Record"))))

fact_orders = fo.select(
    "order_id", "customer_sk", "order_date_key", "approved_date_key", "shipped_date_key", "delivered_date_key",
    "estimated_delivery_date_key", "review_date_key", "order_status", "status_group", "is_valid_order", "is_cancelled",
    "is_delivered", "has_items", "item_count", "distinct_products", "distinct_sellers", "product_value", "freight_value",
    "order_value", "payment_value", "payment_installments", "payment_count", "payment_type_primary",
    "approval_hours", "handling_days", "transit_days", "delivery_days", "promised_days", "delay_days",
    "is_on_time", "is_late", "review_score", "has_review", "has_comment", "is_positive_review", "is_negative_review",
    "customer_order_seq", "is_first_purchase", "is_repeat_purchase", "is_in_analysis_window",
    "reached_approved", "reached_shipped", "reached_delivered", "reached_on_time", "is_perfect_order", "dq_issue_count")
write_gold(fact_orders, "fact_orders")
fact_orders = spark.table(tgt("fact_orders"))

# %% [markdown]
# ## fact_order_items — grain: order item
# Carries the order context (status, delivery, review) so product- and seller-level analysis never needs a
# fact-to-fact relationship. Adds the seller **dispatch SLA** (handed to carrier before the shipping limit)
# and the customer–seller **distance**, two drivers of late deliveries.

# %%
cust_geo = (s_cust.join(geo, "zip_code_prefix", "left")
    .select("customer_id", F.col("lat").alias("c_lat"), F.col("lng").alias("c_lng"), F.col("state").alias("customer_state")))
sel_geo = (s_sel.join(geo, "zip_code_prefix", "left")
    .select("seller_id", F.col("lat").alias("s_lat"), F.col("lng").alias("s_lng"), F.col("state").alias("seller_state")))

order_ctx = (fact_orders.select(
        "order_id", "customer_sk", "order_date_key", "order_status", "status_group", "is_valid_order", "is_delivered",
        "is_on_time", "is_late", "delivery_days", "delay_days", "review_score", "is_positive_review", "is_in_analysis_window")
    .join(s_orders.select("order_id", "customer_id", "delivered_carrier_ts", "dq_carrier_before_purchase"), "order_id"))

R = 6371.0
foi = (s_items
    .join(order_ctx, "order_id", "left")
    .join(cust_geo, "customer_id", "left")
    .join(sel_geo, "seller_id", "left")
    .withColumn("product_sk", sk("product_id"))
    .withColumn("seller_sk", sk("seller_id"))
    .withColumn("shipping_limit_date_key", date_key("shipping_limit_ts"))
    .withColumn("item_value", (F.col("price") + F.col("freight_value")).cast("decimal(14,2)"))
    .withColumn("freight_ratio", F.round(F.col("freight_value") / F.col("item_value"), 4))
    .withColumn("is_dispatched_on_time", F.when(F.col("delivered_carrier_ts").isNotNull() & ~F.col("dq_carrier_before_purchase"),
                                                F.col("delivered_carrier_ts") <= F.col("shipping_limit_ts")))
    .withColumn("is_same_state", F.col("customer_state") == F.col("seller_state"))
    .withColumn("_a", F.pow(F.sin(F.radians(F.col("s_lat") - F.col("c_lat")) / 2), 2)
                     + F.cos(F.radians("c_lat")) * F.cos(F.radians("s_lat")) * F.pow(F.sin(F.radians(F.col("s_lng") - F.col("c_lng")) / 2), 2))
    .withColumn("distance_km", F.round(2 * R * F.asin(F.sqrt("_a")), 1))
    .withColumn("distance_band", F.when(F.col("distance_km").isNull(), "Unknown")
                                  .when(F.col("distance_km") < 100, "< 100 km")
                                  .when(F.col("distance_km") < 500, "100-500 km")
                                  .when(F.col("distance_km") < 1000, "500-1,000 km")
                                  .when(F.col("distance_km") < 2000, "1,000-2,000 km")
                                  .otherwise("2,000 km +"))
    .withColumn("distance_band_order", F.when(F.col("distance_km").isNull(), 6).when(F.col("distance_km") < 100, 1)
                                        .when(F.col("distance_km") < 500, 2).when(F.col("distance_km") < 1000, 3)
                                        .when(F.col("distance_km") < 2000, 4).otherwise(5)))

fact_order_items = foi.select(
    "order_id", "order_item_id", "order_date_key", "shipping_limit_date_key", "customer_sk", "seller_sk", "product_sk",
    "price", "freight_value", "item_value", "freight_ratio", "order_status", "status_group", "is_valid_order",
    "is_delivered", "is_on_time", "is_late", "delivery_days", "delay_days", "review_score", "is_positive_review",
    "is_dispatched_on_time", "is_same_state", "distance_km", "distance_band", "distance_band_order", "is_in_analysis_window")
write_gold(fact_order_items, "fact_order_items")

# %% [markdown]
# ## fact_payments — grain: payment

# %%
fact_payments = (s_pay
    .join(fact_orders.select("order_id", "customer_sk", "order_date_key", "is_valid_order", "is_in_analysis_window"), "order_id", "left")
    .withColumn("payment_type", title("payment_type"))
    .withColumn("installment_band", F.when(F.col("payment_installments") <= 1, "1x")
                                     .when(F.col("payment_installments") <= 3, "2-3x")
                                     .when(F.col("payment_installments") <= 6, "4-6x")
                                     .when(F.col("payment_installments") <= 10, "7-10x")
                                     .otherwise("11x +"))
    .withColumn("installment_band_order", F.when(F.col("payment_installments") <= 1, 1).when(F.col("payment_installments") <= 3, 2)
                                           .when(F.col("payment_installments") <= 6, 3).when(F.col("payment_installments") <= 10, 4).otherwise(5))
    .select("order_id", "payment_sequential", "customer_sk", "order_date_key", "payment_type", "payment_installments",
            "installment_band", "installment_band_order", "payment_value", "is_valid_order", "is_in_analysis_window"))
write_gold(fact_payments, "fact_payments")

# %% [markdown]
# ## fact_leads — grain: marketing qualified lead (the seller-acquisition funnel)
# MQL → deal won → seller activated (first sale). Deals won too close to the end of the order data cannot
# be judged yet, so `is_activation_eligible` marks deals with at least `ACTIVATION_WINDOW_DAYS` of data.

# %%
seller_value = (fact_order_items.filter("is_valid_order")
    .groupBy("seller_sk").agg(F.sum("item_value").alias("seller_gmv"), F.countDistinct("order_id").alias("seller_orders")))
first_sale = dim_seller.select("seller_id", "first_sale_date")

activation_cutoff = F.date_sub(F.to_date(F.lit(ANALYSIS_END)), ACTIVATION_WINDOW_DAYS)
fl = (s_leads
    .join(s_deals.select("mql_id", "seller_id", "won_date", "business_segment", "lead_type", "lead_behaviour_primary",
                         "business_type", "sdr_id", "sr_id", "declared_monthly_revenue", "dq_won_before_first_contact"),
          "mql_id", "left")
    .join(first_sale, "seller_id", "left")
    .withColumn("seller_sk", F.when(F.col("seller_id").isNotNull(), sk("seller_id")))
    .join(seller_value, "seller_sk", "left")
    .withColumn("is_won", F.col("won_date").isNotNull())
    .withColumn("is_activated", F.col("is_won") & F.col("first_sale_date").isNotNull())
    .withColumn("is_activation_eligible", F.col("is_won") & (F.col("won_date") <= activation_cutoff))
    .withColumn("days_to_close", F.when(F.col("is_won") & ~F.col("dq_won_before_first_contact"),
                                        F.datediff("won_date", "first_contact_date")))
    .withColumn("days_to_first_sale", F.when(F.col("is_activated"), F.datediff("first_sale_date", "won_date")))
    .withColumn("first_contact_date_key", date_key("first_contact_date"))
    .withColumn("won_date_key", date_key("won_date"))
    .withColumn("first_sale_date_key", date_key("first_sale_date"))
    .withColumn("origin", F.initcap(F.regexp_replace("origin", "_", " ")))
    .withColumn("business_segment", F.coalesce(title("business_segment"), F.lit("Not Won")))
    .withColumn("lead_type", F.coalesce(title("lead_type"), F.lit("Not Won")))
    .withColumn("business_type", F.coalesce(title("business_type"), F.lit("Not Won")))
    .withColumn("lead_behaviour_primary", F.coalesce(title("lead_behaviour_primary"), F.lit("Not Won")))
    .withColumn("seller_gmv", F.coalesce("seller_gmv", F.lit(0)).cast("decimal(14,2)"))
    .withColumn("seller_orders", F.coalesce("seller_orders", F.lit(0))))

fact_leads = fl.select(
    "mql_id", "first_contact_date_key", "won_date_key", "first_sale_date_key", "seller_sk", "origin", "landing_page_id",
    "is_won", "is_activated", "is_activation_eligible", "days_to_close", "days_to_first_sale", "business_segment",
    "lead_type", "lead_behaviour_primary", "business_type", "sdr_id", "sr_id", "declared_monthly_revenue",
    "seller_gmv", "seller_orders")
write_gold(fact_leads, "fact_leads")

# %% [markdown]
# ## funnel_stage and measures (helper tables for the semantic model)

# %%
funnel_stage = spark.createDataFrame([
    ("Seller Acquisition", 1, "MQL (lead)", "Marketing qualified lead that requested contact"),
    ("Seller Acquisition", 2, "Deal won", "Lead signed as a seller by the sales team"),
    ("Seller Acquisition", 3, "Active seller", "Won seller that made at least one sale"),
    ("Order Fulfilment", 1, "Order placed", "Every order"),
    ("Order Fulfilment", 2, "Approved", "Payment approved"),
    ("Order Fulfilment", 3, "Shipped", "Handed to the carrier"),
    ("Order Fulfilment", 4, "Delivered", "Delivered to the customer"),
    ("Order Fulfilment", 5, "Delivered on time", "Delivered on or before the promised date"),
    ("Order Fulfilment", 6, "Perfect order", "On time and rated 4-5 stars"),
    ("Customer Retention", 1, "First purchase", "Customers with a valid order"),
    ("Customer Retention", 2, "Second purchase", "Customers with 2+ valid orders"),
    ("Customer Retention", 3, "Third purchase", "Customers with 3+ valid orders"),
], "funnel_name string, stage_order int, stage_name string, stage_description string") \
    .withColumn("funnel_stage_key", F.concat_ws("-", F.col("funnel_name"), F.col("stage_order").cast("string")))
write_gold(funnel_stage, "funnel_stage")

write_gold(spark.createDataFrame([(1,)], "measure_anchor int"), "measures")

# %% [markdown]
# ## Integrity checks (fail the run if the model would be broken in Power BI)

# %%
checks = []


def check(name, ok, detail=""):
    checks.append((name, "PASS" if ok else "FAIL", str(detail)))


for dim, key in [("dim_date", "date_key"), ("dim_customer", "customer_sk"), ("dim_seller", "seller_sk"), ("dim_product", "product_sk")]:
    d = spark.table(tgt(dim))
    dupes = d.groupBy(key).count().filter("count > 1").count()
    check(f"{dim}.{key} is unique", dupes == 0, f"{dupes} duplicate keys")

for fact, fk, dim, key in [("fact_orders", "customer_sk", "dim_customer", "customer_sk"),
                           ("fact_orders", "order_date_key", "dim_date", "date_key"),
                           ("fact_order_items", "seller_sk", "dim_seller", "seller_sk"),
                           ("fact_order_items", "product_sk", "dim_product", "product_sk"),
                           ("fact_order_items", "customer_sk", "dim_customer", "customer_sk"),
                           ("fact_payments", "order_date_key", "dim_date", "date_key"),
                           ("fact_leads", "seller_sk", "dim_seller", "seller_sk"),
                           ("fact_leads", "first_contact_date_key", "dim_date", "date_key")]:
    orphans = (spark.table(tgt(fact)).filter(F.col(fk).isNotNull())
               .join(spark.table(tgt(dim)).select(F.col(key).alias(fk)), fk, "left_anti").count())
    check(f"{fact}.{fk} -> {dim}", orphans == 0, f"{orphans} orphan rows")

check("fact_orders rows = Silver orders", fact_orders.count() == s_orders.count(), f"{fact_orders.count():,}")
check("fact_order_items rows = Silver items", spark.table(tgt("fact_order_items")).count() == s_items.count())
check("fact_payments rows = Silver payments", spark.table(tgt("fact_payments")).count() == s_pay.count())
check("fact_leads rows = Silver leads", spark.table(tgt("fact_leads")).count() == s_leads.count())
gmv_orders = fact_orders.filter("is_valid_order").agg(F.sum("order_value")).first()[0]
gmv_items = spark.table(tgt("fact_order_items")).filter("is_valid_order").agg(F.sum("item_value")).first()[0]
check("GMV reconciles (orders vs items)", abs(float(gmv_orders) - float(gmv_items)) < 0.01, f"{gmv_orders} vs {gmv_items}")

checks_df = spark.createDataFrame(checks, "check_name string, status string, detail string")
display(checks_df)
failed = [c for c in checks if c[1] == "FAIL"]
if failed:
    raise AssertionError(f"Gold integrity checks failed: {failed}")
print("Gold star schema complete - all integrity checks passed.")
