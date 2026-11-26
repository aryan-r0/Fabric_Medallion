# DAX measure reference

Generated from `tools/build_powerbi_assets.py` - 104 measures, all stored in the `measures` table.


## 01 Sales

| Measure | Format | What it means | DAX |
|---|---|---|---|
| **Total Orders** | `#,0` | All orders, any status. | `COUNTROWS ( fact_orders )` |
| **Valid Orders** | `#,0` | Orders that were not cancelled or unavailable. | `CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_valid_order] = TRUE () )` |
| **Orders (Items)** | `#,0` | Valid orders counted from the item table, so it also responds to product and seller filters. | `CALCULATE ( DISTINCTCOUNT ( fact_order_items[order_id] ), fact_order_items[is_valid_order] = TRUE () )` |
| **GMV** | `R$ #,0` | Gross merchandise value: item price + freight of valid orders. | `CALCULATE ( SUM ( fact_order_items[item_value] ), fact_order_items[is_valid_order] = TRUE () )` |
| **Product Revenue** | `R$ #,0` | Item prices of valid orders (excluding freight). | `CALCULATE ( SUM ( fact_order_items[price] ), fact_order_items[is_valid_order] = TRUE () )` |
| **Freight Revenue** | `R$ #,0` | Freight charged on valid orders. | `CALCULATE ( SUM ( fact_order_items[freight_value] ), fact_order_items[is_valid_order] = TRUE () )` |
| **Freight % of GMV** | `0.0%` | Share of GMV that is freight. | `DIVIDE ( [Freight Revenue], [GMV] )` |
| **AOV** | `R$ #,0.00` | Average order value = GMV / valid orders with items. | `DIVIDE ( [GMV], [Orders (Items)] )` |
| **Items Sold** | `#,0` | Order items in valid orders. | `CALCULATE ( COUNTROWS ( fact_order_items ), fact_order_items[is_valid_order] = TRUE () )` |
| **Items per Order** | `0.00` | Average basket size. | `DIVIDE ( [Items Sold], [Orders (Items)] )` |
| **Avg Item Price** | `R$ #,0.00` | Average price per item sold. | `DIVIDE ( [Product Revenue], [Items Sold] )` |
| **Active Sellers** | `#,0` | Sellers with at least one item in a valid order. | `CALCULATE ( DISTINCTCOUNT ( fact_order_items[seller_sk] ), fact_order_items[is_valid_order] = TRUE () )` |
| **Payment Value** | `R$ #,0` | Amount paid for valid orders (all payment methods). | `CALCULATE ( SUM ( fact_payments[payment_value] ), fact_payments[is_valid_order] = TRUE () )` |
| **Credit Card Share %** | `0.0%` | Share of payment value paid by credit card. | `DIVIDE ( CALCULATE ( [Payment Value], fact_payments[payment_type] = "Credit Card" ), [Payment Value] )` |
| **Avg Installments (Credit Card)** | `0.0` | Average number of instalments on credit-card payments. | `CALCULATE ( AVERAGE ( fact_payments[payment_installments] ), fact_payments[payment_type] = "Credit Card", fact_payments[is_valid_order] = TRUE () )` |

## 02 Time Intelligence

| Measure | Format | What it means | DAX |
|---|---|---|---|
| **GMV PM** | `R$ #,0` | GMV in the previous month. | `CALCULATE ( [GMV], DATEADD ( dim_date[date], -1, MONTH ) )` |
| **GMV MoM %** | `+0.0%;-0.0%;0.0%` | Month-over-month GMV growth. | `DIVIDE ( [GMV] - [GMV PM], [GMV PM] )` |
| **GMV PY** | `R$ #,0` | GMV in the same period last year. | `CALCULATE ( [GMV], SAMEPERIODLASTYEAR ( dim_date[date] ) )` |
| **GMV YoY %** | `+0.0%;-0.0%;0.0%` | Year-over-year GMV growth. | `DIVIDE ( [GMV] - [GMV PY], [GMV PY] )` |
| **GMV YTD** | `R$ #,0` | GMV year to date. | `TOTALYTD ( [GMV], dim_date[date] )` |
| **GMV Rolling 3M** | `R$ #,0` | GMV over the last 3 months up to the selected date. | `CALCULATE ( [GMV], DATESINPERIOD ( dim_date[date], MAX ( dim_date[date] ), -3, MONTH ) )` |
| **Valid Orders PY** | `#,0` | Valid orders in the same period last year. | `CALCULATE ( [Valid Orders], SAMEPERIODLASTYEAR ( dim_date[date] ) )` |
| **Valid Orders YoY %** | `+0.0%;-0.0%;0.0%` | Year-over-year order growth. | `DIVIDE ( [Valid Orders] - [Valid Orders PY], [Valid Orders PY] )` |

