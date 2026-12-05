"""The files of a new job folder. Small on purpose: the agent fills in the TODO lines."""

import json

KINDS = ("source", "mart")


def _widgets(*names: str) -> str:
    """Read the job parameters `names`; the job passes them, so the widgets default to empty."""
    return "\n".join(
        f'dbutils.widgets.text("{n}", "")\n{n} = dbutils.widgets.get("{n}")' for n in names
    )


LANDING = """# TODO: fetch the source and write one file per window under `landing`."""

BRONZE = """raw = f"{bronze}.@"
spark.sql(f\"\"\"CREATE TABLE IF NOT EXISTS {raw} (
  id STRING COMMENT 'TODO: the key',
  _ingest_ts TIMESTAMP COMMENT 'When the row was loaded'
) USING DELTA COMMENT 'TODO: one row is'\"\"\")
# TODO: read the landed files and append the new rows."""

SILVER = """clean = f"{silver}.@"
spark.sql(f\"\"\"CREATE TABLE IF NOT EXISTS {clean} (
  id STRING COMMENT 'TODO: key of the record'
) USING DELTA COMMENT 'TODO: one row is'\"\"\")
rules = {"id_not_null": "id IS NOT NULL"}
# TODO: transform bronze into `df`, then keep the valid rows with lakehouse.quality.check."""

TAGS = "ALTER TABLE IDENTIFIER(:{param} || '.@') SET TAGS ('layer' = '{layer}', 'source' = '@');"
SOURCE_DOCS = (
    TAGS.format(param="bronze", layer="bronze") + "\n" + TAGS.format(param="silver", layer="silver")
)

MART_BUILD = """USE IDENTIFIER(:gold);

CREATE TABLE IF NOT EXISTS @ (
    id STRING COMMENT 'TODO: key of the record'
) USING DELTA
COMMENT 'TODO: one row is';

INSERT OVERWRITE @
SELECT id FROM IDENTIFIER(:silver || '.items');  -- TODO: the real query
"""
MART_DOCS = TAGS.format(param="gold", layer="gold") + "\n"


def _notebook(*cells: str) -> str:
    """A compact Jupyter notebook with one code cell per text."""
    body = [{"cell_type": "code", "metadata": {}, "source": c} for c in cells]
    nb = {"cells": body, "metadata": {}, "nbformat": 4, "nbformat_minor": 5}
    return json.dumps(nb, separators=(",", ":"))


def scaffold(name: str, kind: str) -> dict[str, str]:
    """The files of job `name` (`kind` is `source` or `mart`), keyed by repo path. `name` must be
    a valid job name; the files pass `lakehouse.validate` as written."""
    if kind == "source":
        settings = 'description: "TODO: what this source brings"\nkind: source\n'
        files = {
            "settings.yml": settings,
            "01_ingest.ipynb": _notebook(f"{_widgets('landing')}\n{LANDING}"),
            "02_bronze.ipynb": _notebook(f"{_widgets('bronze')}\n{BRONZE}"),
            "03_silver.ipynb": _notebook(f"{_widgets('bronze', 'silver', 'ops')}\n{SILVER}"),
            "04_docs.sql": SOURCE_DOCS + "\n",
        }
    else:
        settings = (
            'description: "TODO: what this job builds"\nkind: mart\nrun_after:\n  - silver.items\n'
        )
        files = {"settings.yml": settings, f"01_{name}.sql": MART_BUILD, "02_docs.sql": MART_DOCS}
    return {f"jobs/{name}/{file}": text.replace("@", name) for file, text in files.items()}
