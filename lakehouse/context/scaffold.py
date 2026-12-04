"""The files of a new job folder. Small on purpose: the agent fills in the TODO lines."""

import json

KINDS = ("source", "gold")

WIDGET = 'dbutils.widgets.text("catalog", "dev_@domain@")\ncatalog = dbutils.widgets.get("catalog")'

LANDING = """landing = f"/Volumes/{catalog}/landing/@"
# TODO: fetch the source and write one file per window under `landing`."""

BRONZE = """bronze = f"{catalog}.bronze.@"
spark.sql(f\"\"\"CREATE TABLE IF NOT EXISTS {bronze} (
  id STRING COMMENT 'TODO: the key',
  _ingest_ts TIMESTAMP COMMENT 'When the row was loaded'
) USING DELTA COMMENT 'TODO: one row is'\"\"\")
# TODO: read the landed files and append the new rows."""

SILVER = """silver = f"{catalog}.silver.@"
spark.sql(f\"\"\"CREATE TABLE IF NOT EXISTS {silver} (
  id STRING COMMENT 'TODO: key of the record'
) USING DELTA COMMENT 'TODO: one row is'\"\"\")
rules = {"id_not_null": "id IS NOT NULL"}
# TODO: transform bronze into `df`, then keep the valid rows with lakehouse.quality.check."""

TAGS = "ALTER TABLE {table} SET TAGS ('layer' = '{layer}', 'source' = '@', 'simulated' = 'false');"
SOURCE_DOCS = (
    "USE IDENTIFIER(:catalog || '.bronze');\n\n"
    + TAGS.format(table="bronze.@", layer="bronze")
    + "\n"
    + TAGS.format(table="silver.@", layer="silver")
    + "\n"
)

GOLD_BUILD = """USE IDENTIFIER(:catalog || '.gold');

CREATE TABLE IF NOT EXISTS @ (
    id STRING COMMENT 'TODO: key of the record'
) USING DELTA
COMMENT 'TODO: one row is';

INSERT OVERWRITE @
SELECT id FROM silver.items;  -- TODO: the real query
"""
GOLD_DOCS = f"USE IDENTIFIER(:catalog || '.gold');\n\n{TAGS.format(table='gold.@', layer='gold')}\n"


def _notebook(*cells: str) -> str:
    """A compact Jupyter notebook with one code cell per text."""
    body = [{"cell_type": "code", "metadata": {}, "source": c} for c in cells]
    nb = {"cells": body, "metadata": {}, "nbformat": 4, "nbformat_minor": 5}
    return json.dumps(nb, separators=(",", ":"))


def scaffold(name: str, kind: str, domain: str) -> dict[str, str]:
    """The files of job `name` (`kind` is `source` or `gold`), keyed by repo path; the widget
    default catalog is `dev_<domain>`. `name` must be a valid job name; they pass
    `lakehouse.validate` as written."""
    if kind == "source":
        settings = 'description: "TODO: what this source brings"\nlanding_volume: true\n'
        files = {
            "settings.yml": settings,
            "01_ingest.ipynb": _notebook(f"{WIDGET}\n{LANDING}"),
            "02_bronze.ipynb": _notebook(f"{WIDGET}\n{BRONZE}"),
            "03_silver.ipynb": _notebook(f"{WIDGET}\n{SILVER}"),
            "04_docs.sql": SOURCE_DOCS,
        }
    else:
        settings = 'description: "TODO: what this job builds"\nrun_after:\n  - silver.items\n'
        files = {"settings.yml": settings, f"01_{name}.sql": GOLD_BUILD, "02_docs.sql": GOLD_DOCS}
    return {
        f"jobs/{name}/{file}": text.replace("@domain@", domain).replace("@", name)
        for file, text in files.items()
    }