## 03 Customers

| Measure | Format | What it means | DAX |
|---|---|---|---|
| **Active Customers** | `#,0` | Distinct customers with a valid order in the period. | `CALCULATE ( DISTINCTCOUNT ( fact_orders[customer_sk] ), fact_orders[is_valid_order] = TRUE () )` |
| **New Customers** | `#,0` | Customers whose first valid order falls in the period. | `CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_first_purchase] = TRUE () )` |
| **Returning Customers** | `#,0` | Customers in the period who had bought before. | `CALCULATE ( DISTINCTCOUNT ( fact_orders[customer_sk] ), fact_orders[is_repeat_purchase] = TRUE () )` |
| **Returning Customer %** | `0.0%` | Returning customers as a share of active customers. | `DIVIDE ( [Returning Customers], [Active Customers] )` |
| **Repeat Customer Rate % (Lifetime)** | `0.00%` | Customers with 2+ valid orders over the whole history. | `DIVIDE ( CALCULATE ( COUNTROWS ( dim_customer ), dim_customer[customer_type] = "Repeat" ), CALCULATE ( COUNTROWS ( dim_customer ), dim_customer[valid_orders] > 0 ) )` |
| **Customers (Items)** | `#,0` | Distinct customers from the item table (responds to product/seller filters). | `CALCULATE ( DISTINCTCOUNT ( fact_order_items[customer_sk] ), fact_order_items[is_valid_order] = TRUE () )` |
| **GMV per Customer** | `R$ #,0.00` | GMV divided by distinct customers. | `DIVIDE ( [GMV], [Customers (Items)] )` |
| **Customers 1+ Orders** | `#,0` | Customers with at least one valid order in the period. | `COUNTROWS ( FILTER ( VALUES ( fact_orders[customer_sk] ), CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_valid_order] = TRUE () ) >= 1 ) )` |
| **Customers 2+ Orders** | `#,0` | Customers with two or more valid orders in the period. | `COUNTROWS ( FILTER ( VALUES ( fact_orders[customer_sk] ), CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_valid_order] = TRUE () ) >= 2 ) )` |
| **Customers 3+ Orders** | `#,0` | Customers with three or more valid orders in the period. | `COUNTROWS ( FILTER ( VALUES ( fact_orders[customer_sk] ), CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_valid_order] = TRUE () ) >= 3 ) )` |

## 04 Operations

