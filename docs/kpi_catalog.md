# KPI catalogue

These 18 KPIs are stored in `LH_Gold.kpi.kpi_definitions`. Their monthly values, targets and status are in
`LH_Gold.kpi.kpi_monthly`. Each KPI also has a DAX measure with the same logic (column **DAX measure**), so it can be
sliced by any dimension in Power BI.

**Valid order** = an order whose status is not `canceled` or `unavailable`.
**Run-rate target** = average of the previous 3 months × 1.05.

| # | KPI | Category | Definition | Formula | Unit | Better | Target | At-risk band | DAX measure |
|---|---|---|---|---|---|---|---|---|---|
| 1 | **GMV** | Sales | Gross merchandise value of valid orders (item price + freight) | Σ item_value, valid orders | R$ | ↑ | run rate | 5% | `[GMV]` |
| 2 | **Valid Orders** | Sales | Orders not cancelled/unavailable | count of orders, valid | count | ↑ | run rate | 5% | `[Valid Orders]` |
| 3 | **Average Order Value** | Sales | GMV per valid order with items | GMV / orders with items | R$ | ↑ | R$ 160 | 5% | `[AOV]` |
| 4 | **Freight % of GMV** | Sales | Share of order value spent on freight | Σ freight / Σ order value | % | ↓ | 15% | 5% | `[Freight % of GMV]` |
| 5 | **Active Customers** | Customers | Distinct customers with a valid order in the month | distinct customer_sk | count | ↑ | run rate | 5% | `[Active Customers]` |
| 6 | **New Customers** | Customers | Customers whose first valid order is in the month | count of first purchases | count | ↑ | run rate | 5% | `[New Customers]` |
| 7 | **Returning Customer %** | Customers | Share of the month's customers who bought before | returning / active customers | % | ↑ | 4% | 10% | `[Returning Customer %]` |
| 8 | **On-Time Delivery %** | Operations | Delivered on or before the promised date | on-time / delivered (with date) | % | ↑ | 93% | 3% | `[On-Time Delivery %]` |
| 9 | **Avg Delivery Days** | Operations | Purchase → delivery, delivered orders | average delivery_days | days | ↓ | 12 | 10% | `[Avg Delivery Days]` |
| 10 | **Cancellation %** | Operations | Cancelled or unavailable orders | cancelled / all orders | % | ↓ | 1% | 25% | `[Cancellation %]` |
| 11 | **Seller Dispatch SLA %** | Operations | Items handed to the carrier before the seller's shipping limit | on-time dispatch / dispatched items | % | ↑ | 92% | 3% | `[Seller Dispatch SLA %]` |
| 12 | **Avg Review Score** | Satisfaction | Latest review score per order (1–5) | average review_score | score | ↑ | 4.10 | 2.5% | `[Avg Review Score]` |
| 13 | **Positive Review %** | Satisfaction | Reviews with 4–5 stars | 4–5★ / reviews | % | ↑ | 78% | 3% | `[Positive Review %]` |
| 14 | **Perfect Order %** | Satisfaction | Delivered on time **and** rated 4–5★ | perfect / delivered | % | ↑ | 75% | 5% | `[Perfect Order %]` |
| 15 | **Marketing Qualified Leads** | Marketing | Leads that requested contact (first-contact month) | count of MQLs | count | ↑ | run rate | 5% | `[MQLs]` |
| 16 | **Lead Conversion %** | Marketing | Share of the month's MQL cohort that became a won deal | won / MQLs, by first-contact month | % | ↑ | 12% | 15% | `[Lead Conversion %]` |
| 17 | **Deals Won** | Marketing | Sellers signed (won month) | count of won deals | count | ↑ | run rate | 5% | `[Deals Won (by Won Date)]` |
| 18 | **Avg Days to Close** | Marketing | First contact → won deal (won month) | average days_to_close | days | ↓ | 45 | 15% | `[Avg Days to Close (by Won Date)]` |

## Why these KPIs?

* **Sales (1–4):** the size and quality of revenue. GMV is what a marketplace is valued on, and AOV and freight share explain it.
* **Customers (5–7):** growth versus loyalty. Olist's 3% repeat rate is the biggest strategic finding.
* **Operations (8–11):** the delivery promise. Dispatch SLA makes *sellers* accountable, while on-time % reflects the whole chain.
* **Satisfaction (12–14):** the outcome customers feel. *Perfect Order %* joins logistics and satisfaction in one number.
* **Marketing (15–18):** the seller-acquisition engine that grows the marketplace's assortment.

## Supporting measures (not in the monthly table, used in reports)

`[Seller Activation % (Eligible)]`, `[Won to Active %]`, `[MQL to Active %]`, `[Avg Days to First Sale]`,
`[GMV from Acquired Sellers]`, `[GMV per Won Deal]`, `[Repeat Customer Rate % (Lifetime)]`, `[Avg Review (On Time)]`,
`[Avg Review (Late)]`, `[Review Gap (On Time vs Late)]`, `[Credit Card Share %]`, `[Avg Installments (Credit Card)]`,
`[Avg Distance km]`, the `[GMV PY]` / `[GMV YoY %]` / `[GMV YTD]` time-intelligence family, and the funnel
measures. The full list with DAX is in [`powerbi/measures_reference.md`](../powerbi/measures_reference.md).

## How to change a target
Edit the `KPIS` list in notebook `04_gold_kpis_and_funnels` (column `fixed_target` or `tolerance_pct`), then run
the notebook (or the pipeline) again. The Power BI KPI table updates automatically through Direct Lake.
