# 7 · Reports, conversion reports and the dashboard

> **Time:** 1–2 days · **Items:** report `RPT_Olist_Analytics` (8 pages) and dashboard `DB_Olist_Executive`

## 7.1 Create the report

Either:
* **Browser:** open `SM_Olist` → **Create report → Start from scratch** (or **New report** from web modeling), or
* **Power BI Desktop:** **OneLake catalog → SM_Olist → Connect**. This builds a *live-connected* report; use
  **Publish** to save it to `Olist-Medallion`.

Then: **View → Themes → Browse for themes** → `powerbi/theme_medallion.json`. Canvas: 16:9 (1280 × 720).

### Layout pattern used on every page
```
┌──────────────────────────────────────────────────────────────────────┐
│ Title (insight-style)                         [Selected Period]       │  ← text box + card with [Selected Period]
├───────────┬──────────────────────────────────────────────────────────┤
│ Slicers   │  KPI cards row (4–6 cards)                                │
│ (year,    ├──────────────────────────────────────────────────────────┤
│  region,  │  Main visual (trend / funnel)     │  Breakdown visual      │
│  category)├───────────────────────────────────┼────────────────────────┤
│           │  Detail visual                    │  Detail visual          │
└───────────┴───────────────────────────────────┴────────────────────────┘
```
* **View → Sync slicers**: sync the Year / Region / Category slicers across pages.
* Write titles that state the finding, e.g. *"Late deliveries cut review scores almost in half"* rather than *"Review by delay"*.
* Turn on **tooltips** with the *% of previous stage* measure on every funnel.

## 7.2 Page by page

Field names are written as `table[column]`; measures as `[Measure]`.

### Page 1 — Executive Overview *(the dashboard page)*
| Visual | Fields |
|---|---|
| Slicers | `dim_date[year]`, `dim_customer[region]`, `dim_product[category_group]` |
| 6 cards | `[GMV]` (reference label: `[GMV YoY %]`), `[Valid Orders]`, `[AOV]`, `[Active Customers]`, `[On-Time Delivery %]`, `[Avg Review Score]` |
| Line and clustered column chart | X `dim_date[month_start_date]` (continuous) · columns `[GMV]` · line `[Valid Orders]` |
| Map (or bar chart if maps are disabled in your tenant) | Location `dim_customer[state_geo]` · bubble size `[GMV]` · tooltip `[On-Time Delivery %]` |
| Bar chart | Y `dim_product[category_group]` · X `[GMV]` |
| Donut | Legend `fact_payments[payment_type]` · values `[Payment Value]` |
| 3 small cards | `[KPIs On Track]`, `[KPIs At Risk]`, `[KPIs Off Track]` (colour green / amber / red) |

### Page 2 — KPI Scorecard *(the KPI table)*
| Visual | Fields |
|---|---|
| Slicer (single select, dropdown) | `dim_date[month_label]`, default **Aug 2018**. Leave it empty to show each KPI's latest month |
| Slicer (buttons) | `kpi_definitions[category]` |
| **Matrix** | Rows `kpi_definitions[category]` → `kpi_definitions[kpi_name]` · Values `[KPI Status Icon]`, `[KPI Actual]`, `[KPI Target]`, `[KPI Variance %]`, `[KPI MoM %]`, `[KPI YoY %]`, `[KPI Trend]`, `[KPI As Of]` |
| Conditional formatting | `[KPI Status Icon]` → **Font colour → Format style: Field value → `[KPI Status Color]`**. `[KPI Variance %]` → background by the same field |
| Line chart (KPI trend) | X `dim_date[month_start_date]` · Y `[KPI Actual]`, `[KPI Target]` · single-select slicer on `kpi_definitions[kpi_name]` |
| Table (definition) | `kpi_definitions[kpi_name]`, `[description]`, `[formula]`, `[target_rule]` |

> `[KPI Actual]` and `[KPI Target]` use **dynamic format strings**, so each row shows its own unit (R$, %, days, score)
> in one column.

