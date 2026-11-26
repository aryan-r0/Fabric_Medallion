# 1 · Domain and dataset selection

## Decision

| | |
|---|---|
| **Domain** | E-commerce marketplace (retail), including the marketplace's **seller-acquisition** marketing funnel |
| **Dataset** | **Brazilian E-Commerce Public Dataset by Olist** + its companion **Marketing Funnel by Olist** |
| **Source** | Kaggle: [olistbr/brazilian-ecommerce](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) and [olistbr/marketing-funnel-olist](https://www.kaggle.com/datasets/olistbr/marketing-funnel-olist) |
| **Publisher** | Olist, the largest department store in Brazilian marketplaces. This is real commercial data, anonymised |
| **Size** | 11 CSV files · ~126 MB · ~1.56 million rows (99,441 orders, Sep 2016 → Oct 2018; 8,000 leads, Jun 2017 → May 2018) |
| **Licence** | The main dataset is published under **CC BY-NC-SA 4.0** (non-commercial use with attribution, so it is fine for coursework). I could not confirm the Marketing Funnel licence from search results. Check the licence field on its Kaggle page before you submit. |

### Why e-commerce?
The assignment asks for KPIs, a data model, **conversion reports** and dashboards. E-commerce is the domain where all four are natural:
* KPIs are well known (GMV, AOV, on-time delivery, review score, repeat rate, conversion rate…).
* The data is relational, with customers, sellers, products, orders, payments, reviews and geography, so a real **star schema** is needed.
* Conversion is central to the business: leads → sellers, orders → delivered → happy customers, first → repeat purchase.

> **How "conversion report" is interpreted here:** a report that follows entities through ordered stages (a funnel)
> and shows stage-to-stage and end-to-end conversion rates, broken down by drivers such as channel, region or month.
> This project delivers three such funnels (see [04_gold_layer.md](04_gold_layer.md)).

## Candidates compared

Each candidate was scored 1–5 against the assignment's requirements.

| Requirement | **Olist E-Commerce + Marketing Funnel** (Kaggle) | TheLook eCommerce (BigQuery public data) | Maven "Fuzzy Factory" toy store (Maven Analytics) | AdventureWorks / Contoso (Microsoft samples) |
|---|---|---|---|---|
| **Raw, unprocessed** (Silver has real work to do) | **5**: mixed quoting, multi-line text, mojibake, typos in column names, untranslated categories, impossible timestamps | 2: synthetic and clean | 2: clean | 1: already a modelled OLTP database |
| **Complete, no missing links** | **5**: 0 orphan keys across all transactional links (verified, see below) | 5: synthetic, so always consistent | 5 | 5 |
| **Every form of correlated data** | **5**: customers, sellers, products, orders, items, payments, reviews (text + score), logistics timestamps, geolocation, leads, deals | 4: users, products, orders, inventory, web events (no reviews/payments) | 3: sessions, page views, orders, refunds only | 3: sales and products, no funnel or logistics |
| **Conversion funnels possible** | **5**: lead → won → active seller; order → delivered → perfect; 1st → 2nd purchase | 5: web-session funnel | 5: web funnel and A/B tests | 1 |
| **Real-world credibility** | **5**: real anonymised marketplace data | 2: synthetic | 2: synthetic | 2: fictional |
| **Easy to get into Fabric** | 4: free Kaggle download, then upload | 2: needs a Google Cloud project to export | 4 | 5 |
| **Total** | **29 / 30** | 20 | 21 | 17 |

**Runner-up:** TheLook eCommerce is the best alternative if you specifically want a *website click-stream* funnel. But it
is synthetic and already clean, so the Bronze → Silver step would have little to show.

## The 11 files

| # | File | Rows | Grain / key | What it holds |
|---|---|---:|---|---|
| 1 | `olist_orders_dataset.csv` | 99,441 | `order_id` | order status and the 5 lifecycle timestamps (purchase, approval, carrier pickup, delivery, promised date) |
| 2 | `olist_order_items_dataset.csv` | 112,650 | `order_id` + `order_item_id` | product, seller, price, freight, seller's shipping limit |
| 3 | `olist_order_payments_dataset.csv` | 103,886 | `order_id` + `payment_sequential` | payment type, instalments, value |
| 4 | `olist_order_reviews_dataset.csv` | 99,224 | `review_id` + `order_id` | 1–5 score, comment title and message (Portuguese), dates |
| 5 | `olist_customers_dataset.csv` | 99,441 | `customer_id` (one per order) | `customer_unique_id` (the real person), zip prefix, city, state |
| 6 | `olist_sellers_dataset.csv` | 3,095 | `seller_id` | zip prefix, city, state |
| 7 | `olist_products_dataset.csv` | 32,951 | `product_id` | category (Portuguese), name/description length, photos, weight, dimensions |
| 8 | `product_category_name_translation.csv` | 71 | `product_category_name` | Portuguese → English category names |
| 9 | `olist_geolocation_dataset.csv` | 1,000,163 | *(no key: ~52 rows per zip prefix)* | zip prefix → latitude, longitude, city, state |
| 10 | `olist_marketing_qualified_leads_dataset.csv` | 8,000 | `mql_id` | first contact date, landing page, traffic origin |
| 11 | `olist_closed_deals_dataset.csv` | 842 | `mql_id` (→ `seller_id`) | won date, sales reps (SDR/SR), business segment, lead type, behaviour profile, declared size and revenue |

### Source entity-relationship diagram

```mermaid
erDiagram
    CUSTOMERS ||--o{ ORDERS : "places (customer_id)"
    ORDERS ||--o{ ORDER_ITEMS : "contains (order_id)"
    ORDERS ||--o{ ORDER_PAYMENTS : "paid by (order_id)"
    ORDERS ||--o{ ORDER_REVIEWS : "reviewed in (order_id)"
    PRODUCTS ||--o{ ORDER_ITEMS : "sold as (product_id)"
    SELLERS ||--o{ ORDER_ITEMS : "fulfils (seller_id)"
    CATEGORY_TRANSLATION ||--o{ PRODUCTS : "translates (category name)"
    GEOLOCATION }o--o{ CUSTOMERS : "zip_code_prefix"
    GEOLOCATION }o--o{ SELLERS : "zip_code_prefix"
    MARKETING_QUALIFIED_LEADS ||--o| CLOSED_DEALS : "converts to (mql_id)"
    CLOSED_DEALS |o--o| SELLERS : "becomes (seller_id)"
```

The closed deals link to `seller_id`, so the marketing funnel connects to actual sales. That makes the full value
chain visible: **lead → won seller → seller's sales → delivery → customer review**.

## Profiling results (run on the raw files)

### Referential integrity: "no missing links"

| Link | Orphans |
|---|---:|
| orders.customer_id → customers | **0** |
| order_items.order_id → orders | **0** |
| order_items.product_id → products | **0** |
| order_items.seller_id → sellers | **0** |
| order_payments.order_id → orders | **0** |
| order_reviews.order_id → orders | **0** |
| closed_deals.mql_id → marketing_qualified_leads | **0** |

Explainable gaps, all handled in Silver/Gold rather than hidden:
* **775 orders have no items.** 603 are `unavailable` and 164 `canceled`, so these are legitimate.
* **1 order has no payment record.** It is kept, with payment value 0 in Gold.
* **13 products use 2 categories that have no English translation** (`pc_gamer`, `portateis_cozinha_e_preparadores_de_alimentos`). Translations are added manually in Silver.
* **278 customers and 7 sellers have a zip prefix that is not in the geolocation file.** Their city/state is kept and the coordinates are left empty.
* **462 of 842 won deals never appear in the sellers file.** That file only lists sellers with sales, so these are won-but-not-yet-active sellers. Gold builds a *conformed* `dim_seller` that includes them.

### Data-quality issues → Silver rules

| Issue found | Count | How Silver handles it |
|---|---:|---|
| Inconsistent CSV quoting; reviews contain line breaks inside quotes (CRLF file) | 3,852 multi-line comments | read with `multiLine=True` and proper escaping (otherwise 104,162 broken rows) |
| Zip prefixes with leading zeros (`01037`) | all rows | read as text, kept as 5-character text |
| UTF-8 BOM in the translation file header | 1 | column names sanitised in Bronze |
| Column-name typos `product_name_lenght`, `product_description_lenght` | 2 columns | renamed to `_length` |
| Geolocation: 1,000,163 rows for 19,015 zips; 42 points outside Brazil; 8,556 zips with several spellings (`sao paulo`, `são paulo`, `sa£o paulo`) | — | drop out-of-bounds points, one row per zip (median coordinates, most frequent clean city) |
| Seller city typed as `sp / sp`, `04482255`, `vendas@creditparts.com.br`, `sbc/sp`, `rio de janeiro \rio de janeiro` | 24 values | normalise accents and punctuation, keep text before `/ \ ,`, fall back to the zip's city |
| Products without category | 610 | `uncategorized` |
| Products with weight 0 or missing | 6 | weight set to null |
| English category typos (`fashio_female_clothing`, `costruction_tools_*`, `home_confort`) | 4 | corrected |
| Carrier pickup **before** payment approval | 1,359 | kept, flagged (`dq_carrier_before_approved`), excluded from handling-time KPI |
| Carrier pickup before purchase | 166 | flagged, excluded from dispatch-SLA KPI |
| Delivered before carrier pickup | 23 | flagged, excluded from transit-time KPI |
| Status `delivered` but no delivery date | 8 | flagged |
| Status `canceled` but has a delivery date | 6 | flagged |
| Payment type `not_defined` (value 0) | 3 | standardised to `not_defined`, flagged |
| Credit-card payments with 0 instalments | 2 | set to 1, flagged |
| Review id reused on several orders | 789 ids | key = (review_id, order_id) |
| Orders with 2–3 reviews | 547 orders | `is_latest_review` flag. Gold uses the latest review only |
| Lead origin missing | 60 | `unknown` |
| `declared_monthly_revenue = 0` | 797 of 842 | treated as "not declared" (null) |
| Deal "won" before the lead's first contact | 1 | flagged, excluded from days-to-close |
| Sparse deal attributes (`has_company`, `has_gtin`, `average_stock`) | ~92% empty | kept as nullable, flagged |
| Edge months with very few orders (2016-09: 4, 2016-12: 1, 2018-09: 16, 2018-10: 4) | — | `is_in_analysis_window` = Jan 2017 – Aug 2018 for trends and the KPI table |

### Headline numbers you will reproduce

| Metric | Value |
|---|---:|
| Orders (all / valid) | 99,441 / 98,207 |
| GMV of valid orders (price + freight) | R$ 15,735,527 |
| Average order value | R$ 160.24 |
| Customers (unique people) | 96,096, of which only 3.0% bought twice |
| On-time delivery | 93.2% |
| Average delivery time | 12.6 days |
| Average review score | 4.09 / 5 |
| Review score **on time vs late** | **4.29 vs 2.27** |
| Seller dispatch SLA met | 90.6% |
| MQLs → deals won → active sellers | 8,000 → 842 (10.5%) → 379 |

## Known limitations (mention these in your presentation)
* **No product cost**, so there is no margin or profit KPI. **No marketing spend**, so there is no CAC or ROI.
* **Closed deals were only recorded from Dec 2017.** Lead cohorts from 2017 therefore look like they convert badly
  (0–5%) compared with 2018 cohorts (10–14%). This is a data-collection artefact, not a performance drop.
* **Deals won in Sep–Nov 2018 cannot have sales**, because the order data ends. `is_activation_eligible` handles this right-censoring.
* `customer_id` changes with every order. The real customer is `customer_unique_id`, and repeat-purchase analysis must use it.
* Reviews are in Portuguese, and Olist replaced company names in the text with *Game of Thrones* house names.