| Measure | Format | What it means | DAX |
|---|---|---|---|
| **Delivered Orders** | `#,0` | Orders with status delivered. | `CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_delivered] = TRUE () )` |
| **On-Time Orders** | `#,0` | Delivered on or before the promised date. | `CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_on_time] = TRUE () )` |
| **Late Orders** | `#,0` | Delivered after the promised date. | `CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_late] = TRUE () )` |
| **On-Time Delivery %** | `0.0%` | On-time orders / delivered orders with a delivery date. | `DIVIDE ( [On-Time Orders], [On-Time Orders] + [Late Orders] )` |
| **Avg Delivery Days** | `0.0` | Average days from purchase to delivery. | `AVERAGE ( fact_orders[delivery_days] )` |
| **Avg Promised Days** | `0.0` | Average days between purchase and the promised delivery date. | `AVERAGE ( fact_orders[promised_days] )` |
| **Avg Days Late** | `0.0` | For late orders: average days after the promised date. | `CALCULATE ( AVERAGE ( fact_orders[delay_days] ), fact_orders[is_late] = TRUE () )` |
| **Avg Approval Hours** | `0.0` | Hours from purchase to payment approval. | `AVERAGE ( fact_orders[approval_hours] )` |
| **Avg Handling Days** | `0.0` | Days from approval to hand-over to the carrier. | `AVERAGE ( fact_orders[handling_days] )` |
| **Avg Transit Days** | `0.0` | Days from carrier pickup to delivery. | `AVERAGE ( fact_orders[transit_days] )` |
| **Cancelled Orders** | `#,0` | Orders cancelled or unavailable. | `CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_cancelled] = TRUE () )` |
| **Cancellation %** | `0.00%` | Cancelled or unavailable orders / all orders. | `DIVIDE ( [Cancelled Orders], [Total Orders] )` |
| **Seller Dispatch SLA %** | `0.0%` | Items handed to the carrier before the seller's shipping limit. | `DIVIDE ( CALCULATE ( COUNTROWS ( fact_order_items ), fact_order_items[is_dispatched_on_time] = TRUE () ), CALCULATE ( COUNTROWS ( fact_order_items ), NOT ISBLANK ( fact_order_items[is_dispatched_on_time] ) ) )` |
| **On-Time % (Items)** | `0.0%` | On-time rate at item level - use with seller, product or distance. | `DIVIDE ( CALCULATE ( COUNTROWS ( fact_order_items ), fact_order_items[is_on_time] = TRUE () ), CALCULATE ( COUNTROWS ( fact_order_items ), NOT ISBLANK ( fact_order_items[is_on_time] ) ) )` |
| **Avg Delivery Days (Items)** | `0.0` | Delivery days at item level - use with seller, product or distance. | `AVERAGE ( fact_order_items[delivery_days] )` |
| **Avg Distance km** | `#,0` | Average customer-to-seller distance. | `AVERAGE ( fact_order_items[distance_km] )` |
| **Delivered Orders (by Delivery Date)** | `#,0` | Delivered orders counted on the delivery date (inactive relationship). | `CALCULATE ( [Delivered Orders], USERELATIONSHIP ( fact_orders[delivered_date_key], dim_date[date_key] ) )` |

## 05 Satisfaction

| Measure | Format | What it means | DAX |
|---|---|---|---|
| **Reviews** | `#,0` | Orders with a customer review. | `CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[has_review] = TRUE () )` |
| **Avg Review Score** | `0.00` | Average latest review score per order (1-5). | `AVERAGE ( fact_orders[review_score] )` |
| **Positive Review %** | `0.0%` | Reviews with 4-5 stars. | `DIVIDE ( CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_positive_review] = TRUE () ), [Reviews] )` |
| **Negative Review %** | `0.0%` | Reviews with 1-2 stars. | `DIVIDE ( CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_negative_review] = TRUE () ), [Reviews] )` |
| **Perfect Orders** | `#,0` | Delivered on time and rated 4-5 stars. | `CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[is_perfect_order] = TRUE () )` |
| **Perfect Order %** | `0.0%` | Perfect orders / delivered orders. | `DIVIDE ( [Perfect Orders], [Delivered Orders] )` |
| **Avg Review (On Time)** | `0.00` | Average review score of on-time orders. | `CALCULATE ( [Avg Review Score], fact_orders[is_on_time] = TRUE () )` |
| **Avg Review (Late)** | `0.00` | Average review score of late orders. | `CALCULATE ( [Avg Review Score], fact_orders[is_late] = TRUE () )` |
| **Review Gap (On Time vs Late)** | `0.00` | How many stars a late delivery costs. | `[Avg Review (On Time)] - [Avg Review (Late)]` |
| **Avg Review (Items)** | `0.00` | Item-weighted review score - use with seller or product. | `AVERAGE ( fact_order_items[review_score] )` |

## 06 Seller Acquisition

