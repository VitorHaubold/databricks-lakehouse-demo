from lakehouse.quality import (
    declared_from_specs,
    normalize_type,
    parse_create_tables,
    schema_messages,
)

DDL = """
USE IDENTIFIER(:catalog || '.conformed');

-- a comment (with a paren, and a comma)
CREATE TABLE IF NOT EXISTS dim_thing (
    thing_id STRING COMMENT 'Id, for example A_1 (not null)',
    price DECIMAL(10,2) COMMENT 'Price in dollars, (usually) rounded',
    quantity INTEGER NOT NULL COMMENT 'It''s the count',
    created TIMESTAMP,
    note STRING COMMENT 'Ends with a \\' quote, and a comma'
) USING DELTA
CLUSTER BY (thing_id)
COMMENT 'Things, with (parens) and commas';

INSERT OVERWRITE dim_thing SELECT 'x', 1, 1, now(), 'n';

CREATE TABLE IF NOT EXISTS ops.other (flag BOOLEAN) USING DELTA;
"""


def test_parse_create_tables_reads_names_and_types():
    assert parse_create_tables(DDL) == {
        "conformed.dim_thing": {
            "thing_id": "string",
            "price": "decimal(10,2)",
            "quantity": "int",
            "created": "timestamp",
            "note": "string",
        },
        "ops.other": {"flag": "boolean"},
    }


def test_declared_from_specs_parses_column_definitions():
    specs = {"stores": ("Stores", ["store_id STRING COMMENT 'Id, e.g. CA_1'", "n BIGINT"])}

    assert declared_from_specs("silver", specs) == {
        "silver.stores": {"store_id": "string", "n": "bigint"}
    }


def test_normalize_type_uses_sparks_names():
    assert normalize_type("INTEGER") == "int"
    assert normalize_type(" Long ") == "bigint"
    assert normalize_type("DECIMAL( 10, 2 )") == "decimal(10,2)"
    assert normalize_type("DECIMAL") == "decimal(10,0)"
    assert normalize_type("array<DOUBLE>") == "array<double>"


def test_schema_messages_report_every_difference():
    declared = {
        "silver.a": {"x": "string", "y": "int"},
        "silver.b": {"z": "date"},
        "silver.c": {"w": "int"},
    }
    actual = {"silver.a": {"x": "int", "w": "string"}, "silver.c": None}

    assert schema_messages("schema drift", declared, actual, strict=True) == [
        "schema drift silver.a: x is int, declared string",
        "schema drift silver.a: column y missing",
        "schema drift silver.a: unexpected column w",
        "schema drift silver.b: table missing",
        "schema drift silver.c: cannot be read",
    ]


def test_schema_messages_are_empty_on_a_match_and_ignore_extras_when_not_strict():
    declared = {"silver.a": {"x": "string"}}

    assert schema_messages("schema drift", declared, {"silver.a": {"x": "string"}}) == []
    assert schema_messages("contract", declared, {"silver.a": {"x": "string", "y": "int"}}) == []
