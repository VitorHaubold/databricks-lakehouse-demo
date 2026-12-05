import re
from dataclasses import dataclass
from datetime import date

ENVIRONMENTS = ("dev", "staging", "prod")
# The layer catalogs of an environment: `<env>_<layer>`.
LAYERS = ("bronze", "silver", "gold", "ops")
# The v2 schema names; the job graph still reads them until Task 3 of the v3 plan replaces them.
BASE_SCHEMAS = ("landing", "bronze", "silver", "conformed", "ops", "gold")
SCHEMA_NAME = re.compile(r"[a-z][a-z0-9_]*")

# First and last day of the sales history the demo jobs replay.
HISTORY_START = date(2014, 4, 26)
REPLAY_TODAY = date(2016, 4, 24)


@dataclass(frozen=True)
class WeatherLocation:
    location_id: str
    state_id: str
    latitude: float
    longitude: float
    timezone: str


WEATHER_LOCATIONS = (
    WeatherLocation("los_angeles", "CA", 34.05, -118.24, "America/Los_Angeles"),
    WeatherLocation("houston", "TX", 29.76, -95.37, "America/Chicago"),
    WeatherLocation("milwaukee", "WI", 43.04, -87.91, "America/Chicago"),
)
