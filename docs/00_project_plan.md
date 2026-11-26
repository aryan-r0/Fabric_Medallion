# 0 · Project plan

## Goal
Take a raw, multi-table dataset through a **Medallion architecture in Microsoft Fabric** (Bronze → Silver → Gold)
and deliver a **KPI table, a data model, conversion reports and dashboards in Power BI**.

## Architecture

```mermaid
flowchart LR
    subgraph SRC["Source (Kaggle)"]
        K1["Brazilian E-Commerce<br/>9 CSV files"]
        K2["Marketing Funnel<br/>2 CSV files"]
    end

    subgraph WS["Fabric workspace: Olist-Medallion"]
        direction LR
        subgraph B["LH_Bronze (raw)"]
            BF["Files/landing/olist/*.csv<br/>(as delivered)"]
            BT["Tables: olist.* (11)<br/>all text + audit columns<br/>audit.ingestion_log"]
        end
        subgraph S["LH_Silver (clean)"]
            ST["Tables: olist.* (11)<br/>typed, de-duplicated, conformed"]
            SQ["dq.dq_results<br/>dq.quarantine"]
        end
        subgraph G["LH_Gold (business)"]
            GM["model.*<br/>4 dimensions, 4 facts<br/>funnel_stage, measures"]
            GK["kpi.*<br/>kpi_definitions, kpi_monthly<br/>funnel_monthly, customer_cohorts<br/>dq_scorecard"]
        end
        P["Pipeline PL_Olist_Medallion<br/>(orchestration + schedule)"]
        SM["Semantic model SM_Olist<br/>(Direct Lake)"]
        R["Report RPT_Olist_Analytics<br/>8 pages"]
        D["Dashboard DB_Olist_Executive"]
    end

    K1 & K2 -->|upload| BF
    BF -->|"01 notebook"| BT
    BT -->|"02 notebook"| ST
    ST -->|"03 notebook"| GM
    GM -->|"04 notebook"| GK
    SQ --> GK
    GM & GK --> SM --> R -->|pin visuals| D
    P -. runs .-> BT & ST & GM & GK
    P -. refreshes .-> SM
```

| Layer | Lakehouse | Content | Rule of thumb |
|---|---|---|---|
| **Bronze** | `LH_Bronze` | raw files + raw Delta tables (all strings) + ingestion log | *never change data*, only add audit columns |
| **Silver** | `LH_Silver` | one clean table per entity, data-quality results, quarantine | *fix, standardise, validate, de-duplicate* |
| **Gold** | `LH_Gold` | star schema, KPI table, funnels, cohorts | *model for the business question* |

Microsoft recommends one lakehouse per layer. For production it even recommends one **workspace** per layer, for
governance. One workspace is fine for an assignment; mention the production option in your presentation.

## Phases and timeline (about 8 working days)

| Day | Phase | Output | Guide |
|---|---|---|---|
| 1 | Domain and dataset, data understanding | dataset decision, data dictionary, profiling findings | [01_dataset.md](01_dataset.md) |
| 1 | Fabric setup | trial, workspace, 3 lakehouses, raw files uploaded, notebooks imported | [02_fabric_setup_and_bronze.md](02_fabric_setup_and_bronze.md) |
| 2 | **Bronze** | 11 raw Delta tables + ingestion log | [02_fabric_setup_and_bronze.md](02_fabric_setup_and_bronze.md) |
| 2–3 | **Silver** | 11 clean tables, 75 DQ rules, quarantine | [03_silver_layer.md](03_silver_layer.md) |
| 3–4 | **Gold** | star schema + **KPI table** + funnels + cohorts | [04_gold_layer.md](04_gold_layer.md), [kpi_catalog.md](kpi_catalog.md) |
| 4 | Orchestration | pipeline running the 4 notebooks + model refresh, scheduled | [05_pipeline_orchestration.md](05_pipeline_orchestration.md) |
| 5 | **Data model** | Direct Lake semantic model, 16 relationships, 104 measures | [06_semantic_model.md](06_semantic_model.md) |
| 6–7 | **Reports, conversion reports, dashboard** | 8-page report + pinned dashboard | [07_reports_and_dashboards.md](07_reports_and_dashboards.md) |
| 8 | Documentation and presentation | screenshots, slides, demo | [08_submission_and_presentation.md](08_submission_and_presentation.md) |

## Deliverables checklist

- [ ] Workspace with 3 lakehouses (Bronze / Silver / Gold), 4 notebooks, 1 pipeline, 1 semantic model, 1 report, 1 dashboard
- [ ] Bronze: 11 raw tables + `audit.ingestion_log` (all row counts PASS)
- [ ] Silver: 11 clean tables + `dq.dq_results` (75 rules) + `dq.quarantine`
- [ ] Gold: `model` schema (dim_date, dim_customer, dim_seller, dim_product, fact_orders, fact_order_items, fact_payments, fact_leads, funnel_stage, measures)
- [ ] **KPI table**: `kpi.kpi_definitions` (18 KPIs) + `kpi.kpi_monthly` (actual vs target, MoM, YoY, RAG status)
- [ ] **Data model**: star schema with relationships, marked date table, measure table, display folders
- [ ] **Conversion reports**: seller-acquisition funnel, order-fulfilment funnel, customer-retention funnel + cohort matrix
- [ ] **Dashboards**: executive report page + Power BI dashboard with pinned tiles
- [ ] Pipeline with schedule and successful run history
- [ ] Lineage view screenshot (shows the end-to-end Medallion flow)
- [ ] Short write-up: dataset choice, DQ findings, model design, insights, limitations

## Naming conventions

| Item | Convention | Example |
|---|---|---|
| Workspace | `<Project>-<Purpose>` | `Olist-Medallion` |
| Lakehouse | `LH_<Layer>` | `LH_Bronze`, `LH_Silver`, `LH_Gold` |
| Schema | source system (Bronze/Silver), purpose (Gold) | `olist`, `audit`, `dq`, `model`, `kpi` |
| Notebook | `NN_<layer>_<action>` | `01_bronze_ingest_olist` |
| Pipeline | `PL_<Project>_<Purpose>` | `PL_Olist_Medallion` |
| Semantic model / report / dashboard | `SM_` / `RPT_` / `DB_` | `SM_Olist`, `RPT_Olist_Analytics`, `DB_Olist_Executive` |
| Gold tables | `dim_` / `fact_` prefixes, snake_case | `dim_customer`, `fact_orders` |
| Surrogate keys / date keys | `<entity>_sk` (BIGINT) / `<role>_date_key` (INT yyyymmdd) | `customer_sk`, `order_date_key` |
| Audit columns | leading underscore | `_ingested_at`, `_batch_id` |
| Data-quality flags | `dq_` prefix | `dq_carrier_before_approved` |

## Repository map

| Path | What it is |
|---|---|
| `notebooks/*.ipynb` | **import these into Fabric** |
| `notebooks/src/*.py` | readable source of the same notebooks (edit these, then run `tools/build_notebooks.py`) |
| `powerbi/01_relationships.tmdl` | all model relationships in one TMDL script |
| `powerbi/02_measures.tmdl` | all 104 DAX measures (folders, formats, descriptions) in one TMDL script |
| `powerbi/02_measures_dax_query_view.dax` | same measures for DAX query view |
| `powerbi/measures_reference.md` | readable list of every measure |
| `powerbi/theme_medallion.json` | report theme |
| `tests/run_local.py` | optional: runs the 4 notebooks on your laptop (PySpark + Delta) to prove they work |
| `tools/` | notebook builder, Power BI asset generator and validator, raw-data profiler |
