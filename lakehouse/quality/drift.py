from collections.abc import Callable, Mapping

from pyspark.errors import AnalysisException
from pyspark.sql import SparkSession

from lakehouse.quality.ddl import Columns, Declared, normalize_type


def _differences(table: str, expected: Columns, actual: Columns, strict: bool) -> list[str]:
    word = "declared" if strict else "expected"
    messages = [
        f"{table}: column {name} missing"
        if name not in actual
        else f"{table}: {name} is {actual[name]}, {word} {kind}"
        for name, kind in expected.items()
        if actual.get(name) != kind
    ]
    if strict:
        messages += [
            f"{table}: unexpected column {name}" for name in actual if name not in expected
        ]
    return messages


def schema_messages(
    label: str, expected: Declared, actual: Mapping[str, Columns | None], strict: bool = False
) -> list[str]:
    """One message per difference between `expected` and the `actual` columns of each table.

    `strict` (schema drift) also reports columns that are not expected; a contract only lists
    the columns a consumer relies on, so extra columns are fine. A table absent from `actual`
    is reported as missing, and a `None` entry (a view whose query no longer resolves) as not
    readable. Tables that `expected` does not list are ignored.
    """
    messages = []
    for table in sorted(expected):
        if table not in actual:
            messages.append(f"{label} {table}: table missing")
            continue
        if actual[table] is None:
            messages.append(f"{label} {table}: cannot be read")
            continue
        messages += [
            f"{label} {m}" for m in _differences(table, expected[table], actual[table], strict)
        ]
    return messages


def read_columns(
    spark: SparkSession, resolve: Callable[[str], str], tables: list[str]
) -> dict[str, Columns | None]:
    """The actual columns of each existing table or view of the table ids `tables`, whose full
    names `resolve` gives.

    A view built on a column that is gone fails to resolve; it maps to `None`.
    """
    actual: dict[str, Columns | None] = {}
    for key in tables:
        fqn = resolve(key)
        if not spark.catalog.tableExists(fqn):
            continue
        try:
            fields = spark.table(fqn).schema.fields
        except AnalysisException:
            actual[key] = None
        else:
            actual[key] = {f.name: normalize_type(f.dataType.simpleString()) for f in fields}
    return actual


def check_schemas(
    spark: SparkSession, resolve: Callable[[str], str], declared: Declared, contract: Declared
) -> list[str]:
    """Messages for tables that differ from their declaration and views that break a contract."""
    actual = read_columns(spark, resolve, sorted({*declared, *contract}))
    return [
        *schema_messages("schema drift", declared, actual, strict=True),
        *schema_messages("contract", contract, actual),
    ]
