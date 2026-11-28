import time
from collections.abc import Callable
from datetime import date
from typing import Any
from urllib.parse import urlencode

import requests

from stockout_radar.config import WeatherLocation
from stockout_radar.ingest.windows import DateWindow

BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
DAILY_FIELDS = ("temperature_2m_max", "temperature_2m_min", "precipitation_sum")
MAX_DETAIL_CHARS = 200
HTTP_OK = 200
HTTP_TOO_MANY_REQUESTS = 429
HTTP_SERVER_ERROR = 500


class IngestError(Exception):
    """A request or payload from Open-Meteo that cannot be used."""

    def __init__(self, url: str, status: int | None, detail: str = ""):
        self.url = url
        self.status = status
        self.detail = detail[:MAX_DETAIL_CHARS]
        super().__init__(f"Open-Meteo ingest failed (status {status}) for {url}: {self.detail}")


def build_url(location: WeatherLocation, window: DateWindow) -> str:
    query = urlencode(
        [
            ("latitude", location.latitude),
            ("longitude", location.longitude),
            ("start_date", window.start.isoformat()),
            ("end_date", window.end.isoformat()),
            ("daily", ",".join(DAILY_FIELDS)),
            ("timezone", location.timezone),
        ],
        safe=",",
    )
    return f"{BASE_URL}?{query}"


def _is_retryable(status: int) -> bool:
    return status == HTTP_TOO_MANY_REQUESTS or status >= HTTP_SERVER_ERROR


def fetch_json(
    url: str,
    get: Callable[..., Any] = requests.get,
    retries: int = 3,
    backoff_s: float = 2.0,
    sleep: Callable[[float], None] = time.sleep,
    timeout_s: float = 30.0,
) -> dict:
    """GET `url` and parse the JSON body; `retries` is the total number of attempts."""
    for attempt in range(retries):
        try:
            response = get(url, timeout=timeout_s)
            status, detail = response.status_code, response.text
        except (requests.ConnectionError, requests.Timeout) as error:
            status, detail, response = None, str(error), None
        if response is not None and status == HTTP_OK:
            try:
                return response.json()
            except ValueError as error:
                raise IngestError(url, status, f"response is not JSON: {detail}") from error
        if status is not None and not _is_retryable(status):
            raise IngestError(url, status, detail)
        if attempt == retries - 1:
            raise IngestError(url, status, detail)
        sleep(backoff_s * 2**attempt)
    raise IngestError(url, None, "retries must be at least 1")


def last_date(payload: dict) -> date:
    """Check the daily arrays line up and return the latest day they cover."""
    daily = payload.get("daily")
    if not isinstance(daily, dict):
        raise IngestError("", None, "payload has no 'daily' object")
    arrays = [daily.get(name) for name in ("time", *DAILY_FIELDS)]
    if not all(isinstance(array, list) for array in arrays):
        raise IngestError("", None, "daily is missing time or a metric array")
    if len({len(array) for array in arrays}) != 1 or not arrays[0]:
        raise IngestError("", None, "daily arrays are empty or differ in length")
    return max(date.fromisoformat(day) for day in arrays[0])
