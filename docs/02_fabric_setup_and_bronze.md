# 2 · Fabric setup and the Bronze layer

> **Time:** about 60–90 minutes · **Result:** workspace, 3 lakehouses, raw files uploaded, 11 Bronze tables

## 2.1 Prerequisites

* A **work or school (Microsoft Entra ID) account**. Fabric does not accept personal Outlook/Gmail accounts. Use
  your company or college account. If **Start trial** is missing, your tenant admin has disabled trials; ask them,
  or ask your trainer which workspace/capacity to use.
* A free **Kaggle account** (to download the data).
* Optional: **Power BI Desktop** (latest version) for TMDL view and report building. Everything can also be done in the browser.

## 2.2 Start a Fabric trial (skip if you already have a capacity)

1. Go to <https://app.fabric.microsoft.com> and sign in.
2. Select your profile picture (top right) → **Start trial** → choose the region → **Activate**.
   You get **60 days** of a trial capacity (F4 or F64) plus a Power BI individual trial.
3. Optional: **OneLake catalog → Govern → Capacities → Trial → Change size** to move from 4 to 64 capacity units, if offered.

> Copilot and AI features are not available on trial capacities. Nothing in this project needs them.

## 2.3 Create the workspace

1. **Workspaces → + New workspace**.
2. Name: `Olist-Medallion`. Description: *Medallion lakehouse + Power BI for the Olist dataset*.
3. **Advanced → License mode: Fabric capacity / Trial** (your trial capacity) → **Apply**.
4. *Optional but useful:* **Workspace settings → Data Engineering/Science → Spark settings**.
   * **Environment** tab: check the runtime is **2.0 (Spark 4.1, Delta 4.2)**. This is the default for new workspaces,
     and the notebooks were tested on exactly this version.
   * **High concurrency**: turn on *For pipeline running multiple notebooks* (makes the pipeline faster later).

## 2.4 Create the three lakehouses

Repeat three times: **+ New item → Lakehouse**.

| Name | Keep "Lakehouse schemas" checked? |
|---|---|
| `LH_Bronze` | ✅ yes (default) |
| `LH_Silver` | ✅ yes (default) |
| `LH_Gold` | ✅ yes (default) |

> The notebooks use schemas (`olist`, `audit`, `dq`, `model`, `kpi`), so **keep the checkbox ticked**.
> Names must match exactly. If you choose different names, change the parameters at the top of each notebook.

## 2.5 Download the raw data from Kaggle

1. Sign in to Kaggle and open:
   * <https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce> → **Download** (zip of about 45 MB, 9 CSV files)
   * <https://www.kaggle.com/datasets/olistbr/marketing-funnel-olist> → **Download** (small zip, 2 CSV files)
2. Unzip both into **one folder** on your computer. You should have exactly these **11 files**:

```
olist_customers_dataset.csv            olist_products_dataset.csv
olist_geolocation_dataset.csv          olist_sellers_dataset.csv
olist_order_items_dataset.csv          product_category_name_translation.csv
olist_order_payments_dataset.csv       olist_marketing_qualified_leads_dataset.csv
olist_order_reviews_dataset.csv        olist_closed_deals_dataset.csv
olist_orders_dataset.csv
```

> **Do not open and re-save the CSVs in Excel.** Excel strips leading zeros from zip codes and rewrites dates,
> which defeats the point of a *raw* Bronze layer.

## 2.6 Land the raw files in Bronze (Files area)

1. Open **LH_Bronze**. In the Explorer, hover **Files → … → New subfolder** → `landing`.
2. Inside `landing`, create the subfolder `olist`.
3. Open `Files/landing/olist` → **… → Upload → Upload files** → select all 11 CSVs → **Upload**.
4. Check that 11 files are listed (the geolocation file is ~61 MB).

*Alternative:* install **OneLake file explorer** and drag the files into
`OneLake / Olist-Medallion / LH_Bronze.Lakehouse / Files / landing / olist`.

> **Why land files first?** The `Files` area is your immutable "as received" copy. If a transformation is ever
> wrong, you can rebuild every table from these files.

## 2.7 Import the four notebooks

1. Download the four files from this repo's `notebooks/` folder (not `notebooks/src`):
   `01_bronze_ingest_olist.ipynb`, `02_silver_cleanse_olist.ipynb`, `03_gold_star_schema.ipynb`, `04_gold_kpis_and_funnels.ipynb`.
