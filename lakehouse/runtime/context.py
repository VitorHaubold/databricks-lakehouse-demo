from dataclasses import dataclass

from pyspark.sql import SparkSession

from lakehouse.config import Names


@dataclass(frozen=True)
class TaskContext:
    """Everything a wheel task needs, built once by `main`."""

    spark: SparkSession
    names: Names
    env: str
    domain: str
    run_id: str
