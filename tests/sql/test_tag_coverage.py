"""Every table the project creates is tagged in sql/gold/99_tags.sql.

Job notebooks name the table they write in a `target = f"{catalog}.<schema>.<table>"` line.

98 and 99 run on Databricks only (local Spark has no `SET TAGS`), so this checks the text.
"""

import re
from pathlib import Path

from stockout_radar.bronze.sources import SOURCES
from stockout_radar.silver import KEYS

REPO = Path(__file__).resolve().parents[2]
GOLD_SQL = REPO / "sql" / "gold"
NOTEBOOK_TARGET = re.compile(r'target = f"\{catalog\}\.stockout_radar_\w+\.(\w+)"')
CREATED = re.compile(
    r"CREATE\s+(?:TABLE\s+IF\s+NOT\s+EXISTS|OR\s+REPLACE\s+VIEW)\s+(\w+)", re.IGNORECASE
)
TAGGED = re.compile(
    r"ALTER\s+(?:TABLE|VIEW)\s+\w+\.(\w+)\s+SET\s+TAGS\s*\(([^)]*)\)", re.IGNORECASE
)


def _tagged() -> dict[str, str]:
    return {m[1]: m[2] for m in TAGGED.finditer((GOLD_SQL / "99_tags.sql").read_text())}


def test_every_project_table_and_view_is_tagged():
    gold = {m[1] for f in GOLD_SQL.glob("0*.sql") for m in CREATED.finditer(f.read_text())}
    notebooks = (REPO / "notebooks").glob("*.ipynb")
    gold |= {m[1] for f in notebooks for m in NOTEBOOK_TARGET.finditer(f.read_text())}
    expected = gold | set(SOURCES) | set(KEYS) | {"sim_inventory_daily", "sim_purchase_orders"}

    assert expected - set(_tagged()) == set()


def test_each_tagged_table_has_the_three_tags():
    for table, tags in _tagged().items():
        assert {"layer", "source", "simulated"} == set(re.findall(r"'(\w+)'\s*=", tags)), table
