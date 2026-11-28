from dataclasses import dataclass
from datetime import date, timedelta

from stockout_radar.config import HISTORY_START


@dataclass(frozen=True)
class DateWindow:
    """An inclusive range of days."""

    start: date
    end: date


def next_windows(
    last_loaded: date | None,
    upper: date,
    first: date = HISTORY_START,
    max_days: int = 366,
) -> list[DateWindow]:
    """Consecutive windows of up to `max_days` days, from the day after `last_loaded` to `upper`."""
    start = first if last_loaded is None else last_loaded + timedelta(days=1)
    windows = []
    while start <= upper:
        end = min(start + timedelta(days=max_days - 1), upper)
        windows.append(DateWindow(start, end))
        start = end + timedelta(days=1)
    return windows


def landing_file(location_id: str, window: DateWindow) -> str:
    """Path of a window's file below the open_meteo landing volume."""
    return f"daily/{location_id}/{window.start.isoformat()}_{window.end.isoformat()}.json"