| Measure | Format | What it means | DAX |
|---|---|---|---|
| **MQLs** | `#,0` | Marketing qualified leads (by first-contact date). | `COUNTROWS ( fact_leads )` |
| **Deals Won** | `#,0` | Leads that became sellers. | `CALCULATE ( COUNTROWS ( fact_leads ), fact_leads[is_won] = TRUE () )` |
| **Lead Conversion %** | `0.0%` | Deals won / MQLs. | `DIVIDE ( [Deals Won], [MQLs] )` |
| **Activated Sellers** | `#,0` | Won sellers that made at least one sale. | `CALCULATE ( COUNTROWS ( fact_leads ), fact_leads[is_activated] = TRUE () )` |
| **Won to Active %** | `0.0%` | Activated sellers / deals won. | `DIVIDE ( [Activated Sellers], [Deals Won] )` |
| **Seller Activation % (Eligible)** | `0.0%` | Activation rate counting only deals won at least 30 days before the order data ends (fair comparison). | `DIVIDE ( CALCULATE ( COUNTROWS ( fact_leads ), fact_leads[is_activation_eligible] = TRUE (), fact_leads[is_activated] = TRUE () ), CALCULATE ( COUNTROWS ( fact_leads ), fact_leads[is_activation_eligible] = TRUE () ) )` |
| **MQL to Active %** | `0.0%` | End-to-end conversion: activated sellers / MQLs. | `DIVIDE ( [Activated Sellers], [MQLs] )` |
| **Avg Days to Close** | `0.0` | Days from first contact to won deal. | `AVERAGE ( fact_leads[days_to_close] )` |
| **Median Days to Close** | `0` | Median sales cycle (robust to outliers). | `MEDIAN ( fact_leads[days_to_close] )` |
| **Avg Days to First Sale** | `0.0` | Days from won deal to the seller's first sale. | `AVERAGE ( fact_leads[days_to_first_sale] )` |
| **GMV from Acquired Sellers** | `R$ #,0` | Lifetime GMV generated by sellers won through marketing. | `SUM ( fact_leads[seller_gmv] )` |
| **GMV per Won Deal** | `R$ #,0` | Value of a won deal. | `DIVIDE ( [GMV from Acquired Sellers], [Deals Won] )` |
| **Deals Won (by Won Date)** | `#,0` | Deals counted on the date they were won (inactive relationship). | `CALCULATE ( [Deals Won], USERELATIONSHIP ( fact_leads[won_date_key], dim_date[date_key] ) )` |
| **Avg Days to Close (by Won Date)** | `0.0` | Sales cycle of the deals won in the period. | `CALCULATE ( [Avg Days to Close], USERELATIONSHIP ( fact_leads[won_date_key], dim_date[date_key] ) )` |

## 07 Funnels

| Measure | Format | What it means | DAX |
|---|---|---|---|
| **Funnel Value** | `#,0` | Entities reaching the funnel stage on the axis (use with funnel_stage). | `VAR _funnel = SELECTEDVALUE ( funnel_stage[funnel_name] ) VAR _stage = SELECTEDVALUE ( funnel_stage[stage_order] ) RETURN SWITCH ( TRUE (), _funnel = "Seller Acquisition" && _stage = 1, [MQLs], _funnel = "Seller Acquisition" && _stage = 2, [Deals Won], _funnel = "Seller Acquisition" && _stage = 3, [Activated Sellers], _funnel = "Order Fulfilment" && _stage = 1, [Total Orders], _funnel = "Order Fulfilment" && _stage = 2, CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[reached_approved] = TRUE () ), _funnel = "Order Fulfilment" && _stage = 3, CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[reached_shipped] = TRUE () ), _funnel = "Order Fulfilment" && _stage = 4, CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[reached_delivered] = TRUE () ), _funnel = "Order Fulfilment" && _stage = 5, CALCULATE ( COUNTROWS ( fact_orders ), fact_orders[reached_on_time] = TRUE () ), _funnel = "Order Fulfilment" && _stage = 6, [Perfect Orders], _funnel = "Customer Retention" && _stage = 1, [Customers 1+ Orders], _funnel = "Customer Retention" && _stage = 2, [Customers 2+ Orders], _funnel = "Customer Retention" && _stage = 3, [Customers 3+ Orders] )` |
| **Funnel % of First Stage** | `0.0%` | Stage value / first stage of the same funnel. | `VAR _funnel = SELECTEDVALUE ( funnel_stage[funnel_name] ) VAR _first = CALCULATE ( [Funnel Value], REMOVEFILTERS ( funnel_stage ), funnel_stage[funnel_name] = _funnel, funnel_stage[stage_order] = 1 ) RETURN DIVIDE ( [Funnel Value], _first )` |
| **Funnel % of Previous Stage** | `0.0%` | Stage-to-stage conversion. | `VAR _funnel = SELECTEDVALUE ( funnel_stage[funnel_name] ) VAR _stage = SELECTEDVALUE ( funnel_stage[stage_order] ) VAR _previous = CALCULATE ( [Funnel Value], REMOVEFILTERS ( funnel_stage ), funnel_stage[funnel_name] = _funnel, funnel_stage[stage_order] = _stage - 1 ) RETURN IF ( _stage = 1, 1, DIVIDE ( [Funnel Value], _previous ) )` |
| **Funnel Drop-off** | `#,0` | Entities lost since the previous stage. | `VAR _funnel = SELECTEDVALUE ( funnel_stage[funnel_name] ) VAR _stage = SELECTEDVALUE ( funnel_stage[stage_order] ) VAR _previous = CALCULATE ( [Funnel Value], REMOVEFILTERS ( funnel_stage ), funnel_stage[funnel_name] = _funnel, funnel_stage[stage_order] = _stage - 1 ) RETURN IF ( _stage > 1, _previous - [Funnel Value] )` |
| **Funnel Title** | `text` | Dynamic title for funnel visuals. | `"Funnel: " & SELECTEDVALUE ( funnel_stage[funnel_name], "select one funnel" )` |

