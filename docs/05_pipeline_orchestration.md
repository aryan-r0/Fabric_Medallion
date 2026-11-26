# 5 · Orchestration: one pipeline for the whole Medallion flow

> **Time:** about 20 minutes · **Item:** pipeline `PL_Olist_Medallion`
>
> Build the pipeline now with the four notebooks. Add the **semantic model refresh** activity after you have created
> the semantic model in [06_semantic_model.md](06_semantic_model.md).

## 5.1 Create the pipeline

1. In the workspace: **+ New item → Pipeline** → name `PL_Olist_Medallion`.
2. From the **Activities** tab add four **Notebook** activities and name them:

| Activity name | Notebook | Base parameters (optional) |
|---|---|---|
| `Bronze_Ingest` | `01_bronze_ingest_olist` | `WRITE_MODE = overwrite` |
| `Silver_Cleanse` | `02_silver_cleanse_olist` | `LOAD_MODE = overwrite`, `FAIL_ON_QUARANTINE = false` |
| `Gold_StarSchema` | `03_gold_star_schema` | — |
| `Gold_KPIs` | `04_gold_kpis_and_funnels` | — |

3. For each activity, **Settings** tab:
   * **Connection**: select or create the connection used to run the notebook (sign in with your account).
     Advanced option: use the workspace identity.
   * **Notebook**: pick the notebook. Open **Base parameters**: Fabric auto-discovers the notebook's parameter cell,
     and you can override values here (for example switch Silver to `merge`).
   * *Optional:* **Session tag** = `olist` (reuses one Spark session across activities if high concurrency for pipelines
     is enabled in the workspace settings), which makes the run much faster.
4. Connect the activities with the green **On success** arrows:

```mermaid
flowchart LR
    A[Bronze_Ingest] -->|on success| B[Silver_Cleanse] -->|on success| C[Gold_StarSchema] -->|on success| D[Gold_KPIs] -->|on success| E[Refresh_SemanticModel]
    A & B & C & D -.->|on failure| F[Notify_Failure]
```

5. Each activity's **General** tab: set **Retry = 1** and a **Timeout** of `0.00:30:00`.

## 5.2 Add the semantic model refresh (after chapter 6)

1. Add a **Semantic model refresh** activity → name `Refresh_SemanticModel`.
2. **Settings**: Connection (Power BI, sign in) → Workspace `Olist-Medallion` → Semantic model `SM_Olist`.
   Keep *Wait on completion* on.
3. Connect `Gold_KPIs` → `Refresh_SemanticModel` (**On success**).

> **Why refresh a Direct Lake model?** Direct Lake reads the Delta tables directly. A "refresh" (called *framing*)
> just points the model at the latest table versions. By default Fabric does this automatically, but an explicit
> refresh at the end of the pipeline guarantees the report shows the data the pipeline just wrote.

## 5.3 Failure notification (optional, recommended)

Add an **Office 365 Outlook** (or **Teams**) activity named `Notify_Failure`. Connect each notebook activity to it
with the red **On failure** arrow. Example message body:

```
Pipeline @{pipeline().PipelineName} failed. Run id: @{pipeline().RunId}. Started: @{pipeline().TriggerTime} (UTC).
Open the Monitor hub in Fabric to see which notebook failed and why.
```

## 5.4 Run, monitor and schedule

1. **Validate** → **Save** → **Run**. Watch the **Output** tab: each activity turns green. A full run takes
   roughly 8–12 minutes on a trial capacity (most of it is Spark start-up and the four notebooks).
2. Open the **Monitor** hub to see run history, durations and the notebook snapshots for each run.
3. **Schedule** (Home → Schedule): for example *Daily at 06:00*, your time zone → **Apply**.
   The dataset is a static snapshot, so the schedule demonstrates production readiness. Disable it after you have
   your screenshots to save capacity.

## 5.5 Lineage view

Workspace → **View → Lineage** (or the lineage icon). You should see:

`LH_Bronze → (notebooks) → LH_Silver → LH_Gold → SM_Olist → RPT_Olist_Analytics → DB_Olist_Executive`

This is the best single screenshot to explain the Medallion architecture.

## Screenshots to capture
- [ ] Pipeline canvas (all activities and arrows)
- [ ] Successful run in the Output tab / Monitor hub, with durations
- [ ] Schedule settings
- [ ] Workspace lineage view

**Next:** [06_semantic_model.md](06_semantic_model.md)
