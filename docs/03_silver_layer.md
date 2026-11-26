# 3 · Silver layer: cleanse, standardise, validate

> **Time:** about 30 minutes · **Notebook:** `02_silver_cleanse_olist` · **Default lakehouse:** `LH_Silver`

## 3.1 Run it

1. Open `02_silver_cleanse_olist`. Attach **LH_Silver** as the default lakehouse (optionally also add LH_Bronze).
2. **Run all** (about 3–4 minutes).

The notebook reads the **latest batch** of every Bronze table (`LH_Bronze.olist.*`) and writes clean tables to
`LH_Silver.olist.*`, plus data-quality results to `LH_Silver.dq.*`.

## 3.2 What Silver does, table by table

| Silver table | Key | Main transformations |
|---|---|---|
| `product_category_translation` | `category_name_pt` | 71 official + 2 manual translations; 4 English spelling fixes |
| `geolocation` | `zip_code_prefix` | 1,000,163 points → **19,010 zips**: drop 42 points outside Brazil, median lat/lng, most frequent clean city |
| `customers` | `customer_id` | zip as 5-character text, city normalised (accents, junk, `a/b` forms), state validated against the 27 UFs, geo fallback |
| `sellers` | `seller_id` | same city repair. 7 sellers fixed (`sp`, `sp / sp`, `04482255`, an e-mail address…) |
| `products` | `product_id` | typo columns renamed (`..._lenght` → `..._length`), English category, `uncategorized`, weight 0 → null, `volume_cm3` |
| `orders` | `order_id` | timestamps typed, status lower-cased, **7 lifecycle-anomaly flags** (`dq_*`), `dq_issue_count` |
| `order_items` | `order_id`, `order_item_id` | money as `DECIMAL(12,2)`, FK checks to orders/products/sellers |
| `order_payments` | `order_id`, `payment_sequential` | type standardised, instalments 0 → 1 (flagged) |
| `order_reviews` | `review_id`, `order_id` | comments cleaned (line breaks removed), `has_comment`, `is_latest_review`, `reviews_on_order` |
| `marketing_qualified_leads` | `mql_id` | date typed, origin null → `unknown` |
| `closed_deals` | `mql_id` | won date, booleans (`1/0/True/False` all handled), revenue 0 → null, primary behaviour profile, won-before-contact flag |

### Text normalisation without Python UDFs
City cleaning uses only Spark built-in functions (`translate`, `regexp_replace`, `split`). It therefore runs on
Fabric's **native execution engine** and stays fast. Examples:

| Raw value | Clean value |
|---|---|
| `são paulo`, `sao paulo`, `sa£o paulo` | `sao paulo` |
| `rio de janeiro \rio de janeiro`, `rio de janeiro, rio de janeiro, brasil` | `rio de janeiro` |
| `sbc/sp` | `sao bernardo do campo` |
| `santa barbara d´oeste` | `santa barbara d'oeste` |
| `04482255`, `vendas@creditparts.com.br`, `sp / sp` | null → replaced by the zip prefix's city from `geolocation` |

## 3.3 The data-quality framework

Every table runs a list of rules `(rule_name, dimension, severity, failing_condition)`:

* **error** rules (missing/duplicate primary key, broken foreign key, impossible values such as price ≤ 0 or a review
  score of 7): failing rows are **removed from Silver** and written to `dq.quarantine` as JSON, with the rule names.
* **warn** rules (late or impossible timestamps, missing optional attributes): rows stay, and the rule counts how many are affected.
* Every rule result is appended to `dq.dq_results` with a `run_id`, so data quality can be tracked over time and shown in Power BI.

Rule dimensions used: **completeness, uniqueness, validity, integrity, consistency**.

**Expected result on the Olist data:** 75 rules → **50 PASS, 25 WARN, 0 FAIL, 0 quarantined rows**. The raw
data has no broken keys, but it has plenty of warnings:

```
[DQ] orders        rows=99,441  issues: carrier_before_approved=1,359, carrier_before_purchase=166,
                                        delivered_before_carrier=23, delivered_status_without_date=8,
                                        cancelled_with_delivery_date=6
[DQ] order_reviews rows=99,224  issues: order_has_multiple_reviews=1,098, review_id_reused_across_orders=1,603
[DQ] closed_deals  rows=842     issues: won_before_first_contact=1, monthly_revenue_not_declared=797, ...
```

### Demo: prove the quarantine works (tested)
Create a scratch notebook with **LH_Bronze** as its default lakehouse and append three deliberately bad rows:

```python
from pyspark.sql import functions as F

base = spark.table("olist.order_items").limit(1)
bad = (base                                                                   # 1) duplicate primary key
       .unionByName(base.withColumn("order_id", F.lit("f" * 32)))              # 2) order that does not exist
       .unionByName(base.withColumn("order_item_id", F.lit("99"))
                        .withColumn("price", F.lit("-5.00"))))                 # 3) impossible price
bad.write.mode("append").saveAsTable("olist.order_items")
```

Run `02_silver_cleanse_olist` again. Expected result:

```
[DQ] order_items  rows=112,653  issues: pk_duplicate=1, fk_order_missing=1, price_not_positive=1, freight_zero=383
Rules evaluated: 75 | quarantined rows: 3
```

`dq.quarantine` now holds the three rows (as JSON, with the rule that caught each), `dq.dq_results` shows those three
rules as **FAIL**, and `olist.order_items` in Silver still has exactly 112,650 clean rows. To restore, run notebook
`01` (it overwrites Bronze from the raw files) and then `02` again.

## 3.4 Load modes: full refresh vs incremental

The `LOAD_MODE` parameter controls how Silver tables are written:

| Value | Behaviour | When to use |
|---|---|---|
| `overwrite` (default) | full refresh, idempotent (re-running gives the same result) | static snapshots like this dataset |
| `merge` | Delta **MERGE** upsert on the primary key (update changed rows, insert new ones) | daily incremental files |

Both modes were tested. Mention `merge` in your presentation as the production pattern.

## 3.5 Verify

SQL analytics endpoint of **LH_Silver**:

```sql
-- data-quality summary of the latest run
SELECT table_name, rule_name, dimension, severity, failed_rows, total_rows, pass_rate_pct, status
FROM dq.dq_results
WHERE run_id = (SELECT MAX(run_id) FROM dq.dq_results) AND failed_rows > 0
ORDER BY table_name, failed_rows DESC;

-- lifecycle anomalies kept but flagged
SELECT order_status, COUNT(*) AS orders, SUM(CAST(dq_carrier_before_approved AS INT)) AS carrier_before_approved
FROM olist.orders GROUP BY order_status ORDER BY orders DESC;

-- one row per zip now
SELECT COUNT(*) AS zips, MAX(points) AS max_points_per_zip FROM olist.geolocation;
```

Expected row counts: customers 99,441 · sellers 3,095 · products 32,951 · orders 99,441 · order_items 112,650 ·
order_payments 103,886 · order_reviews 99,224 · marketing_qualified_leads 8,000 · closed_deals 842 ·
geolocation 19,010 · product_category_translation 73.

## Screenshots to capture
- [ ] Notebook 02 output with the `[DQ]` lines and "Rules evaluated: 75 | quarantined rows: 0"
- [ ] `LH_Silver` Tables pane (schemas `olist` and `dq`)
- [ ] SQL query result on `dq.dq_results`
- [ ] Before/after example: raw seller city vs clean city (query Bronze and Silver side by side)

**Next:** [04_gold_layer.md](04_gold_layer.md)
