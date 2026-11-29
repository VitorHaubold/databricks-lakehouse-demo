from lakehouse.bronze import declared_bronze
from lakehouse.quality import Declared, declared_from_specs
from sources.m5.bronze import SOURCES
from sources.m5.tables import TABLES

# The columns `dq_checks` expects in the bronze and silver tables of this source.
DECLARED: Declared = {**declared_bronze(SOURCES), **declared_from_specs("silver", TABLES)}
