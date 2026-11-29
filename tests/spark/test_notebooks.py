"""Job notebooks (`datamarts/*/notebooks`) run locally with a stub `dbutils`."""

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.spark

NOTEBOOKS = Path(__file__).resolve().parents[2] / "datamarts" / "stockout_risk" / "notebooks"
RISK_COLUMNS = (
    "as_of_date_key INT, store_id STRING, item_id STRING, on_hand_units INT, "
    "inbound_units_7d INT, forecast_units_7d DOUBLE, risk_level STRING, top_reason STRING"
)
RISK_ROWS = [
    (20160327, "CA_1", "FOODS_3_001", 0, 0, 10.0, "high", "no_inbound"),
    (20160327, "CA_1", "FOODS_3_002", 2, 0, 12.0, "high", "no_inbound"),
    (20160327, "CA_1", "FOODS_3_003", 5, 4, 8.0, "high", "delayed_po"),
    (20160327, "CA_1", "FOODS_3_004", 40, 0, 7.0, "low", None),
    (20160327, "TX_1", "FOODS_3_001", 30, 10, 9.0, "low", None),
    (20160403, "CA_1", "FOODS_3_001", 1, 0, 11.0, "high", "no_inbound"),
]


class _Widgets:
    def __init__(self, values: dict[str, str]):
        self._values = values

    def text(self, name: str, default: str) -> None:
        self._values.setdefault(name, default)

    def get(self, name: str) -> str:
        return self._values[name]


class _Dbutils:
    def __init__(self, **widgets: str):
        self.widgets = _Widgets(dict(widgets))


def _run_notebook(spark, name: str, **widgets: str) -> None:
    cells = json.loads((NOTEBOOKS / name).read_text())["cells"]
    scope = {"spark": spark, "dbutils": _Dbutils(**widgets)}
    for cell in cells:
        if cell["cell_type"] == "code":
            exec(compile("".join(cell["source"]), f"{name}[{cell['id']}]", "exec"), scope)


@pytest.fixture
def risk(spark, names):
    risk_tables = ("fact_stockout_risk", "fact_stockout_risk_store")
    tables = [names.table("stockout_risk", t) for t in risk_tables]
    for table in tables:
        spark.sql(f"DROP TABLE IF EXISTS {table}")
    spark.createDataFrame(RISK_ROWS, RISK_COLUMNS).write.saveAsTable(tables[0])
    yield tables[1]
    for table in tables:
        spark.sql(f"DROP TABLE IF EXISTS {table}")


def _summary(spark, table) -> dict[tuple, tuple]:
    return {
        (r.as_of_date_key, r.store_id, r.risk_level, r.top_reason): (
            r.items,
            r.forecast_units_7d,
            r.on_hand_units,
            r.inbound_units_7d,
            r.data_source,
        )
        for r in spark.table(table).collect()
    }


def test_risk_store_summary_sums_items_per_store_level_and_reason(spark, names, risk):
    _run_notebook(spark, "gold_fact_stockout_risk_store.ipynb", catalog=names.catalog)

    assert _summary(spark, risk) == {
        (20160327, "CA_1", "high", "no_inbound"): (2, 22.0, 2, 0, "SIMULATED"),
        (20160327, "CA_1", "high", "delayed_po"): (1, 8.0, 5, 4, "SIMULATED"),
        (20160327, "CA_1", "low", None): (1, 7.0, 40, 0, "SIMULATED"),
        (20160327, "TX_1", "low", None): (1, 9.0, 30, 10, "SIMULATED"),
        (20160403, "CA_1", "high", "no_inbound"): (1, 11.0, 1, 0, "SIMULATED"),
    }


def test_risk_store_summary_rerun_gives_the_same_table(spark, names, risk):
    _run_notebook(spark, "gold_fact_stockout_risk_store.ipynb", catalog=names.catalog)
    first = _summary(spark, risk)
    _run_notebook(spark, "gold_fact_stockout_risk_store.ipynb", catalog=names.catalog)

    assert _summary(spark, risk) == first
    comment = spark.sql(f"DESCRIBE TABLE EXTENDED {risk}").filter("col_name = 'Comment'").first()
    assert comment.data_type.startswith("SIMULATED")
