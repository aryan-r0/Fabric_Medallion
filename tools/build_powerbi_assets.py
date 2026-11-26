"""Single source of truth for the Power BI semantic model: relationships + DAX measures.

    python tools/build_powerbi_assets.py                          # generate files
    python tools/build_powerbi_assets.py --schemas .local_run/gold_schemas.json   # generate + validate

Generates (in powerbi/):
  01_relationships.tmdl            paste into TMDL view and Apply -> creates all relationships
  02_measures.tmdl                 paste into TMDL view and Apply -> creates every measure (folders, formats,
                                   descriptions and the dynamic format strings used by the KPI table)
  02_measures_dax_query_view.dax   alternative: paste into DAX query view and click "Update model with changes"
  measures_reference.md            human-readable list of every measure

Validation (when --schemas points at the file written by tests/run_local.py) checks every
table[column] reference, every [Measure] reference, string literals compared with columns, DAX function
names, bracket balance and relationship column types against the real Gold tables.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "powerbi"
MEASURE_TABLE = "measures"   # Gold table model.measures (1 row, hidden column) holds every measure

PCT, PCT2, DELTA = "0.0%", "0.00%", "+0.0%;-0.0%;0.0%"
CNT, BRL, BRL2, DEC1, DEC2 = "#,0", "R$ #,0", "R$ #,0.00", "0.0", "0.00"

# (from_table, from_column, to_table, to_column, active)
RELATIONSHIPS = [
    ("fact_orders", "order_date_key", "dim_date", "date_key", True),
    ("fact_orders", "delivered_date_key", "dim_date", "date_key", False),
    ("fact_orders", "customer_sk", "dim_customer", "customer_sk", True),
    ("fact_order_items", "order_date_key", "dim_date", "date_key", True),
    ("fact_order_items", "customer_sk", "dim_customer", "customer_sk", True),
    ("fact_order_items", "seller_sk", "dim_seller", "seller_sk", True),
    ("fact_order_items", "product_sk", "dim_product", "product_sk", True),
    ("fact_payments", "order_date_key", "dim_date", "date_key", True),
    ("fact_payments", "customer_sk", "dim_customer", "customer_sk", True),
    ("fact_leads", "first_contact_date_key", "dim_date", "date_key", True),
    ("fact_leads", "won_date_key", "dim_date", "date_key", False),
    ("fact_leads", "seller_sk", "dim_seller", "seller_sk", True),
    ("kpi_monthly", "kpi_id", "kpi_definitions", "kpi_id", True),
    ("kpi_monthly", "month_date_key", "dim_date", "date_key", True),
    ("funnel_monthly", "cohort_month_key", "dim_date", "date_key", True),
    ("customer_cohorts", "cohort_month_key", "dim_date", "date_key", True),
]


def M(name, folder, fmt, desc, expr, fmt_def=None):
    return {"name": name, "folder": folder, "format": fmt, "description": desc, "expr": expr.strip("\n"), "fmt_def": fmt_def}


def valid(table, extra=""):
    return f"{table}[is_valid_order] = TRUE (){extra}"


def kpi_value(column):
    return f"""
VAR _month = MAX ( kpi_monthly[month_start_date] )
RETURN
    IF (
        HASONEVALUE ( kpi_definitions[kpi_id] ),
        CALCULATE ( SUM ( kpi_monthly[{column}] ), kpi_monthly[month_start_date] = _month )
    )"""


def kpi_text(column):
    return f"""
VAR _month = MAX ( kpi_monthly[month_start_date] )
RETURN
    IF (
        HASONEVALUE ( kpi_definitions[kpi_id] ),
        CALCULATE ( MAX ( kpi_monthly[{column}] ), kpi_monthly[month_start_date] = _month )
    )"""


KPI_FORMAT = 'SELECTEDVALUE ( kpi_definitions[format_string], "#,0.00" )'


def customers_with(n):
    return f"""
