# 6 · The data model: Direct Lake semantic model

> **Time:** about 60 minutes · **Item:** semantic model `SM_Olist` (Direct Lake on OneLake, built on `LH_Gold`)

## 6.1 Create the semantic model

1. Open **LH_Gold** → ribbon **New semantic model**.
2. Name: `SM_Olist` · Workspace: `Olist-Medallion`.
3. Select these **15 tables**:

| Schema `model` | Schema `kpi` |
|---|---|
| `dim_date`, `dim_customer`, `dim_seller`, `dim_product` | `kpi_definitions`, `kpi_monthly` |
| `fact_orders`, `fact_order_items`, `fact_payments`, `fact_leads` | `funnel_monthly`, `customer_cohorts` |
| `funnel_stage`, `measures` | `dq_scorecard` |

4. **Confirm**. The model opens in the browser (web modeling).

> **Why Direct Lake?** Power BI reads the Gold Delta tables in OneLake directly: no import copy, no scheduled refresh
> of data, yet import-like speed. *Direct Lake on OneLake* is Microsoft's recommended option for new models.
> The trade-off is that regular calculated columns are not supported, which is why every derived column was built in the Gold notebooks.

To work in **Power BI Desktop** instead: **OneLake catalog → SM_Olist → … → Edit** (live editing). Everything below
works in both. Changes save straight to the service.

## 6.2 Relationships (16)

### Option A (recommended, 1 minute): TMDL script
1. In the model, open **TMDL view** (web: *TMDL View (Preview)* button; Desktop: left-hand icon).
2. Open a new tab, paste the content of [`powerbi/01_relationships.tmdl`](../powerbi/01_relationships.tmdl) → **Apply**.

### Option B: by hand (Manage relationships → New)
All are **many-to-one (*:1)**, **single** cross-filter direction:

| From (many) | To (one) | Active |
|---|---|---|
| `fact_orders[order_date_key]` | `dim_date[date_key]` | ✅ |
| `fact_orders[delivered_date_key]` | `dim_date[date_key]` | ❌ (inactive, used with `USERELATIONSHIP`) |
| `fact_orders[customer_sk]` | `dim_customer[customer_sk]` | ✅ |
| `fact_order_items[order_date_key]` | `dim_date[date_key]` | ✅ |
| `fact_order_items[customer_sk]` | `dim_customer[customer_sk]` | ✅ |
| `fact_order_items[seller_sk]` | `dim_seller[seller_sk]` | ✅ |
| `fact_order_items[product_sk]` | `dim_product[product_sk]` | ✅ |
| `fact_payments[order_date_key]` | `dim_date[date_key]` | ✅ |
| `fact_payments[customer_sk]` | `dim_customer[customer_sk]` | ✅ |
| `fact_leads[first_contact_date_key]` | `dim_date[date_key]` | ✅ |
| `fact_leads[won_date_key]` | `dim_date[date_key]` | ❌ (inactive) |
| `fact_leads[seller_sk]` | `dim_seller[seller_sk]` | ✅ |
| `kpi_monthly[kpi_id]` | `kpi_definitions[kpi_id]` | ✅ |
| `kpi_monthly[month_date_key]` | `dim_date[date_key]` | ✅ |
| `funnel_monthly[cohort_month_key]` | `dim_date[date_key]` | ✅ |
| `customer_cohorts[cohort_month_key]` | `dim_date[date_key]` | ✅ |

`funnel_stage`, `measures` and `dq_scorecard` stay **disconnected** on purpose.

> Use **either** option A or option B. If Power BI already created some relationships automatically, delete them
> before applying the script.

## 6.3 Mark the date table
Select `dim_date` → **Mark as date table** → date column **`date`**. Time-intelligence measures (`[GMV PY]`, `[GMV YTD]`,
`DATEADD`…) need this. It works even though the relationships use the integer `date_key`.

## 6.4 Measures (104, in 11 display folders)

### Option A (recommended): TMDL script
1. TMDL view → new tab → paste [`powerbi/02_measures.tmdl`](../powerbi/02_measures.tmdl) → **Apply**.
2. You get 104 measures in the `measures` table, organised in folders `01 Sales` … `11 Labels`, with format strings,
   descriptions and the **dynamic format strings** used by the KPI table.
3. Hide the column `measures[measure_anchor]`. The table now shows the calculator icon and sorts to the top as the
   model's measure table.

### Option B: DAX query view
1. **DAX query view** → paste [`powerbi/02_measures_dax_query_view.dax`](../powerbi/02_measures_dax_query_view.dax) → **Run**
   (you see a GMV / orders / AOV summary by year) → **Update model with changes**.
2. Set format strings yourself (see [`powerbi/measures_reference.md`](../powerbi/measures_reference.md)). For
   `KPI Actual`, `KPI Target`, `KPI Prior Month` and `KPI Prior Year` choose **Format → Dynamic** and enter:
   `SELECTEDVALUE ( kpi_definitions[format_string], "#,0.00" )`.

All measures and relationships were **validated automatically** against the real Gold tables. The validator checks
every `table[column]`, measure reference, text literal and relationship data type (`tools/build_powerbi_assets.py --schemas …`).

## 6.5 Model hygiene (what reviewers look for)