### Page 3 — Sales Performance
| Visual | Fields |
|---|---|
| Cards | `[GMV]`, `[Product Revenue]`, `[Freight % of GMV]`, `[Items per Order]`, `[Avg Item Price]` |
| Line chart | X `dim_date[month_start_date]` · Y `[GMV]`, `[GMV Rolling 3M]` (add an annotation at **Nov 2017: Black Friday**) |
| Bar chart (Top N = 10) | Y `dim_product[category]` · X `[GMV]` |
| Matrix | Rows `dim_product[category_group]` → `[category]` · Values `[GMV]`, `[Orders (Items)]`, `[AOV]`, `[On-Time % (Items)]`, `[Avg Review (Items)]` |
| Column chart | X `fact_payments[installment_band]` · Y `[Payment Value]` |
| Column chart | X `dim_date[day_name]` · Y `[Valid Orders]` (weekday pattern) |

### Page 4 — Customers & Retention *(conversion report #3)*
| Visual | Fields |
|---|---|
| Cards | `[Active Customers]`, `[New Customers]`, `[Returning Customer %]`, `[Repeat Customer Rate % (Lifetime)]`, `[GMV per Customer]` |
| **Funnel** | Category `funnel_stage[stage_name]` · Values `[Funnel Value]` · visual filter `funnel_stage[funnel_name] = Customer Retention` · tooltip `[Funnel % of Previous Stage]` |
| **Cohort matrix (heatmap)** | Rows `customer_cohorts[cohort_label]` · Columns `customer_cohorts[months_since_first]` · Values `[Cohort Retention %]` · background colour scale white → dark blue · turn off row totals |
| Line chart | X `dim_date[month_start_date]` · Y `[New Customers]`, `[Returning Customers]` |
| Bar chart | Y `dim_customer[region]` · X `[Active Customers]` |

### Page 5 — Conversion: Seller Acquisition *(conversion report #1)*
| Visual | Fields |
|---|---|
| Cards | `[MQLs]`, `[Deals Won]`, `[Lead Conversion %]`, `[Activated Sellers]`, `[Seller Activation % (Eligible)]`, `[Median Days to Close]`, `[GMV from Acquired Sellers]` |
| **Funnel** | Category `funnel_stage[stage_name]` · Values `[Funnel Value]` · filter `funnel_name = Seller Acquisition` · tooltips `[Funnel % of Previous Stage]`, `[Funnel % of First Stage]` |
| Bar chart (sorted) | Y `fact_leads[origin]` · X `[Lead Conversion %]` · tooltip `[MQLs]`, `[Deals Won]` |
| Line and column chart | X `dim_date[month_start_date]` · columns `[MQLs]` · line `[Lead Conversion %]` |
| Bar chart | Y `fact_leads[business_segment]` (Top 10 by `[Deals Won]`, exclude "Not Won") · X `[Deals Won]` · tooltip `[GMV per Won Deal]` |
| Table | `fact_leads[sdr_id]` · `[Deals Won]`, `[Avg Days to Close]`, `[Activated Sellers]` |
| Scatter | Details `fact_leads[landing_page_id]` · X `[MQLs]` · Y `[Lead Conversion %]` · size `[Deals Won]` |
| Text box | *Data note: closed deals were recorded from Dec 2017. Earlier lead cohorts are under-counted.* |

### Page 6 — Conversion: Order Fulfilment *(conversion report #2)*
| Visual | Fields |
|---|---|
| **Funnel** | Category `funnel_stage[stage_name]` · Values `[Funnel Value]` · filter `funnel_name = Order Fulfilment` · tooltips `[Funnel % of Previous Stage]`, `[Funnel Drop-off]` |
| Cards | `[On-Time Delivery %]`, `[Avg Delivery Days]`, `[Seller Dispatch SLA %]`, `[Perfect Order %]`, `[Cancellation %]` |
| Clustered column | Values `[Avg Review (On Time)]`, `[Avg Review (Late)]`. Title: *"Late deliveries cut review scores almost in half"* |
| Bar chart | Y `fact_order_items[distance_band]` · X `[On-Time % (Items)]` · tooltip `[Avg Delivery Days (Items)]` |
| Line chart | X `dim_date[month_start_date]` · Y `[On-Time Delivery %]` · secondary `[Avg Delivery Days]` |
| Decomposition tree | Analyse `[Late Orders]` · explain by `dim_customer[region]`, `dim_customer[state]`, `dim_product[category_group]` |