COUNTROWS (
    FILTER (
        VALUES ( fact_orders[customer_sk] ),
        CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_valid_order] = TRUE () ) >= {n}
    )
)"""


MEASURES = [
    # ------------------------------------------------------------------ 01 Sales
    M("Total Orders", "01 Sales", CNT, "All orders, any status.", "COUNTROWS ( fact_orders )"),
    M("Valid Orders", "01 Sales", CNT, "Orders that were not cancelled or unavailable.",
      f"CALCULATE ( COUNTROWS ( fact_orders ), {valid('fact_orders')} )"),
    M("Orders (Items)", "01 Sales", CNT, "Valid orders counted from the item table, so it also responds to product and seller filters.",
      f"CALCULATE ( DISTINCTCOUNT ( fact_order_items[order_id] ), {valid('fact_order_items')} )"),
    M("GMV", "01 Sales", BRL, "Gross merchandise value: item price + freight of valid orders.",
      f"CALCULATE ( SUM ( fact_order_items[item_value] ), {valid('fact_order_items')} )"),
    M("Product Revenue", "01 Sales", BRL, "Item prices of valid orders (excluding freight).",
      f"CALCULATE ( SUM ( fact_order_items[price] ), {valid('fact_order_items')} )"),
    M("Freight Revenue", "01 Sales", BRL, "Freight charged on valid orders.",
      f"CALCULATE ( SUM ( fact_order_items[freight_value] ), {valid('fact_order_items')} )"),
    M("Freight % of GMV", "01 Sales", PCT, "Share of GMV that is freight.", "DIVIDE ( [Freight Revenue], [GMV] )"),
    M("AOV", "01 Sales", BRL2, "Average order value = GMV / valid orders with items.", "DIVIDE ( [GMV], [Orders (Items)] )"),
    M("Items Sold", "01 Sales", CNT, "Order items in valid orders.",
      f"CALCULATE ( COUNTROWS ( fact_order_items ), {valid('fact_order_items')} )"),
    M("Items per Order", "01 Sales", DEC2, "Average basket size.", "DIVIDE ( [Items Sold], [Orders (Items)] )"),
    M("Avg Item Price", "01 Sales", BRL2, "Average price per item sold.", "DIVIDE ( [Product Revenue], [Items Sold] )"),
    M("Active Sellers", "01 Sales", CNT, "Sellers with at least one item in a valid order.",
      f"CALCULATE ( DISTINCTCOUNT ( fact_order_items[seller_sk] ), {valid('fact_order_items')} )"),
    M("Payment Value", "01 Sales", BRL, "Amount paid for valid orders (all payment methods).",
      f"CALCULATE ( SUM ( fact_payments[payment_value] ), {valid('fact_payments')} )"),
    M("Credit Card Share %", "01 Sales", PCT, "Share of payment value paid by credit card.",
      'DIVIDE ( CALCULATE ( [Payment Value], fact_payments[payment_type] = "Credit Card" ), [Payment Value] )'),
    M("Avg Installments (Credit Card)", "01 Sales", DEC1, "Average number of instalments on credit-card payments.",
      f'CALCULATE ( AVERAGE ( fact_payments[payment_installments] ), fact_payments[payment_type] = "Credit Card", {valid("fact_payments")} )'),

    # ------------------------------------------------------------------ 02 Time intelligence
    M("GMV PM", "02 Time Intelligence", BRL, "GMV in the previous month.",
      "CALCULATE ( [GMV], DATEADD ( dim_date[date], -1, MONTH ) )"),
    M("GMV MoM %", "02 Time Intelligence", DELTA, "Month-over-month GMV growth.", "DIVIDE ( [GMV] - [GMV PM], [GMV PM] )"),
    M("GMV PY", "02 Time Intelligence", BRL, "GMV in the same period last year.",
      "CALCULATE ( [GMV], SAMEPERIODLASTYEAR ( dim_date[date] ) )"),
    M("GMV YoY %", "02 Time Intelligence", DELTA, "Year-over-year GMV growth.", "DIVIDE ( [GMV] - [GMV PY], [GMV PY] )"),
    M("GMV YTD", "02 Time Intelligence", BRL, "GMV year to date.", "TOTALYTD ( [GMV], dim_date[date] )"),
    M("GMV Rolling 3M", "02 Time Intelligence", BRL, "GMV over the last 3 months up to the selected date.",
      "CALCULATE ( [GMV], DATESINPERIOD ( dim_date[date], MAX ( dim_date[date] ), -3, MONTH ) )"),
    M("Valid Orders PY", "02 Time Intelligence", CNT, "Valid orders in the same period last year.",
      "CALCULATE ( [Valid Orders], SAMEPERIODLASTYEAR ( dim_date[date] ) )"),
    M("Valid Orders YoY %", "02 Time Intelligence", DELTA, "Year-over-year order growth.",
      "DIVIDE ( [Valid Orders] - [Valid Orders PY], [Valid Orders PY] )"),

    # ------------------------------------------------------------------ 03 Customers
    M("Active Customers", "03 Customers", CNT, "Distinct customers with a valid order in the period.",
      f"CALCULATE ( DISTINCTCOUNT ( fact_orders[customer_sk] ), {valid('fact_orders')} )"),
    M("New Customers", "03 Customers", CNT, "Customers whose first valid order falls in the period.",
      "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_first_purchase] = TRUE () )"),
    M("Returning Customers", "03 Customers", CNT, "Customers in the period who had bought before.",
      "CALCULATE ( DISTINCTCOUNT ( fact_orders[customer_sk] ), fact_orders[is_repeat_purchase] = TRUE () )"),
    M("Returning Customer %", "03 Customers", PCT, "Returning customers as a share of active customers.",
      "DIVIDE ( [Returning Customers], [Active Customers] )"),
    M("Repeat Customer Rate % (Lifetime)", "03 Customers", PCT2, "Customers with 2+ valid orders over the whole history.",
      'DIVIDE ( CALCULATE ( COUNTROWS ( dim_customer ), dim_customer[customer_type] = "Repeat" ), '
      "CALCULATE ( COUNTROWS ( dim_customer ), dim_customer[valid_orders] > 0 ) )"),
    M("Customers (Items)", "03 Customers", CNT, "Distinct customers from the item table (responds to product/seller filters).",
      f"CALCULATE ( DISTINCTCOUNT ( fact_order_items[customer_sk] ), {valid('fact_order_items')} )"),
    M("GMV per Customer", "03 Customers", BRL2, "GMV divided by distinct customers.", "DIVIDE ( [GMV], [Customers (Items)] )"),
    M("Customers 1+ Orders", "03 Customers", CNT, "Customers with at least one valid order in the period.", customers_with(1)),
    M("Customers 2+ Orders", "03 Customers", CNT, "Customers with two or more valid orders in the period.", customers_with(2)),
    M("Customers 3+ Orders", "03 Customers", CNT, "Customers with three or more valid orders in the period.", customers_with(3)),

    # ------------------------------------------------------------------ 04 Operations
    M("Delivered Orders", "04 Operations", CNT, "Orders with status delivered.",
      "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_delivered] = TRUE () )"),
    M("On-Time Orders", "04 Operations", CNT, "Delivered on or before the promised date.",
      "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_on_time] = TRUE () )"),
    M("Late Orders", "04 Operations", CNT, "Delivered after the promised date.",
      "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_late] = TRUE () )"),
    M("On-Time Delivery %", "04 Operations", PCT, "On-time orders / delivered orders with a delivery date.",
      "DIVIDE ( [On-Time Orders], [On-Time Orders] + [Late Orders] )"),
    M("Avg Delivery Days", "04 Operations", DEC1, "Average days from purchase to delivery.", "AVERAGE ( fact_orders[delivery_days] )"),
    M("Avg Promised Days", "04 Operations", DEC1, "Average days between purchase and the promised delivery date.",
      "AVERAGE ( fact_orders[promised_days] )"),
    M("Avg Days Late", "04 Operations", DEC1, "For late orders: average days after the promised date.",
      "CALCULATE ( AVERAGE ( fact_orders[delay_days] ), fact_orders[is_late] = TRUE () )"),
    M("Avg Approval Hours", "04 Operations", DEC1, "Hours from purchase to payment approval.", "AVERAGE ( fact_orders[approval_hours] )"),
    M("Avg Handling Days", "04 Operations", DEC1, "Days from approval to hand-over to the carrier.", "AVERAGE ( fact_orders[handling_days] )"),
    M("Avg Transit Days", "04 Operations", DEC1, "Days from carrier pickup to delivery.", "AVERAGE ( fact_orders[transit_days] )"),
    M("Cancelled Orders", "04 Operations", CNT, "Orders cancelled or unavailable.",
      "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_cancelled] = TRUE () )"),
    M("Cancellation %", "04 Operations", PCT2, "Cancelled or unavailable orders / all orders.", "DIVIDE ( [Cancelled Orders], [Total Orders] )"),
    M("Seller Dispatch SLA %", "04 Operations", PCT, "Items handed to the carrier before the seller's shipping limit.",
      "DIVIDE (\n    CALCULATE ( COUNTROWS ( fact_order_items ), fact_order_items[is_dispatched_on_time] = TRUE () ),\n"
      "    CALCULATE ( COUNTROWS ( fact_order_items ), NOT ISBLANK ( fact_order_items[is_dispatched_on_time] ) )\n)"),
    M("On-Time % (Items)", "04 Operations", PCT, "On-time rate at item level - use with seller, product or distance.",
      "DIVIDE (\n    CALCULATE ( COUNTROWS ( fact_order_items ), fact_order_items[is_on_time] = TRUE () ),\n"
      "    CALCULATE ( COUNTROWS ( fact_order_items ), NOT ISBLANK ( fact_order_items[is_on_time] ) )\n)"),
    M("Avg Delivery Days (Items)", "04 Operations", DEC1, "Delivery days at item level - use with seller, product or distance.",
      "AVERAGE ( fact_order_items[delivery_days] )"),
    M("Avg Distance km", "04 Operations", CNT, "Average customer-to-seller distance.", "AVERAGE ( fact_order_items[distance_km] )"),
    M("Delivered Orders (by Delivery Date)", "04 Operations", CNT, "Delivered orders counted on the delivery date (inactive relationship).",
      "CALCULATE ( [Delivered Orders], USERELATIONSHIP ( fact_orders[delivered_date_key], dim_date[date_key] ) )"),

    # ------------------------------------------------------------------ 05 Satisfaction
    M("Reviews", "05 Satisfaction", CNT, "Orders with a customer review.",
      "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[has_review] = TRUE () )"),
    M("Avg Review Score", "05 Satisfaction", DEC2, "Average latest review score per order (1-5).", "AVERAGE ( fact_orders[review_score] )"),
    M("Positive Review %", "05 Satisfaction", PCT, "Reviews with 4-5 stars.",
      "DIVIDE ( CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_positive_review] = TRUE () ), [Reviews] )"),
    M("Negative Review %", "05 Satisfaction", PCT, "Reviews with 1-2 stars.",
      "DIVIDE ( CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_negative_review] = TRUE () ), [Reviews] )"),
    M("Perfect Orders", "05 Satisfaction", CNT, "Delivered on time and rated 4-5 stars.",
      "CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_perfect_order] = TRUE () )"),
    M("Perfect Order %", "05 Satisfaction", PCT, "Perfect orders / delivered orders.", "DIVIDE ( [Perfect Orders], [Delivered Orders] )"),
    M("Avg Review (On Time)", "05 Satisfaction", DEC2, "Average review score of on-time orders.",
      "CALCULATE ( [Avg Review Score], fact_orders[is_on_time] = TRUE () )"),
    M("Avg Review (Late)", "05 Satisfaction", DEC2, "Average review score of late orders.",
      "CALCULATE ( [Avg Review Score], fact_orders[is_late] = TRUE () )"),
    M("Review Gap (On Time vs Late)", "05 Satisfaction", DEC2, "How many stars a late delivery costs.",
      "[Avg Review (On Time)] - [Avg Review (Late)]"),
    M("Avg Review (Items)", "05 Satisfaction", DEC2, "Item-weighted review score - use with seller or product.",
      "AVERAGE ( fact_order_items[review_score] )"),

    # ------------------------------------------------------------------ 06 Seller acquisition
    M("MQLs", "06 Seller Acquisition", CNT, "Marketing qualified leads (by first-contact date).", "COUNTROWS ( fact_leads )"),
    M("Deals Won", "06 Seller Acquisition", CNT, "Leads that became sellers.",
      "CALCULATE ( COUNTROWS ( fact_leads ), fact_leads[is_won] = TRUE () )"),
    M("Lead Conversion %", "06 Seller Acquisition", PCT, "Deals won / MQLs.", "DIVIDE ( [Deals Won], [MQLs] )"),
    M("Activated Sellers", "06 Seller Acquisition", CNT, "Won sellers that made at least one sale.",
      "CALCULATE ( COUNTROWS ( fact_leads ), fact_leads[is_activated] = TRUE () )"),
    M("Won to Active %", "06 Seller Acquisition", PCT, "Activated sellers / deals won.", "DIVIDE ( [Activated Sellers], [Deals Won] )"),
    M("Seller Activation % (Eligible)", "06 Seller Acquisition", PCT,
      "Activation rate counting only deals won at least 30 days before the order data ends (fair comparison).",
      "DIVIDE (\n    CALCULATE ( COUNTROWS ( fact_leads ), fact_leads[is_activation_eligible] = TRUE (), fact_leads[is_activated] = TRUE () ),\n"
      "    CALCULATE ( COUNTROWS ( fact_leads ), fact_leads[is_activation_eligible] = TRUE () )\n)"),
    M("MQL to Active %", "06 Seller Acquisition", PCT, "End-to-end conversion: activated sellers / MQLs.",
      "DIVIDE ( [Activated Sellers], [MQLs] )"),
    M("Avg Days to Close", "06 Seller Acquisition", DEC1, "Days from first contact to won deal.", "AVERAGE ( fact_leads[days_to_close] )"),
    M("Median Days to Close", "06 Seller Acquisition", "0", "Median sales cycle (robust to outliers).", "MEDIAN ( fact_leads[days_to_close] )"),
    M("Avg Days to First Sale", "06 Seller Acquisition", DEC1, "Days from won deal to the seller's first sale.",
      "AVERAGE ( fact_leads[days_to_first_sale] )"),
    M("GMV from Acquired Sellers", "06 Seller Acquisition", BRL, "Lifetime GMV generated by sellers won through marketing.",
      "SUM ( fact_leads[seller_gmv] )"),
    M("GMV per Won Deal", "06 Seller Acquisition", BRL, "Value of a won deal.", "DIVIDE ( [GMV from Acquired Sellers], [Deals Won] )"),
    M("Deals Won (by Won Date)", "06 Seller Acquisition", CNT, "Deals counted on the date they were won (inactive relationship).",
      "CALCULATE ( [Deals Won], USERELATIONSHIP ( fact_leads[won_date_key], dim_date[date_key] ) )"),
    M("Avg Days to Close (by Won Date)", "06 Seller Acquisition", DEC1, "Sales cycle of the deals won in the period.",
      "CALCULATE ( [Avg Days to Close], USERELATIONSHIP ( fact_leads[won_date_key], dim_date[date_key] ) )"),

    # ------------------------------------------------------------------ 07 Funnels
    M("Funnel Value", "07 Funnels", CNT, "Entities reaching the funnel stage on the axis (use with funnel_stage).", """
