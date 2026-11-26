# Olist Marketplace Analytics: Medallion Lakehouse on Microsoft Fabric + Power BI

A raw, real-world e-commerce dataset (11 linked CSV files, 1.56 million rows) is taken through a **Bronze → Silver →
Gold Medallion architecture in Microsoft Fabric**. The result is a **KPI table**, a **star-schema data model**,
**conversion (funnel) reports** and **dashboards** in Power BI.

> **Assignment:** take a raw dataset through the Medallion architecture, starting by loading it into the Bronze
> layer with Fabric, and create a KPI table, data model, conversion reports and dashboards with Power BI.

## Start here: the walkthrough

Follow the guides in order. Each step lists the expected output and the screenshots to take.

| Step | Guide | You will build |
|---|---|---|
| 0 | [Project plan](docs/00_project_plan.md) | architecture, timeline, deliverables checklist, naming conventions |
| 1 | [Domain and dataset](docs/01_dataset.md) | why Olist, the data dictionary, profiling and data-quality findings |
| 2 | [Fabric setup + Bronze](docs/02_fabric_setup_and_bronze.md) | trial, workspace, 3 lakehouses, raw files, Bronze tables |
| 3 | [Silver](docs/03_silver_layer.md) | clean tables + 75 data-quality rules + quarantine |
| 4 | [Gold](docs/04_gold_layer.md) · [KPI catalogue](docs/kpi_catalog.md) | star schema, **KPI table**, 3 funnels, cohorts |
| 5 | [Pipeline](docs/05_pipeline_orchestration.md) | one scheduled pipeline for the whole flow |
| 6 | [Semantic model](docs/06_semantic_model.md) | Direct Lake **data model**: 16 relationships, 104 DAX measures |
| 7 | [Reports + dashboard](docs/07_reports_and_dashboards.md) | 8 report pages incl. **KPI scorecard** and **conversion reports**, a pinned **dashboard** |
| 8 | [Submission + presentation](docs/08_submission_and_presentation.md) | checklist, slides, insights, Q&A preparation |

## Architecture

```mermaid
flowchart LR
    K["Kaggle: Olist E-Commerce<br/>+ Marketing Funnel (11 CSV)"] -->|upload| B
    subgraph Fabric["Microsoft Fabric workspace"]
        B["LH_Bronze<br/>raw files + raw tables<br/>(text, audit columns)"] -->|02 cleanse + DQ| S["LH_Silver<br/>11 clean tables<br/>dq_results, quarantine"]
        S -->|03 model| G["LH_Gold<br/>star schema<br/>+ KPI table + funnels"]
        G --> M["SM_Olist<br/>Direct Lake semantic model"]
        M --> R["Report (8 pages)"] --> D["Dashboard"]
        P["Pipeline PL_Olist_Medallion"] -. orchestrates .-> B & S & G & M
    end
```

## The dataset

**[Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)** + its
companion **[Marketing Funnel by Olist](https://www.kaggle.com/datasets/olistbr/marketing-funnel-olist)** (Kaggle):
real, anonymised marketplace data. It has 99,441 orders (2016–2018) with items, payments, reviews, customers, sellers,
products and geolocation, plus 8,000 marketing leads and 842 closed deals that link to the sellers.

Why it fits the brief:
* **Raw:** mixed CSV quoting, multi-line review text, mojibake city names, typos in column names, untranslated
  categories, 1,359 orders shipped before they were approved…
* **Complete:** zero orphan keys across all transactional links.
* **Correlated:** sales, logistics, satisfaction, geography and marketing all link together.

Full comparison against three alternatives: [docs/01_dataset.md](docs/01_dataset.md).

## Results at a glance

| | |
|---|---|
| Bronze | 11 raw Delta tables, every row count matches the published counts, ingestion log |
| Silver | 11 clean tables · **75 data-quality rules** (50 pass, 25 warn) · quarantine for bad rows (tested) |
| Gold | 4 dimensions + 4 facts + funnel axis + measure table · **17 integrity checks** pass |
| KPI table | **18 KPIs × 20 months** with target, prior month, prior year, variance, RAG status |
| Conversion | Seller acquisition **8,000 → 842 → 379** · order fulfilment **99,441 → 73,932 perfect orders** · retention **94,990 → 2,888 → 236** |
| Data model | Direct Lake, 15 tables, 16 relationships, **104 DAX measures** in 11 folders (generated, validated) |
| Headline insight | late deliveries average **2.27★** vs **4.29★** on time; only **3%** of customers buy twice |

## Repository structure

```
├── docs/                         step-by-step walkthrough (start with 00)
├── notebooks/
│   ├── 01_bronze_ingest_olist.ipynb        ← import these 4 into Fabric
│   ├── 02_silver_cleanse_olist.ipynb
│   ├── 03_gold_star_schema.ipynb
│   ├── 04_gold_kpis_and_funnels.ipynb
│   └── src/*.py                  readable source of the notebooks (py:percent)
├── powerbi/
│   ├── 01_relationships.tmdl     paste into TMDL view → all relationships
│   ├── 02_measures.tmdl          paste into TMDL view → all 104 measures
│   ├── 02_measures_dax_query_view.dax   alternative for DAX query view
│   ├── measures_reference.md     every measure with its DAX and meaning
│   └── theme_medallion.json      report theme
├── tools/
│   ├── build_notebooks.py        .py → Fabric-ready .ipynb
│   ├── build_powerbi_assets.py   generates + validates the TMDL/DAX files
│   └── profile_raw_data.py       raw-data profiling behind docs/01
└── tests/run_local.py            optional: run the 4 notebooks locally on Spark + Delta
```

## How the code was tested

The notebooks target **Fabric Runtime 2.0 (Spark 4.1, Delta Lake 4.2, Python 3.13)**, the current default.
`tests/run_local.py` ran all four end to end on the real Olist files with **PySpark 4.1.1 + delta-spark 4.2.0**:
* with ANSI SQL mode **off** (the Fabric default) and **on** (stricter);
* Silver in **overwrite** and in **merge** (incremental upsert) mode;
* with deliberately corrupted rows, to prove the quarantine path.

The DAX measures and relationships are generated from one source and validated against the real Gold schemas:
every table, column, measure, text literal and relationship data type is checked. Fabric-only features (lakehouse UI,
pipelines, Direct Lake, the Power BI service) cannot run outside Fabric, so the guides use only documented Microsoft
Learn steps for those.

### Optional: run the notebooks on your laptop
```bash
python -m venv .venv && . .venv/bin/activate
```
```bash
pip install -r tests/requirements.txt
```
```bash
python tests/run_local.py --raw-dir /path/to/the/11/csv/files
```
Requires Java 17 or 21. Takes about 6 minutes on 4 cores.

### Regenerate the notebooks or Power BI files after editing
```bash
python tools/build_notebooks.py
```
```bash
python tools/build_powerbi_assets.py --schemas .local_run/gold_schemas.json
```

## Credits
Data: Olist, *Brazilian E-Commerce Public Dataset by Olist* and *Marketing Funnel by Olist*, Kaggle. Published under
CC BY-NC-SA 4.0 (attribution, non-commercial, share-alike). Check each dataset's licence on Kaggle before reuse.