## 08 KPI Table

| Measure | Format | What it means | DAX |
|---|---|---|---|
| **KPI Actual** | `dynamic (per KPI)` | Actual value of the KPI for the latest month in the current filter. | `VAR _month = MAX ( kpi_monthly[month_start_date] ) RETURN IF ( HASONEVALUE ( kpi_definitions[kpi_id] ), CALCULATE ( SUM ( kpi_monthly[actual_value] ), kpi_monthly[month_start_date] = _month ) )` |
| **KPI Target** | `dynamic (per KPI)` | Target for the KPI (fixed benchmark or run rate). | `VAR _month = MAX ( kpi_monthly[month_start_date] ) RETURN IF ( HASONEVALUE ( kpi_definitions[kpi_id] ), CALCULATE ( SUM ( kpi_monthly[target_value] ), kpi_monthly[month_start_date] = _month ) )` |
| **KPI Prior Month** | `dynamic (per KPI)` | Value in the previous month. | `VAR _month = MAX ( kpi_monthly[month_start_date] ) RETURN IF ( HASONEVALUE ( kpi_definitions[kpi_id] ), CALCULATE ( SUM ( kpi_monthly[prior_month_value] ), kpi_monthly[month_start_date] = _month ) )` |
| **KPI Prior Year** | `dynamic (per KPI)` | Value in the same month last year. | `VAR _month = MAX ( kpi_monthly[month_start_date] ) RETURN IF ( HASONEVALUE ( kpi_definitions[kpi_id] ), CALCULATE ( SUM ( kpi_monthly[prior_year_value] ), kpi_monthly[month_start_date] = _month ) )` |
| **KPI Variance %** | `+0.0%;-0.0%;0.0%` | (Actual - Target) / Target. | `VAR _month = MAX ( kpi_monthly[month_start_date] ) RETURN IF ( HASONEVALUE ( kpi_definitions[kpi_id] ), CALCULATE ( SUM ( kpi_monthly[variance_to_target_pct] ), kpi_monthly[month_start_date] = _month ) )` |
| **KPI MoM %** | `+0.0%;-0.0%;0.0%` | Change vs previous month. | `VAR _month = MAX ( kpi_monthly[month_start_date] ) RETURN IF ( HASONEVALUE ( kpi_definitions[kpi_id] ), CALCULATE ( SUM ( kpi_monthly[mom_change_pct] ), kpi_monthly[month_start_date] = _month ) )` |
| **KPI YoY %** | `+0.0%;-0.0%;0.0%` | Change vs same month last year. | `VAR _month = MAX ( kpi_monthly[month_start_date] ) RETURN IF ( HASONEVALUE ( kpi_definitions[kpi_id] ), CALCULATE ( SUM ( kpi_monthly[yoy_change_pct] ), kpi_monthly[month_start_date] = _month ) )` |
| **KPI Status** | `text` | On Track / At Risk / Off Track / No Target. | `VAR _month = MAX ( kpi_monthly[month_start_date] ) RETURN IF ( HASONEVALUE ( kpi_definitions[kpi_id] ), CALCULATE ( MAX ( kpi_monthly[status] ), kpi_monthly[month_start_date] = _month ) )` |
| **KPI Status Color** | `text` | Hex colour for conditional formatting (Format > Font color > Field value). | `VAR _month = MAX ( kpi_monthly[month_start_date] ) RETURN IF ( HASONEVALUE ( kpi_definitions[kpi_id] ), CALCULATE ( MAX ( kpi_monthly[status_color] ), kpi_monthly[month_start_date] = _month ) )` |
| **KPI Trend** | `text` | Improving / Worsening vs previous month (respects KPI direction). | `VAR _month = MAX ( kpi_monthly[month_start_date] ) RETURN IF ( HASONEVALUE ( kpi_definitions[kpi_id] ), CALCULATE ( MAX ( kpi_monthly[trend] ), kpi_monthly[month_start_date] = _month ) )` |
| **KPI Status Icon** | `text` | A dot coloured with [KPI Status Color]. | `IF ( NOT ISBLANK ( [KPI Status] ), UNICHAR ( 9679 ) )` |
| **KPI As Of** | `text` | Month the KPI values refer to. | `IF ( HASONEVALUE ( kpi_definitions[kpi_id] ), FORMAT ( MAX ( kpi_monthly[month_start_date] ), "MMM yyyy" ) )` |
| **KPIs On Track** | `#,0` | Number of KPIs on track in the latest month of the selection. | `COUNTROWS ( FILTER ( VALUES ( kpi_definitions[kpi_id] ), [KPI Status] = "On Track" ) )` |
| **KPIs At Risk** | `#,0` | Number of KPIs at risk in the latest month of the selection. | `COUNTROWS ( FILTER ( VALUES ( kpi_definitions[kpi_id] ), [KPI Status] = "At Risk" ) )` |
| **KPIs Off Track** | `#,0` | Number of KPIs off track in the latest month of the selection. | `COUNTROWS ( FILTER ( VALUES ( kpi_definitions[kpi_id] ), [KPI Status] = "Off Track" ) )` |

