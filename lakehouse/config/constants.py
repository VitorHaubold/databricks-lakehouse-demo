from dataclasses import dataclass
from datetime import date

PROJECT = "stockout_radar"
ENVIRONMENTS = ("dev", "staging", "prod")
LAYERS = ("landing", "bronze", "silver", "gold", "ops")

# M5 day d_1184, d_1885 and d_1913.
HISTORY_START = date(2014, 4, 26)
BACKFILL_END = date(2016, 3, 27)
REPLAY_TODAY = date(2016, 4, 24)

STATE_NAMES = {"CA": "California", "TX": "Texas", "WI": "Wisconsin"}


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
