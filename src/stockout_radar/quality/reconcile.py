import re
from dataclasses import dataclass

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

DAY_COLUMN = re.compile(r"d_\d+")


@dataclass(frozen=True)
class ReconResult:
    check_name: str
    legacy_value: int
    lakehouse_value: int

    @property
    def matches(self) -> bool:
        return self.legacy_value == self.lakehouse_value


def reconcile_backfill(
    bronze_wide: DataFrame, silver_sales: DataFrame, quarantined_backfill_cells: int
) -> list[ReconResult]:
    """Compare the legacy wide table with the silver rows loaded from it.

    `rows_x_day_columns`: wide rows times day columns against silver backfill rows plus the
    cells that were quarantined. `total_units`: the sum of the valid (non-negative integer)
    day cells against the sum of `units_sold` in the silver backfill rows.
    """
    day_columns = [c for c in bronze_wide.columns if DAY_COLUMN.fullmatch(c)]
    legacy_cells = bronze_wide.count() * len(day_columns)
    legacy_units = (
        bronze_wide.select(F.explode(F.array(*[F.col(c).cast("string") for c in day_columns])))
        .select(F.expr("try_cast(col AS INT)").alias("units"))
        .where("units >= 0")
        .agg(F.coalesce(F.sum("units"), F.lit(0)))
        .first()[0]
    )
    backfill = silver_sales.where(F.col("record_source") == "legacy_backfill")
    silver = backfill.agg(
        F.count(F.lit(1)).alias("rows"), F.coalesce(F.sum("units_sold"), F.lit(0)).alias("units")
    ).first()
    return [
        ReconResult(
            "rows_x_day_columns", legacy_cells, silver["rows"] + quarantined_backfill_cells
        ),
        ReconResult("total_units", int(legacy_units), int(silver["units"])),
    ]
