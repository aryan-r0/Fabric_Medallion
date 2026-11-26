# 8 · Submission, presentation and Q&A preparation

## 8.1 Final checklist

**Fabric workspace `Olist-Medallion`**
- [ ] `LH_Bronze`: `Files/landing/olist` (11 CSVs) · `olist` schema (11 tables) · `audit.ingestion_log`
- [ ] `LH_Silver`: `olist` schema (11 tables) · `dq.dq_results` · `dq.quarantine`
- [ ] `LH_Gold`: `model` schema (10 tables) · `kpi` schema (5 tables)
- [ ] 4 notebooks, each with the correct default lakehouse, and a successful run
- [ ] `PL_Olist_Medallion` pipeline with a successful run and a schedule
- [ ] `SM_Olist` semantic model: 16 relationships, marked date table, 104 measures in folders, technical columns hidden
- [ ] `RPT_Olist_Analytics` report (8 pages) and `DB_Olist_Executive` dashboard

**Screenshots** (one folder, numbered): workspace items · raw files · notebook outputs (01 PASS table, 02 `[DQ]` lines,
03 integrity checks, 04 KPI table) · Tables panes of the 3 lakehouses · pipeline canvas + successful run · lineage view ·
model diagram · measures folders · DAX verification query · every report page · dashboard.

**Write-up (2–4 pages)**: dataset choice (docs/01), architecture (docs/00), data-quality findings (docs/01 + 03),
model design decisions (docs/04 + 06), KPI definitions (kpi_catalog), insights (below), limitations (docs/01).

## 8.2 Suggested presentation (12 slides, 10–12 minutes)

| # | Slide | Content |
|---|---|---|
| 1 | Title | Olist Marketplace Analytics: Medallion Lakehouse on Microsoft Fabric + Power BI |
| 2 | Business problem | A marketplace needs to grow revenue, keep its delivery promise and recruit sellers who actually sell |
| 3 | Dataset | Olist: 11 linked tables, 1.56 M rows, real anonymised data; why it beat 3 alternatives (scorecard) |
| 4 | Architecture | the Mermaid diagram / lineage view: Bronze → Silver → Gold → Direct Lake → report → dashboard |
| 5 | Bronze | raw-as-received, schema contract, audit columns, `multiLine` lesson (104,162 vs 99,224 rows) |
| 6 | Silver | 75 DQ rules, examples of messy values fixed, quarantine demo, merge vs overwrite |
| 7 | Gold | star schema diagram, conformed `dim_seller`, why `customer_unique_id`, strict funnel flags |
| 8 | KPI table | 18 KPIs, target rules, RAG status, screenshot of the scorecard page |
| 9 | Conversion reports | the 3 funnels with their headline conversion numbers |
| 10 | Insights | 4–5 findings with numbers (below) |
| 11 | Orchestration and operations | pipeline, schedule, failure alert, refresh of the Direct Lake model |
| 12 | Limitations and next steps | no cost/spend data, censoring, incremental loads, RLS, deployment pipelines |

## 8.3 Insights from the data (verified numbers)

1. **Late deliveries destroy satisfaction.** On-time orders average **4.29★**, late orders **2.27★**. With 6,534 late
   orders, logistics is the biggest driver of negative reviews.
2. **Distance and region drive lateness.** On-time falls from **95.5%** under 100 km to **88.2%** above 2,000 km, and
   delivery time from **6.5 to 21.1 days**. The **North (22.6 days)** and **Northeast (19.9 days, 87.5% on time)**
   are served worst, while the **Southeast generates 64.6% of GMV**.
3. **Retention is the strategic gap.** Only **3.0%** of customers ever buy a second time, and month-1 cohort retention
   is **0.45%**. Growth depends almost entirely on new customers.
4. **Seller acquisition converts 1 in 10, and half of the won sellers never sell.** 8,000 MQLs → 842 deals
   (**10.5%**) → 379 active sellers. Even among deals with enough history, only **49.6%** activate. Paid search
   (12.3%) and organic search (11.8%) convert best; email (3.0%) and "other" (2.7%) worst.
5. **Black Friday 2017 was a stress test.** **1,176 orders on 24 Nov 2017** (about 5× a normal day). November 2017 and
   Feb–Mar 2018 show the lowest on-time rates (87.6%, 85.9%, 81.0%), which shows operations did not scale with peaks.
