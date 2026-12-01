from pyspark.sql import SparkSession

from lakehouse.config import Names

# Table name -> (table comment, column definitions with their comments).
TableSpecs = dict[str, tuple[str, list[str]]]


def ensure_silver_tables(spark: SparkSession, names: Names, tables: TableSpecs) -> None:
    """Create the given silver tables with table and column comments when missing."""
    for table, (comment, columns) in tables.items():
        body = ",\n    ".join(columns)
        spark.sql(
            f"CREATE TABLE IF NOT EXISTS {names.table('silver', table)} (\n    {body}\n)"
            f" USING DELTA\nCOMMENT '{comment}'"
        )