2. In the workspace: **Import → Notebook → From this computer → Upload** → select all four.
3. Open each notebook and check:
   * The language selector (top ribbon) shows **PySpark (Python)**. If it shows *Python*, switch it to PySpark.
   * The first code cell is the **parameters** cell. Hover it → **…** → it should say *Toggle parameter cell* with the
     cell marked "Parameters". If not, toggle it on. Pipelines use this cell.

## 2.8 Attach the default lakehouse to each notebook

Every notebook writes to its **default lakehouse** and reads the previous layer by its full name
(e.g. `LH_Bronze.olist.orders`):

| Notebook | Default lakehouse (pin) | Also add (optional, for browsing) |
|---|---|---|
| `01_bronze_ingest_olist` | **LH_Bronze** | — |
| `02_silver_cleanse_olist` | **LH_Silver** | LH_Bronze |
| `03_gold_star_schema` | **LH_Gold** | LH_Silver |
| `04_gold_kpis_and_funnels` | **LH_Gold** | LH_Silver |

In the notebook: **Explorer → + Data items / Add lakehouse → Existing lakehouse** → pick the lakehouse. The first one
you add becomes the default. To change it, use the pin / **Set as default lakehouse** option.

> The first cell of every notebook **checks the default lakehouse** and stops with a clear message if it is wrong.

## 2.9 Run the Bronze notebook

Open `01_bronze_ingest_olist` → **Run all**. The first run starts a Spark session (≈ 10–60 s); the notebook itself takes ~2 minutes.

**What it does**
1. Reads each CSV **as text** (`inferSchema=False`). Zip code `01037` stays `01037`.
2. Uses `multiLine=True` because review comments contain line breaks inside quotes. Without it the reviews file
   parses into 104,162 broken rows instead of 99,224.
3. Validates a **schema contract** (expected columns) and the **published row counts**.
4. Adds audit columns: `_source_file`, `_source_modified_at`, `_ingested_at`, `_batch_id`, `_record_hash`.
5. Writes `LH_Bronze.olist.<table>` (Delta) and appends to `LH_Bronze.audit.ingestion_log`.

**Expected output** (every row must show PASS):

```
customers                                99,441 rows  (expected 99,441) -> PASS
geolocation                           1,000,163 rows  (expected 1,000,163) -> PASS
orders                                   99,441 rows  (expected 99,441) -> PASS
order_items                             112,650 rows  (expected 112,650) -> PASS
order_payments                          103,886 rows  (expected 103,886) -> PASS
order_reviews                            99,224 rows  (expected 99,224) -> PASS
products                                 32,951 rows  (expected 32,951) -> PASS
sellers                                   3,095 rows  (expected 3,095) -> PASS
product_category_name_translation            71 rows  (expected 71) -> PASS
marketing_qualified_leads                 8,000 rows  (expected 8,000) -> PASS
closed_deals                                842 rows  (expected 842) -> PASS
```

The last cell shows a null profile per column (e.g. 88% of review titles are empty). Use it in your data-quality write-up.

## 2.10 Verify in the lakehouse and SQL analytics endpoint

1. Open **LH_Bronze → Tables** → refresh → you should see schema `olist` (11 tables) and `audit` (`ingestion_log`).
2. Switch the lakehouse to **SQL analytics endpoint** (top-right dropdown) → **New SQL query**:

```sql
SELECT table_name, rows_ingested, expected_rows, row_count_check, schema_check
FROM audit.ingestion_log
ORDER BY table_name;

SELECT TOP 5 order_id, order_status, order_purchase_timestamp, _source_file, _batch_id
FROM olist.orders;
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| `This notebook must use 'LH_Bronze' as its DEFAULT lakehouse` | attach/pin LH_Bronze (step 2.8) |
| `These files were not found in Files/landing/olist` | check the folder path and the 11 exact file names (step 2.6) |
| `missing expected columns` | a file was edited or renamed; download it again from Kaggle |
| `Could not create schema 'olist'` | the lakehouse was created **without** schemas: create a new lakehouse with the box ticked |
| Row count shows WARN | a file is truncated or was re-saved in Excel; upload the original again |
| Notebook opens as a *Python* notebook | change the language to **PySpark (Python)** in the ribbon |

## Screenshots to capture for your submission
- [ ] Workspace showing the 3 lakehouses and 4 notebooks
- [ ] `Files/landing/olist` with the 11 raw files
- [ ] Notebook 01 output with 11 PASS rows
- [ ] `LH_Bronze` Tables pane (schemas `olist` and `audit`)
- [ ] SQL query on `audit.ingestion_log`

**Next:** [03_silver_layer.md](03_silver_layer.md)