VAR _funnel = SELECTEDVALUE ( funnel_stage[funnel_name] )
VAR _stage = SELECTEDVALUE ( funnel_stage[stage_order] )
RETURN
    SWITCH (
        TRUE (),
        _funnel = "Seller Acquisition" && _stage = 1, [MQLs],
        _funnel = "Seller Acquisition" && _stage = 2, [Deals Won],
        _funnel = "Seller Acquisition" && _stage = 3, [Activated Sellers],
        _funnel = "Order Fulfilment" && _stage = 1, [Total Orders],
        _funnel = "Order Fulfilment" && _stage = 2, CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[reached_approved] = TRUE () ),
        _funnel = "Order Fulfilment" && _stage = 3, CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[reached_shipped] = TRUE () ),
        _funnel = "Order Fulfilment" && _stage = 4, CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[reached_delivered] = TRUE () ),
        _funnel = "Order Fulfilment" && _stage = 5, CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[reached_on_time] = TRUE () ),
        _funnel = "Order Fulfilment" && _stage = 6, [Perfect Orders],
        _funnel = "Customer Retention" && _stage = 1, [Customers 1+ Orders],
        _funnel = "Customer Retention" && _stage = 2, [Customers 2+ Orders],
        _funnel = "Customer Retention" && _stage = 3, [Customers 3+ Orders]
    )"""),
    # REMOVEFILTERS ( funnel_stage ) matters: the funnel axis is stage_name (sorted by stage_order), so a plain
    # filter on stage_order would intersect with the current stage_name and return blank.
    M("Funnel % of First Stage", "07 Funnels", PCT, "Stage value / first stage of the same funnel.", """