6. **Revenue mix:** GMV **R$ 15.7 M**, AOV **R$ 160**, freight is **14.2%** of GMV, and **78.5%** of payment value is by credit card (often in instalments).
   Top categories: Health & Beauty, Watches & Gifts, Bed Bath & Table.

## 8.4 Five-minute live demo script

1. Workspace → **lineage view** (30 s): "this is the whole flow."
2. Bronze → open `audit.ingestion_log` in the SQL endpoint (30 s).
3. Silver → `dq.dq_results`, and explain one rule plus the quarantine (60 s).
4. Gold → model diagram in the semantic model (45 s).
5. Report → KPI scorecard: change the month slicer, statuses change colour (45 s).
6. Report → Seller-acquisition funnel: click *Paid Search*, and the funnel and trend cross-filter (45 s).
7. Dashboard → click a tile to drill to the report page (15 s).
8. Pipeline → last successful run (15 s).

## 8.5 Questions you may be asked

**Why three lakehouses instead of one?**
Each layer has a different contract and a different audience: Bronze is immutable raw data, Silver is clean and
reusable, Gold is shaped for a business question. Separate lakehouses give clear lineage, separate permissions
(analysts only get Gold) and match Microsoft's recommended Fabric pattern. In production each layer would even get its own workspace.

**Why keep Bronze as text?**
So that nothing is lost or silently converted, for example zip `01037` becoming `1037`. Type conversion happens once,
in Silver, with `try_cast`, and every value that fails conversion is counted.

**What happens with bad data?**
Error rules (broken keys, impossible values) quarantine the row with the rule name. Warn rules keep the row but flag
it, for example 1,359 orders where pickup is before approval. Results are stored per run in `dq.dq_results`.

**Why Direct Lake instead of Import?**
No duplicated copy and no scheduled import refresh, yet VertiPaq speed. The cost is no regular calculated columns, so
every derived column is built in Gold, which is the better practice anyway.

**Why surrogate keys with `xxhash64`?**
They are deterministic: the same natural key gives the same key on every rebuild, so there is no lookup table to
maintain. They are also integers, which compress and join faster than 32-character hex strings.

**How are targets defined?**
Rates use fixed benchmarks. Volumes use a run rate (the trailing 3-month average + 5%). Both are stored in
`kpi_definitions` and documented in the KPI catalogue, and can be changed in one place.

**Is the funnel correct if a timestamp is missing?**
The funnel flags are cumulative: a delivered order counts as shipped and approved even if a timestamp is missing.
Every stage is therefore a subset of the previous one, and conversion can never exceed 100%.

**How would you make it incremental?**
Land daily files in dated folders, run Bronze with `WRITE_MODE=append`, Silver with `LOAD_MODE=merge` (already
implemented and tested), and Gold facts with merge on their keys. Direct Lake keeps working with incremental framing.

**How would you secure it?**
Workspace roles (Viewer for consumers), Gold-only access, row-level security in the semantic model (for example by
`dim_customer[region]`), and OneLake security on the lakehouse schemas.

## 8.6 Troubleshooting summary

| Problem | Fix |
|---|---|
| Notebook says the wrong default lakehouse | attach and pin the lakehouse named in the error ([02 §2.8](02_fabric_setup_and_bronze.md#28-attach-the-default-lakehouse-to-each-notebook)) |
| `TABLE_OR_VIEW_NOT_FOUND LH_Bronze.olist.orders` | run the previous notebook first, and check the lakehouse names match the parameters |
| `CREATE SCHEMA` fails | the lakehouse was created without schemas: recreate it with the checkbox ticked |
| Semantic model: "can't access the source Delta table" | refresh the lakehouse Tables pane, then retry. All tables are written with `saveAsTable`, so they are registered |
| TMDL Apply error on relationships | delete any automatically created relationships first; table names must match the Gold table names exactly |
| KPI matrix shows the same value in every row | make sure `kpi_monthly[kpi_id]` → `kpi_definitions[kpi_id]` exists and rows use `kpi_definitions[kpi_name]` |
| Funnel stages are in the wrong order | set *Sort by column*: `funnel_stage[stage_name]` by `stage_order` |
| Time-intelligence measures return blank | mark `dim_date` as a date table (column `date`) |
| Map visual is blank | your tenant may disable map visuals: use a bar chart by `state_name` instead |
| Trial capacity is slow or throttled | run notebooks one at a time and close idle Spark sessions (stop session) |
