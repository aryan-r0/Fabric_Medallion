"""Run the four Fabric notebooks locally on PySpark + Delta Lake (optional test harness).

The notebooks are written for Microsoft Fabric. This script lets you (or a reviewer) prove they work
end to end on a laptop before uploading them, using the real Olist CSV files.

How it works: Fabric pipelines pass parameters by inserting a cell right after a notebook's
*parameters* cell. This harness does exactly the same: it runs every code cell in order and injects an
override cell after the parameters cell, mapping each lakehouse to a local Spark database
(`LH_Bronze.olist.orders` -> `bronze_olist.orders`, and so on). The notebook code itself is not changed.

Usage:
    pip install -r tests/requirements.txt          # needs Java 17+ (Spark 4.1 is the Fabric Runtime 2.0 engine)
    python tests/run_local.py --raw-dir /path/to/folder/with/the/11/csv/files
    python tests/run_local.py --raw-dir ... --only 03,04     # re-run selected notebooks
    python tests/run_local.py --raw-dir ... --ansi           # stricter: run with ANSI SQL mode on
    python tests/run_local.py --raw-dir ... --only 02 --set LOAD_MODE=merge   # test the incremental upsert path
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time
import traceback

ROOT = pathlib.Path(__file__).resolve().parents[1]
NOTEBOOK_DIR = ROOT / "notebooks" / "src"
NOTEBOOKS = [
    "01_bronze_ingest_olist",
    "02_silver_cleanse_olist",
    "03_gold_star_schema",
    "04_gold_kpis_and_funnels",
]


def parameter_overrides(notebook: str, raw_dir: str) -> dict:
    """Values injected after the parameters cell (empty lakehouse name = use the local default catalog)."""
    common = {"EXPECTED_DEFAULT_LAKEHOUSE": ""}
    if notebook.startswith("01"):
        return {**common, "LANDING_PATH": raw_dir, "BRONZE_SCHEMA": "bronze_olist", "AUDIT_SCHEMA": "bronze_audit"}
    if notebook.startswith("02"):
        return {**common, "BRONZE_LAKEHOUSE": "", "BRONZE_SCHEMA": "bronze_olist",
                "SILVER_SCHEMA": "silver_olist", "DQ_SCHEMA": "silver_dq"}
    if notebook.startswith("03"):
        return {**common, "SILVER_LAKEHOUSE": "", "SILVER_SCHEMA": "silver_olist", "GOLD_SCHEMA": "gold_model"}
    if notebook.startswith("04"):
        return {**common, "SILVER_LAKEHOUSE": "", "DQ_SCHEMA": "silver_dq",
                "GOLD_SCHEMA": "gold_model", "KPI_SCHEMA": "gold_kpi"}
    return common


def parse_percent_notebook(path: pathlib.Path) -> list[dict]:
    """Split a py:percent file into cells: {'type', 'is_parameters', 'source'}."""
    cells, current = [], None
    for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
        header = re.match(r"^# %%(.*)$", line.rstrip("\n"))
        if header:
            if current:
                cells.append(current)
            meta = header.group(1)
            current = {"type": "markdown" if "[markdown]" in meta else "code",
                       "is_parameters": 'tags=["parameters"]' in meta, "source": ""}
        elif current is not None:
            current["source"] += line
    if current:
        cells.append(current)
    return cells


def build_spark(work_dir: pathlib.Path, ansi: bool):
    from delta import configure_spark_with_delta_pip
    from pyspark.sql import SparkSession

    builder = (
        SparkSession.builder.appName("fabric-medallion-local").master("local[*]")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.warehouse.dir", str(work_dir / "warehouse"))
        .config("spark.driver.extraJavaOptions", f"-Dderby.system.home={work_dir / 'derby'}")
        .config("spark.sql.ansi.enabled", "true" if ansi else "false")  # Fabric Runtime 2.0 default: false
        .config("spark.sql.shuffle.partitions", "8")
        .config("spark.driver.memory", "6g")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.databricks.delta.allowArbitraryProperties.enabled", "true")
        .enableHiveSupport()
    )
    spark = configure_spark_with_delta_pip(builder).getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def make_display():
    def display(df, *args, **kwargs):  # stand-in for Fabric's display()
        try:
            pdf = df.limit(30).toPandas()
            print(pdf.to_string(max_colwidth=45, index=False))
        except Exception:  # noqa: BLE001
            print(df)
    return display


def run_notebook(name: str, spark, raw_dir: str, extra: dict) -> float:
    path = NOTEBOOK_DIR / f"{name}.py"
    cells = parse_percent_notebook(path)
    namespace = {"spark": spark, "display": make_display(), "__name__": "__main__"}
    started = time.time()
    print(f"\n{'=' * 100}\n>>> {name}\n{'=' * 100}")
    for i, cell in enumerate(cells):
        if cell["type"] != "code" or not cell["source"].strip():
            continue
        exec(compile(cell["source"], f"{name}[cell {i}]", "exec"), namespace)  # noqa: S102
        if cell["is_parameters"]:
            injected = {**parameter_overrides(name, raw_dir),
                        **{k: v for k, v in extra.items() if k in namespace}}   # only parameters this notebook has
            print(f"[harness] injected parameters: {injected}")
            namespace.update(injected)
    return time.time() - started


def parse_sets(values: list[str]) -> dict:
    import ast
    out = {}
    for item in values:
        key, _, raw = item.partition("=")
        try:
            out[key.strip()] = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            out[key.strip()] = raw
    return out


def export_gold_schemas(spark, work_dir: pathlib.Path) -> pathlib.Path:
    """Write {table: {column: type}} for every Gold table - used by tools/validate_dax.py."""
    out = {}
    for db in ("gold_model", "gold_kpi"):
        if not spark.catalog.databaseExists(db):
            continue
        for t in spark.catalog.listTables(db):
            df = spark.table(f"{db}.{t.name}")
            values = {}
            for f in df.schema.fields:   # distinct values of low-cardinality text columns (for DAX literal checks)
                if f.dataType.simpleString() == "string":
                    distinct = df.select(f.name).distinct().limit(61).collect()
                    if len(distinct) <= 60:
                        values[f.name] = sorted(r[0] for r in distinct if r[0] is not None)
            out[t.name] = {"schema": db.replace("gold_", ""), "rows": df.count(),
                           "columns": {f.name: f.dataType.simpleString() for f in df.schema.fields},
                           "values": values}
    path = work_dir / "gold_schemas.json"
    path.write_text(json.dumps(out, indent=2))
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw-dir", required=True, help="folder containing the 11 Olist CSV files")
    ap.add_argument("--work-dir", default=str(ROOT / ".local_run"), help="where the local warehouse is created")
    ap.add_argument("--only", default="", help="comma-separated notebook prefixes to run, e.g. 02,03")
    ap.add_argument("--ansi", action="store_true", help="run with spark.sql.ansi.enabled=true")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="override a notebook parameter, e.g. --set LOAD_MODE=merge (repeatable)")
    args = ap.parse_args()
    extra = parse_sets(args.set)

    work_dir = pathlib.Path(args.work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = str(pathlib.Path(args.raw_dir).resolve())
    selected = [n for n in NOTEBOOKS if not args.only or n[:2] in args.only.split(",")]

    spark = build_spark(work_dir, args.ansi)
    print(f"Spark {spark.version} | ANSI={args.ansi} | warehouse={work_dir / 'warehouse'}")
    timings = {}
    try:
        for name in selected:
            timings[name] = run_notebook(name, spark, raw_dir, extra)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        print(f"\nFAILED in {name}")
        return 1
    schema_file = export_gold_schemas(spark, work_dir)
    print("\nAll notebooks finished:")
    for name, secs in timings.items():
        print(f"  {name:<32} {secs:7.1f}s")
    print(f"Gold schemas exported to {schema_file}")
    spark.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
