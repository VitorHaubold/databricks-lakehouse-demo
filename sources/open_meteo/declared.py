from lakehouse.bronze import declared_bronze
from lakehouse.quality import Declared, declared_from_specs, parse_create_tables
from sources.open_meteo.bronze import SOURCES
from sources.open_meteo.tables import TABLES
from sources.open_meteo.tasks import CREATE_WATERMARKS

# The columns `dq_checks` expects in the bronze, silver and watermark tables of this source.
DECLARED: Declared = {
    **declared_bronze(SOURCES),
    **declared_from_specs("silver", TABLES),
    **parse_create_tables(CREATE_WATERMARKS.format(table="ops.ingest_watermarks")),
}
