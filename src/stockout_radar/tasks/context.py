from dataclasses import dataclass
from datetime import date

from pyspark.sql import SparkSession

from stockout_radar.config import Names


@dataclass(frozen=True)
class TaskContext:
    """Everything a task needs, built once by `main`.

    `landing_root`, `checkpoint_root` and `autoloader=False` exist for local tests; on Databricks
    they stay at their defaults and the paths come from the Unity Catalog volumes.
    """

    spark: SparkSession
    names: Names
    env: str
    run_id: str
    as_of_date: date | None
    landing_root: str | None = None
    checkpoint_root: str | None = None
    autoloader: bool = True
