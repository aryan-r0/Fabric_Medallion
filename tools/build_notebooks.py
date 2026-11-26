"""Convert the notebook sources (notebooks/src/*.py, "percent" format) into Fabric-importable .ipynb files.

    python tools/build_notebooks.py

Why two formats? The .py files are easy to read and review in Git; the .ipynb files are what you import
into Microsoft Fabric (Workspace > Import > Notebook > From this computer). Always edit the .py file and
re-run this script so both stay identical.
"""
from __future__ import annotations

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "notebooks" / "src"
OUT = ROOT / "notebooks"

# Metadata that makes Fabric open the file as a PySpark (Spark) notebook.
FABRIC_METADATA = {
    "kernel_info": {"name": "synapse_pyspark"},
    "kernelspec": {"name": "synapse_pyspark", "display_name": "Synapse PySpark", "language": "Python"},
    "language_info": {"name": "python"},
    "microsoft": {"language": "python", "language_group": "synapse_pyspark"},
}


def split_cells(text: str) -> list[dict]:
    cells, current = [], None
    for line in text.splitlines():
        header = re.match(r"^# %%(.*)$", line)
        if header:
            if current:
                cells.append(current)
            meta = header.group(1)
            current = {"type": "markdown" if "[markdown]" in meta else "code",
                       "parameters": 'tags=["parameters"]' in meta, "lines": []}
        elif current is not None:
            current["lines"].append(line)
    if current:
        cells.append(current)
    return cells


def to_source(lines: list[str]) -> list[str]:
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    while lines and not lines[0].strip():
        lines = lines[1:]
    return [ln + "\n" for ln in lines[:-1]] + ([lines[-1]] if lines else [])


def build(path: pathlib.Path) -> pathlib.Path:
    cells = []
    for i, cell in enumerate(split_cells(path.read_text(encoding="utf-8"))):
        cell_id = f"{path.stem[:2]}-{i:02d}"
        if cell["type"] == "markdown":
            md = [re.sub(r"^# ?", "", ln) for ln in cell["lines"]]
            cells.append({"cell_type": "markdown", "id": cell_id, "metadata": {}, "source": to_source(md)})
        else:
            meta = {"tags": ["parameters"]} if cell["parameters"] else {}
            cells.append({"cell_type": "code", "id": cell_id, "execution_count": None, "metadata": meta,
                          "outputs": [], "source": to_source(cell["lines"])})
    nb = {"cells": cells, "metadata": FABRIC_METADATA, "nbformat": 4, "nbformat_minor": 5}
    out = OUT / f"{path.stem}.ipynb"
    out.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    for src in sorted(SRC.glob("*.py")):
        print("built", build(src).relative_to(ROOT))