**Hide** technical columns (right-click → *Hide in report view*):
* every `*_sk` and `*_key` column on fact tables, and `customer_sk` / `seller_sk` / `product_sk` / `date_key` on dimensions;
* `kpi_monthly[kpi_id]`, `kpi_monthly[month_date_key]`, `funnel_monthly[cohort_month_key]`, `customer_cohorts[cohort_month_key]`,
  `funnel_stage[funnel_stage_key]`, `measures[measure_anchor]`;
* raw numeric fact columns that are covered by measures (for example `fact_orders[review_score]`), if you want report
  authors to use the measures.

**Sort by column** (select the column → *Sort by column*):

| Table | Column | Sort by |
|---|---|---|
| `dim_date` | `month_name`, `month_short` | `month_num` |
| `dim_date` | `month_label` | `year_month_key` |
| `dim_date` | `day_name`, `day_short` | `day_of_week_num` |
| `dim_date` | `quarter` | `quarter_num` |
| `dim_product` | `size_band` | `size_band_order` |
| `fact_order_items` | `distance_band` | `distance_band_order` |
| `fact_payments` | `installment_band` | `installment_band_order` |
| `funnel_stage` | `stage_name` | `stage_order` |
| `kpi_definitions` | `kpi_name` | `display_order` |

**Data categories** (column → *Data category*), so maps work: `dim_customer` / `dim_seller`: `city` → City,
`state_name` → State or Province, `state_geo` → Place, `country` → Country/Region, `lat` → Latitude, `lng` → Longitude.

**Summarisation:** set *Don't summarize* on numeric attributes such as `dim_date[year]`, `dim_date[month_num]`,
`dim_product[weight_g]`, `customer_cohorts[months_since_first]` and `kpi_definitions[display_order]`.

**Optional:** add a *Calendar* hierarchy on `dim_date` (year → quarter → month_label → date) and a *Geography*
hierarchy on `dim_customer` (region → state_name → city).

## 6.6 Verify the model (DAX query view)

Run these queries and compare with the expected values (all-time, no filters):

```dax
EVALUATE
ROW (
    "GMV", [GMV],
    "Valid Orders", [Valid Orders],
    "AOV", [AOV],
    "On-Time Delivery %", [On-Time Delivery %],
    "Avg Delivery Days", [Avg Delivery Days],
    "Avg Review Score", [Avg Review Score],
    "Avg Review (On Time)", [Avg Review (On Time)],
    "Avg Review (Late)", [Avg Review (Late)],
    "Perfect Order %", [Perfect Order %],
    "Cancellation %", [Cancellation %],
    "Repeat Customer Rate % (Lifetime)", [Repeat Customer Rate % (Lifetime)],
    "Seller Dispatch SLA %", [Seller Dispatch SLA %],
    "MQLs", [MQLs],
    "Deals Won", [Deals Won],
    "Lead Conversion %", [Lead Conversion %],
    "Activated Sellers", [Activated Sellers],
    "Seller Activation % (Eligible)", [Seller Activation % (Eligible)]
)
```

| Measure | Expected | Measure | Expected |
|---|---:|---|---:|
| GMV | R$ 15,735,527 | Perfect Order % | 76.6% |
| Valid Orders | 98,207 | Cancellation % | 1.24% |
| AOV | R$ 160.24 | Repeat Customer Rate % (Lifetime) | 3.04% |
| On-Time Delivery % | 93.2% | Seller Dispatch SLA % | 90.6% |
| Avg Delivery Days | 12.6 | MQLs | 8,000 |
| Avg Review Score | 4.09 | Deals Won | 842 |
| Avg Review (On Time) | 4.29 | Lead Conversion % | 10.5% |
| Avg Review (Late) | 2.27 | Activated Sellers | 379 |
| | | Seller Activation % (Eligible) | 49.6% |

These values were computed independently in Spark from the Gold tables. If your numbers differ, check that the
relationships are single-direction and active/inactive as listed, and that `dim_date` is marked as a date table.

```dax
EVALUATE
SUMMARIZECOLUMNS (
    funnel_stage[funnel_name], funnel_stage[stage_order], funnel_stage[stage_name],
    "Value", [Funnel Value],
    "% of previous", [Funnel % of Previous Stage],
    "% of first", [Funnel % of First Stage]
)
ORDER BY funnel_stage[funnel_name], funnel_stage[stage_order]
```

Expected funnel values: Customer Retention 94,990 → 2,888 → 236 · Order Fulfilment 99,441 → 99,295 → 97,660 → 96,478
→ 89,936 → 73,932 · Seller Acquisition 8,000 → 842 → 379.

```dax
EVALUATE
SUMMARIZECOLUMNS (
    kpi_definitions[display_order], kpi_definitions[kpi_name],
    "As of", [KPI As Of], "Actual", [KPI Actual], "Target", [KPI Target], "Status", [KPI Status]
)
ORDER BY kpi_definitions[display_order]
```

This returns each KPI's latest month (Aug 2018 for order KPIs, May 2018 for MQL KPIs). Values match the table in
[04_gold_layer.md](04_gold_layer.md#43-the-kpi-table-lh_goldkpi).

## Screenshots to capture
- [ ] Model diagram (star schema layout: dim_date on top, facts in the middle, dimensions around them)
- [ ] Measures pane showing the display folders
- [ ] DAX query view verification results

**Next:** [07_reports_and_dashboards.md](07_reports_and_dashboards.md)
