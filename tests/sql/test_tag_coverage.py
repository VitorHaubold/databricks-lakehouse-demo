"""Every table the project creates is tagged in a `99_tags.sql` next to its owner.

Job notebooks name the table they write in a `target = f"{catalog}.<schema>.<table>"` line.

98 and 99 run on Databricks only (local Spark has no `SET TAGS`), so this checks the text.
"""

import re
from pathlib import Path

from pipeline_parts import SILVER_TABLES

from lakehouse.tasks import DECLARED_BY

REPO = Path(__file__).resolve().parents[2]
OWNERS = ("conformed", "datamarts/*")
NOTEBOOK_TARGET = re.compile(r'target = f"\{catalog\}\.stockout_radar_\w+\.(\w+)"')
CREATED = re.compile(
    r"CREATE\s+(?:TABLE\s+IF\s+NOT\s+EXISTS|OR\s+REPLACE\s+VIEW)\s+(\w+)", re.IGNORECASE
)
TAGGED = re.compile(
    r"ALTER\s+(?:TABLE|VIEW)\s+\w+\.(\w+)\s+SET\s+TAGS\s*\(([^)]*)\)", re.IGNORECASE
)


def _files(pattern: str) -> list[Path]:
    return [f for owner in OWNERS for f in REPO.glob(f"{owner}/{pattern}")]


def _tagged() -> dict[str, str]:
    return {m[1]: m[2] for f in _files("sql/99_tags.sql") for m in TAGGED.finditer(f.read_text())}


def test_every_project_table_and_view_is_tagged():
    gold = {m[1] for f in _files("sql/0*.sql") for m in CREATED.finditer(f.read_text())}
    notebooks = _files("notebooks/*.ipynb")
    gold |= {m[1] for f in notebooks for m in NOTEBOOK_TARGET.finditer(f.read_text())}
    expected = gold | set(SILVER_TABLES)

    assert expected - set(_tagged()) == set()


def test_every_table_a_job_creates_is_tagged_in_its_sql_steps():
    tagged = {m[1] for f in REPO.glob("jobs/*/*.sql") for m in TAGGED.finditer(f.read_text())}
    created = {
        table.split(".")[1] for table, owner in DECLARED_BY.items() if owner.startswith("jobs.")
    }

    assert created - tagged == set()


def test_each_tagged_table_has_the_three_tags():
    for table, tags in _tagged().items():
        assert {"layer", "source", "simulated"} == set(re.findall(r"'(\w+)'\s*=", tags)), table