VAR _funnel = SELECTEDVALUE ( funnel_stage[funnel_name] )
VAR _first =
    CALCULATE (
        [Funnel Value],
        REMOVEFILTERS ( funnel_stage ),
        funnel_stage[funnel_name] = _funnel,
        funnel_stage[stage_order] = 1
    )
RETURN
    DIVIDE ( [Funnel Value], _first )"""),
    M("Funnel % of Previous Stage", "07 Funnels", PCT, "Stage-to-stage conversion.", """
VAR _funnel = SELECTEDVALUE ( funnel_stage[funnel_name] )
VAR _stage = SELECTEDVALUE ( funnel_stage[stage_order] )
VAR _previous =
    CALCULATE (
        [Funnel Value],
        REMOVEFILTERS ( funnel_stage ),
        funnel_stage[funnel_name] = _funnel,
        funnel_stage[stage_order] = _stage - 1
    )
RETURN
    IF ( _stage = 1, 1, DIVIDE ( [Funnel Value], _previous ) )"""),
    M("Funnel Drop-off", "07 Funnels", CNT, "Entities lost since the previous stage.", """
VAR _funnel = SELECTEDVALUE ( funnel_stage[funnel_name] )
VAR _stage = SELECTEDVALUE ( funnel_stage[stage_order] )
VAR _previous =
    CALCULATE (
        [Funnel Value],
        REMOVEFILTERS ( funnel_stage ),
        funnel_stage[funnel_name] = _funnel,
        funnel_stage[stage_order] = _stage - 1
    )