### Page 7 — Sellers & Logistics
| Visual | Fields |
|---|---|
| Cards | `[Active Sellers]`, `[Seller Dispatch SLA %]`, `[Avg Distance km]` |
| Table (Top 20 by GMV) | `dim_seller[seller_id]`, `dim_seller[state]`, `[GMV]`, `[Orders (Items)]`, `[On-Time % (Items)]`, `[Seller Dispatch SLA %]`, `[Avg Review (Items)]` |
| Scatter | Details `dim_seller[seller_id]` · X `[Seller Dispatch SLA %]` · Y `[Avg Review (Items)]` · size `[GMV]` |
| Bar chart | Y `dim_seller[acquisition_channel]` · X `[GMV]` |
| Bar chart | Y `dim_customer[state]` · X `[Avg Delivery Days]` |

### Page 8 — Data Quality & Lineage
| Visual | Fields |
|---|---|
| Cards | `[DQ Rules Evaluated]`, `[DQ Rule Pass %]`, `[DQ Row Pass %]`, `[DQ Flagged Rows]` |
| Table | `dq_scorecard[table_name]`, `[rule_name]`, `[dimension]`, `[severity]`, `[status]`, `[failed_rows]`, `[pass_rate]`. Colour `status` (PASS green, WARN amber, FAIL red) |
| Bar chart | Y `dq_scorecard[table_name]` · X `[DQ Flagged Rows]` |
| Image | screenshot of the workspace lineage view (Bronze → Silver → Gold → model → report) |

### Optional extras that impress
* **Drill-through page "Category detail"**: drill-through field `dim_product[category]`, showing GMV trend, top sellers and the review distribution.
* **Bookmarks + buttons**: a "Story" mode stepping through the three funnels.
* **Report page tooltip**: a small page showing `[Avg Review Score]` and `[On-Time Delivery %]` when hovering a state on the map.
* **Mobile layout** for page 1 (**View → Mobile layout**).

## 7.3 Build the Power BI dashboard

Dashboards are a Power BI **service** feature (they are not available in Desktop).

1. Open the report in the service → **Edit**.
2. Hover a visual → **Pin visual** → **New dashboard** → name `DB_Olist_Executive` → **Pin**.
3. Pin the rest to **Existing dashboard → DB_Olist_Executive**:
   * the 6 KPI cards from page 1,
   * the GMV trend (page 1),
   * the KPI scorecard matrix (page 2), or pin the whole page with **… → Pin to a dashboard → Pin live**,
   * the seller-acquisition funnel (page 5) and the order-fulfilment funnel (page 6),
   * the "on time vs late review" column chart (page 6).
4. Open the dashboard: drag and resize tiles (KPI cards in the top row, funnels in the middle, trends at the bottom).
   **Edit → Dashboard settings**: set the theme. **… → Add a tile → Text box**: project title and a one-line summary.
5. *Optional:* on the `[On-Time Delivery %]` card tile → **… → Manage alerts** → alert when below 0.90.
6. *Optional:* **Edit → Mobile layout** for the phone view.
7. *Optional:* workspace → **Create app** to publish the report and dashboard as an app for "business users".

## Screenshots to capture
- [ ] Every report page
- [ ] KPI scorecard with coloured status icons
- [ ] The three funnels
- [ ] The dashboard (desktop and mobile layout)

**Next:** [08_submission_and_presentation.md](08_submission_and_presentation.md)