## 09 Data Quality

| Measure | Format | What it means | DAX |
|---|---|---|---|
| **DQ Rules Evaluated** | `#,0` | Rules run in the latest Silver load. | `COUNTROWS ( dq_scorecard )` |
| **DQ Rules Passed** | `#,0` | Rules with no failing rows. | `CALCULATE ( COUNTROWS ( dq_scorecard ), dq_scorecard[status] = "PASS" )` |
| **DQ Rules Warned** | `#,0` | Warn rules with flagged rows. | `CALCULATE ( COUNTROWS ( dq_scorecard ), dq_scorecard[status] = "WARN" )` |
| **DQ Rules Failed** | `#,0` | Error rules that quarantined rows. | `CALCULATE ( COUNTROWS ( dq_scorecard ), dq_scorecard[status] = "FAIL" )` |
| **DQ Rule Pass %** | `0.0%` | Share of rules that passed. | `DIVIDE ( [DQ Rules Passed], [DQ Rules Evaluated] )` |
| **DQ Flagged Rows** | `#,0` | Rows flagged by warn rules or quarantined by error rules. | `SUM ( dq_scorecard[failed_rows] )` |
| **DQ Row Pass %** | `0.000%` | Share of row checks that passed. | `1 - DIVIDE ( SUM ( dq_scorecard[failed_rows] ), SUM ( dq_scorecard[total_rows] ) )` |

## 10 Cohorts

| Measure | Format | What it means | DAX |
|---|---|---|---|
| **Cohort Retention %** | `0.00%` | Active customers / cohort size (use cohort_label x months_since_first). | `DIVIDE ( SUM ( customer_cohorts[active_customers] ), SUM ( customer_cohorts[cohort_size] ) )` |
| **Cohort Size** | `#,0` | Customers whose first purchase was in the cohort month. | `CALCULATE ( SUM ( customer_cohorts[cohort_size] ), customer_cohorts[months_since_first] = 0 )` |

## 11 Labels

| Measure | Format | What it means | DAX |
|---|---|---|---|
| **Selected Period** | `text` | Text for report subtitles. | `"Period: " & FORMAT ( MIN ( dim_date[date] ), "MMM yyyy" ) & " - " & FORMAT ( MAX ( dim_date[date] ), "MMM yyyy" )` |