RETURN
    IF ( _stage > 1, _previous - [Funnel Value] )"""),
    M("Funnel Title", "07 Funnels", None, "Dynamic title for funnel visuals.",
      '"Funnel: " & SELECTEDVALUE ( funnel_stage[funnel_name], "select one funnel" )'),

    # ------------------------------------------------------------------ 08 KPI table
    M("KPI Actual", "08 KPI Table", None, "Actual value of the KPI for the latest month in the current filter.",
      kpi_value("actual_value"), KPI_FORMAT),
    M("KPI Target", "08 KPI Table", None, "Target for the KPI (fixed benchmark or run rate).", kpi_value("target_value"), KPI_FORMAT),
    M("KPI Prior Month", "08 KPI Table", None, "Value in the previous month.", kpi_value("prior_month_value"), KPI_FORMAT),
    M("KPI Prior Year", "08 KPI Table", None, "Value in the same month last year.", kpi_value("prior_year_value"), KPI_FORMAT),
    M("KPI Variance %", "08 KPI Table", DELTA, "(Actual - Target) / Target.", kpi_value("variance_to_target_pct")),
    M("KPI MoM %", "08 KPI Table", DELTA, "Change vs previous month.", kpi_value("mom_change_pct")),
    M("KPI YoY %", "08 KPI Table", DELTA, "Change vs same month last year.", kpi_value("yoy_change_pct")),
    M("KPI Status", "08 KPI Table", None, "On Track / At Risk / Off Track / No Target.", kpi_text("status")),
    M("KPI Status Color", "08 KPI Table", None, "Hex colour for conditional formatting (Format > Font color > Field value).",
      kpi_text("status_color")),
    M("KPI Trend", "08 KPI Table", None, "Improving / Worsening vs previous month (respects KPI direction).", kpi_text("trend")),
    M("KPI Status Icon", "08 KPI Table", None, "A dot coloured with [KPI Status Color].",
      'IF ( NOT ISBLANK ( [KPI Status] ), UNICHAR ( 9679 ) )'),
    M("KPI As Of", "08 KPI Table", None, "Month the KPI values refer to.", """
