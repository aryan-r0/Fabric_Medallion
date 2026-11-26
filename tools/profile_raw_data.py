"""Profile the 11 raw Olist CSV files (row counts, nulls, keys, referential integrity, anomalies).

    pip install duckdb
    python tools/profile_raw_data.py --raw-dir /path/to/folder/with/the/11/csv/files

This is the analysis behind docs/01_dataset.md. Every value is read as text (like the Bronze layer) and
cast only inside the checks, so the script never "fixes" anything by accident.
"""
from __future__ import annotations

import argparse
import pathlib

import duckdb

FILES = {
    "customers": "olist_customers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "translation": "product_category_name_translation.csv",
    "leads": "olist_marketing_qualified_leads_dataset.csv",
    "deals": "olist_closed_deals_dataset.csv",
}

KEYS = [("customers", "customer_id"), ("customers", "customer_unique_id"), ("orders", "order_id"),
        ("products", "product_id"), ("sellers", "seller_id"), ("order_items", "order_id || '-' || order_item_id"),
        ("payments", "order_id || '-' || payment_sequential"), ("reviews", "review_id"),
        ("reviews", "review_id || '-' || order_id"), ("leads", "mql_id"), ("deals", "mql_id"),
        ("geolocation", "geolocation_zip_code_prefix")]

ORPHANS = {
    "orders.customer_id -> customers": "SELECT COUNT(*) FROM orders o ANTI JOIN customers c USING (customer_id)",
    "order_items.order_id -> orders": "SELECT COUNT(*) FROM order_items i ANTI JOIN orders o USING (order_id)",
    "order_items.product_id -> products": "SELECT COUNT(*) FROM order_items i ANTI JOIN products p USING (product_id)",
    "order_items.seller_id -> sellers": "SELECT COUNT(*) FROM order_items i ANTI JOIN sellers s USING (seller_id)",
    "payments.order_id -> orders": "SELECT COUNT(*) FROM payments p ANTI JOIN orders o USING (order_id)",
    "reviews.order_id -> orders": "SELECT COUNT(*) FROM reviews r ANTI JOIN orders o USING (order_id)",
    "deals.mql_id -> leads": "SELECT COUNT(*) FROM deals d ANTI JOIN leads l USING (mql_id)",
    "deal sellers missing from sellers file": "SELECT COUNT(*) FROM deals d ANTI JOIN sellers s USING (seller_id)",
    "categories without translation": "SELECT COUNT(DISTINCT product_category_name) FROM products p ANTI JOIN translation t "
                                      "USING (product_category_name) WHERE p.product_category_name IS NOT NULL",
    "customers whose zip is not in geolocation": "SELECT COUNT(*) FROM customers WHERE customer_zip_code_prefix NOT IN "
                                                 "(SELECT geolocation_zip_code_prefix FROM geolocation)",
    "orders without items": "SELECT COUNT(*) FROM orders o ANTI JOIN order_items i USING (order_id)",
    "orders without payments": "SELECT COUNT(*) FROM orders o ANTI JOIN payments p USING (order_id)",
}

ANOMALIES = {
    "carrier pickup before approval": "SELECT COUNT(*) FROM orders WHERE TRY_CAST(order_delivered_carrier_date AS TIMESTAMP) "
                                      "< TRY_CAST(order_approved_at AS TIMESTAMP)",
    "delivered before carrier pickup": "SELECT COUNT(*) FROM orders WHERE TRY_CAST(order_delivered_customer_date AS TIMESTAMP) "
                                       "< TRY_CAST(order_delivered_carrier_date AS TIMESTAMP)",
    "status delivered without delivery date": "SELECT COUNT(*) FROM orders WHERE order_status = 'delivered' "
                                              "AND order_delivered_customer_date IS NULL",
    "geolocation points outside Brazil": "SELECT COUNT(*) FROM geolocation WHERE TRY_CAST(geolocation_lat AS DOUBLE) NOT BETWEEN "
                                         "-33.75 AND 5.27 OR TRY_CAST(geolocation_lng AS DOUBLE) NOT BETWEEN -73.99 AND -34.79",
    "zip prefixes with several city spellings": "SELECT COUNT(*) FROM (SELECT geolocation_zip_code_prefix FROM geolocation "
                                                "GROUP BY 1 HAVING COUNT(DISTINCT geolocation_city) > 1)",
    "payment type not_defined": "SELECT COUNT(*) FROM payments WHERE payment_type = 'not_defined'",
    "review ids used on several orders": "SELECT COUNT(*) FROM (SELECT review_id FROM reviews GROUP BY 1 "
                                         "HAVING COUNT(DISTINCT order_id) > 1)",
    "orders with several reviews": "SELECT COUNT(*) FROM (SELECT order_id FROM reviews GROUP BY 1 HAVING COUNT(*) > 1)",
    "deals with declared revenue 0": "SELECT COUNT(*) FROM deals WHERE TRY_CAST(declared_monthly_revenue AS DOUBLE) = 0",
    "deals won before first contact": "SELECT COUNT(*) FROM deals d JOIN leads l USING (mql_id) "
                                      "WHERE TRY_CAST(won_date AS TIMESTAMP) < TRY_CAST(first_contact_date AS TIMESTAMP)",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", required=True)
    raw = pathlib.Path(ap.parse_args().raw_dir)
    con = duckdb.connect()
    for table, file in FILES.items():
        con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_csv('{raw / file}', all_varchar = true, "
                    "header = true, nullstr = ['', '\\N'])")

    one = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    print("# Row counts and nulls")
    for table in FILES:
        n = one(f"SELECT COUNT(*) FROM {table}")
        cols = [r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()]
        nulls = con.execute("SELECT " + ", ".join(f'COUNT(*) - COUNT("{c}")' for c in cols) + f" FROM {table}").fetchone()
        detail = ", ".join(f"{c}={v:,}" for c, v in zip(cols, nulls) if v)
        print(f"{table:<12} {n:>10,} rows" + (f" | nulls: {detail}" if detail else ""))

    print("\n# Key uniqueness (rows vs distinct)")
    for table, key in KEYS:
        print(f"{table}.{key}: {one(f'SELECT COUNT(*) FROM {table}'):,} vs {one(f'SELECT COUNT(DISTINCT {key}) FROM {table}'):,}")

    print("\n# Referential integrity and coverage")
    for name, sql in ORPHANS.items():
        print(f"{name:<45} {one(sql):>8,}")

    print("\n# Anomalies")
    for name, sql in ANOMALIES.items():
        print(f"{name:<45} {one(sql):>8,}")


if __name__ == "__main__":
    main()
