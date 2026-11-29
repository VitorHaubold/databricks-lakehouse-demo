from dataclasses import dataclass

from pyspark.sql.types import StructType


@dataclass(frozen=True)
class BronzeSource:
    """One landing folder and the bronze table it feeds.

    `volume` is a volume of the landing schema and `subdir` a folder inside it.
    `partition_columns` are Hive-style `key=value` folders whose value is kept as a string column.
    `path_column` is a `(column, regex)` pair: the column holds the regex's first group, matched
    against each row's file path.
    """

    table: str
    volume: str
    subdir: str
    fmt: str
    schema: StructType
    partition_columns: tuple[str, ...] = ()
    path_column: tuple[str, str] | None = None