IF (
    HASONEVALUE ( kpi_definitions[kpi_id] ),
    FORMAT ( MAX ( kpi_monthly[month_start_date] ), "MMM yyyy" )
)"""),
    M("KPIs On Track", "08 KPI Table", CNT, "Number of KPIs on track in the latest month of the selection.",
      'COUNTROWS ( FILTER ( VALUES ( kpi_definitions[kpi_id] ), [KPI Status] = "On Track" ) )'),
    M("KPIs At Risk", "08 KPI Table", CNT, "Number of KPIs at risk in the latest month of the selection.",
      'COUNTROWS ( FILTER ( VALUES ( kpi_definitions[kpi_id] ), [KPI Status] = "At Risk" ) )'),
    M("KPIs Off Track", "08 KPI Table", CNT, "Number of KPIs off track in the latest month of the selection.",
      'COUNTROWS ( FILTER ( VALUES ( kpi_definitions[kpi_id] ), [KPI Status] = "Off Track" ) )'),

    # ------------------------------------------------------------------ 09 Data quality
    M("DQ Rules Evaluated", "09 Data Quality", CNT, "Rules run in the latest Silver load.", "COUNTROWS ( dq_scorecard )"),
    M("DQ Rules Passed", "09 Data Quality", CNT, "Rules with no failing rows.",
      'CALCULATE ( COUNTROWS ( dq_scorecard ), dq_scorecard[status] = "PASS" )'),
    M("DQ Rules Warned", "09 Data Quality", CNT, "Warn rules with flagged rows.",
      'CALCULATE ( COUNTROWS ( dq_scorecard ), dq_scorecard[status] = "WARN" )'),
    M("DQ Rules Failed", "09 Data Quality", CNT, "Error rules that quarantined rows.",
      'CALCULATE ( COUNTROWS ( dq_scorecard ), dq_scorecard[status] = "FAIL" )'),
    M("DQ Rule Pass %", "09 Data Quality", PCT, "Share of rules that passed.", "DIVIDE ( [DQ Rules Passed], [DQ Rules Evaluated] )"),
    M("DQ Flagged Rows", "09 Data Quality", CNT, "Rows flagged by warn rules or quarantined by error rules.",
      "SUM ( dq_scorecard[failed_rows] )"),
    M("DQ Row Pass %", "09 Data Quality", "0.000%", "Share of row checks that passed.",
      "1 - DIVIDE ( SUM ( dq_scorecard[failed_rows] ), SUM ( dq_scorecard[total_rows] ) )"),

    # ------------------------------------------------------------------ 10 Cohorts
    M("Cohort Retention %", "10 Cohorts", PCT2, "Active customers / cohort size (use cohort_label x months_since_first).",
      "DIVIDE ( SUM ( customer_cohorts[active_customers] ), SUM ( customer_cohorts[cohort_size] ) )"),
    M("Cohort Size", "10 Cohorts", CNT, "Customers whose first purchase was in the cohort month.",
      "CALCULATE ( SUM ( customer_cohorts[cohort_size] ), customer_cohorts[months_since_first] = 0 )"),

    # ------------------------------------------------------------------ 11 Labels
    M("Selected Period", "11 Labels", None, "Text for report subtitles.",
      '"Period: " & FORMAT ( MIN ( dim_date[date] ), "MMM yyyy" ) & " - " & FORMAT ( MAX ( dim_date[date] ), "MMM yyyy" )'),
]


# ----------------------------------------------------------------------------- writers
def q(name: str) -> str:
    """Quote a TMDL object name when needed."""
    return f"'{name.replace(chr(39), chr(39) * 2)}'" if re.search(r"[\s.=:']|[^\x00-\x7F]|^[0-9]", name) else name


def write_relationships_tmdl() -> str:
    lines = ["createOrReplace", ""]
    for ft, fc, tt, tc, active in RELATIONSHIPS:
        lines.append(f"\trelationship rel_{ft}__{fc}")
        if not active:
            lines.append("\t\tisActive: false")
        lines.append(f"\t\tfromColumn: {ft}.{fc}")
        lines.append(f"\t\ttoColumn: {tt}.{tc}")
        lines.append("")
    return "\n".join(lines)


def write_measures_tmdl() -> str:
    lines = ["createOrReplace", "", f"\tref table {MEASURE_TABLE}", ""]
    for m in MEASURES:
        lines.append(f"\t\t/// {m['description']}")
        if "\n" in m["expr"]:
            lines.append(f"\t\tmeasure {q(m['name'])} =")
            lines.extend("\t\t\t\t" + ln if ln.strip() else "" for ln in m["expr"].split("\n"))
        else:
            lines.append(f"\t\tmeasure {q(m['name'])} = {m['expr']}")
        if m["fmt_def"]:
            lines.append(f"\t\t\tformatStringDefinition = {m['fmt_def']}")
        elif m["format"]:
            lines.append(f"\t\t\tformatString: {m['format']}")
        lines.append(f"\t\t\tdisplayFolder: {m['folder']}")
        lines.append("")
    return "\n".join(lines)


def write_dax_query_view() -> str:
    out = [
        "// Paste into Power BI DAX query view (Desktop live edit, or the web) and click 'Update model with changes'.",
        "// DAX query view does not set format strings, folders or dynamic formats; set those afterwards in Model view,",
        "// or use 02_measures.tmdl in TMDL view instead (recommended).",
        "DEFINE",
    ]
    for m in MEASURES:
        out.append(f"    /// {m['description']}")
        body = m["expr"].replace("\n", "\n        ")
        out.append(f"    MEASURE '{MEASURE_TABLE}'[{m['name']}] =\n        {body}")
    out += [
        "",
        "EVALUATE",
        "    SUMMARIZECOLUMNS (",
        "        dim_date[year],",
        '        "GMV", [GMV],',
        '        "Valid Orders", [Valid Orders],',
        '        "AOV", [AOV],',
        '        "On-Time Delivery %", [On-Time Delivery %],',
        '        "Avg Review Score", [Avg Review Score],',
        '        "Lead Conversion %", [Lead Conversion %]',
        "    )",
        "    ORDER BY dim_date[year]",
    ]
    return "\n".join(out) + "\n"


def write_reference_md() -> str:
    rows = ["# DAX measure reference", "",
            f"Generated from `tools/build_powerbi_assets.py` - {len(MEASURES)} measures, all stored in the `{MEASURE_TABLE}` table.", ""]
    folder = None
    for m in MEASURES:
        if m["folder"] != folder:
            folder = m["folder"]
            rows += ["", f"## {folder}", "", "| Measure | Format | What it means | DAX |", "|---|---|---|---|"]
        dax = m["expr"].replace("\n", " ").replace("|", "\\|")
        dax = re.sub(r"\s{2,}", " ", dax)
        fmt = "dynamic (per KPI)" if m["fmt_def"] else (m["format"] or "text")
        rows.append(f"| **{m['name']}** | `{fmt}` | {m['description']} | `{dax}` |")
    return "\n".join(rows) + "\n"


# ----------------------------------------------------------------------------- validation
DAX_FUNCTIONS = {
    "AVERAGE", "CALCULATE", "COUNTROWS", "DATEADD", "DATESINPERIOD", "DISTINCTCOUNT", "DIVIDE", "FILTER", "FORMAT",
    "HASONEVALUE", "IF", "ISBLANK", "MAX", "MEDIAN", "MIN", "MONTH", "NOT", "REMOVEFILTERS", "SAMEPERIODLASTYEAR",
    "SELECTEDVALUE", "SUM", "SWITCH", "TOTALYTD", "TRUE", "UNICHAR", "USERELATIONSHIP", "VALUES",
}


# Values that are valid by design even if the current data does not contain them.
KNOWN_DOMAINS = {("dq_scorecard", "status"): ["PASS", "WARN", "FAIL"]}


def validate(schema_file: pathlib.Path) -> list[str]:
    tables = json.loads(schema_file.read_text())
    for (t, c), domain in KNOWN_DOMAINS.items():
        if t in tables:
            tables[t].setdefault("values", {})[c] = sorted(set(tables[t]["values"].get(c, [])) | set(domain))
    names = {m["name"] for m in MEASURES}
    errors = []
    if len(names) != len(MEASURES):
        errors.append("duplicate measure names")
    if MEASURE_TABLE not in tables:
        errors.append(f"measure table '{MEASURE_TABLE}' not found in Gold")
    for m in MEASURES:
        expr = m["expr"]
        no_strings = re.sub(r'"[^"]*"', '""', expr)
        if no_strings.count("(") != no_strings.count(")") or no_strings.count("[") != no_strings.count("]"):
            errors.append(f"{m['name']}: unbalanced brackets")
        for t, c in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\[([^\]]+)\]", no_strings):
            if t not in tables:
                errors.append(f"{m['name']}: unknown table {t}")
            elif c not in tables[t]["columns"]:
                errors.append(f"{m['name']}: unknown column {t}[{c}]")
        for ref in re.findall(r"(?<![A-Za-z0-9_\]'])\[([^\]]+)\]", no_strings):
            if ref not in names:
                errors.append(f"{m['name']}: unknown measure [{ref}]")
        for fn in re.findall(r"\b([A-Z][A-Z0-9.]*)\s*\(", no_strings):
            if fn not in DAX_FUNCTIONS:
                errors.append(f"{m['name']}: unexpected function {fn}()")
        for t, c, lit in re.findall(r'([A-Za-z_][A-Za-z0-9_]*)\[([^\]]+)\]\s*=\s*"([^"]*)"', expr):
            values = tables.get(t, {}).get("values", {}).get(c)
            if values is not None and lit not in values:
                errors.append(f"{m['name']}: value \"{lit}\" not found in {t}[{c}] (values: {values[:10]})")
        for t, c in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\[([^\]]+)\]\s*=\s*TRUE", expr):
            if tables.get(t, {}).get("columns", {}).get(c) != "boolean":
                errors.append(f"{m['name']}: {t}[{c}] compared with TRUE() but is not boolean")
    # literals used inside SWITCH for funnels
    funnels = set(tables.get("funnel_stage", {}).get("values", {}).get("funnel_name", []))
    for lit in re.findall(r'_funnel = "([^"]+)"', next(m["expr"] for m in MEASURES if m["name"] == "Funnel Value")):
        if funnels and lit not in funnels:
            errors.append(f"Funnel Value: funnel '{lit}' not in funnel_stage")
    for ft, fc, tt, tc, _ in RELATIONSHIPS:
        for t, c in ((ft, fc), (tt, tc)):
            if t not in tables or c not in tables[t]["columns"]:
                errors.append(f"relationship column missing: {t}.{c}")
        if ft in tables and tt in tables and tables[ft]["columns"].get(fc) != tables[tt]["columns"].get(tc):
            errors.append(f"relationship type mismatch: {ft}.{fc} ({tables[ft]['columns'].get(fc)}) "
                          f"-> {tt}.{tc} ({tables[tt]['columns'].get(tc)})")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--schemas", help="gold_schemas.json written by tests/run_local.py")
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    (OUT / "01_relationships.tmdl").write_text(write_relationships_tmdl(), encoding="utf-8")
    (OUT / "02_measures.tmdl").write_text(write_measures_tmdl(), encoding="utf-8")
    (OUT / "02_measures_dax_query_view.dax").write_text(write_dax_query_view(), encoding="utf-8")
    (OUT / "measures_reference.md").write_text(write_reference_md(), encoding="utf-8")
    print(f"Generated {len(MEASURES)} measures and {len(RELATIONSHIPS)} relationships in {OUT.relative_to(ROOT)}/")
    if args.schemas:
        errors = validate(pathlib.Path(args.schemas))
        if errors:
            print("VALIDATION FAILED:")
            for e in errors:
                print("  -", e)
            return 1
        print("Validation passed: every table, column, measure, literal and relationship matches the Gold schema.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
