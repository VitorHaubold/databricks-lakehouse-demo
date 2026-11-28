from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest
import requests

from stockout_radar.config import WEATHER_LOCATIONS
from stockout_radar.ingest import (
    DateWindow,
    IngestError,
    build_url,
    fetch_json,
    last_date,
)


class FakeResponse:
    def __init__(self, status_code=200, body=None, text=""):
        self.status_code = status_code
        self._body = body
        self.text = text

    def json(self):
        if self._body is None:
            raise ValueError("not json")
        return self._body


class FakeGet:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, url, timeout):
        self.calls.append((url, timeout))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeSleep:
    def __init__(self):
        self.calls = []

    def __call__(self, seconds):
        self.calls.append(seconds)


def _payload(**overrides):
    daily = {
        "time": ["2016-04-01", "2016-04-02", "2016-04-03"],
        "temperature_2m_max": [23.9, 26.5, 28.4],
        "temperature_2m_min": [7.7, 9.4, 10.7],
        "precipitation_sum": [0.0, 0.0, 0.0],
    }
    daily.update(overrides)
    return {"daily": daily}


def test_build_url_has_exact_daily_fields():
    los_angeles = WEATHER_LOCATIONS[0]
    url = build_url(los_angeles, DateWindow(date(2016, 4, 1), date(2016, 4, 3)))
    parsed = urlparse(url)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == (
        "https://archive-api.open-meteo.com/v1/archive"
    )
    query = parse_qs(parsed.query)
    assert list(query) == [
        "latitude",
        "longitude",
        "start_date",
        "end_date",
        "daily",
        "timezone",
    ]
    assert query["latitude"] == ["34.05"]
    assert query["longitude"] == ["-118.24"]
    assert query["start_date"] == ["2016-04-01"]
    assert query["end_date"] == ["2016-04-03"]
    assert query["daily"] == ["temperature_2m_max,temperature_2m_min,precipitation_sum"]
    assert query["timezone"] == ["America/Los_Angeles"]
    assert "/Los_Angeles" not in parsed.query


def test_fetch_retries_then_raises():
    get = FakeGet(FakeResponse(503), FakeResponse(503), FakeResponse(503))
    sleep = FakeSleep()
    with pytest.raises(IngestError) as error:
        fetch_json("https://example.test/x", get=get, sleep=sleep)
    assert len(get.calls) == 3
    assert sleep.calls == [2.0, 4.0]
    assert "503" in str(error.value)


def test_fetch_succeeds_after_429():
    get = FakeGet(FakeResponse(429), FakeResponse(200, {"ok": 1}))
    sleep = FakeSleep()
    assert fetch_json("https://example.test/x", get=get, sleep=sleep) == {"ok": 1}
    assert sleep.calls == [2.0]


def test_fetch_retries_connection_errors_and_timeouts():
    get = FakeGet(
        requests.ConnectionError("boom"), requests.Timeout("slow"), FakeResponse(200, {"ok": 1})
    )
    sleep = FakeSleep()
    assert fetch_json("https://example.test/x", get=get, sleep=sleep) == {"ok": 1}
    assert sleep.calls == [2.0, 4.0]


def test_fetch_no_retry_on_400():
    get = FakeGet(FakeResponse(400, text="bad"), FakeResponse(200, {"ok": 1}))
    sleep = FakeSleep()
    with pytest.raises(IngestError) as error:
        fetch_json("https://example.test/x", get=get, sleep=sleep)
    assert len(get.calls) == 1
    assert sleep.calls == []
    assert "400" in str(error.value)


def test_fetch_passes_timeout():
    get = FakeGet(FakeResponse(200, {"ok": 1}))
    fetch_json("https://example.test/x", get=get, sleep=FakeSleep(), timeout_s=7.0)
    assert get.calls == [("https://example.test/x", 7.0)]


def test_fetch_rejects_non_json():
    get = FakeGet(FakeResponse(200, None, text="<html>oops</html>"))
    with pytest.raises(IngestError):
        fetch_json("https://example.test/x", get=get, sleep=FakeSleep())


def test_error_message_truncates_long_bodies():
    get = FakeGet(FakeResponse(400, text="x" * 5000))
    with pytest.raises(IngestError) as error:
        fetch_json("https://example.test/x", get=get, sleep=FakeSleep())
    assert len(str(error.value)) < 400


def test_parse_rejects_ragged_arrays():
    with pytest.raises(IngestError):
        last_date(_payload(precipitation_sum=[0.0, 0.0]))


def test_parse_rejects_missing_or_empty_fields():
    with pytest.raises(IngestError):
        last_date({"error": True, "reason": "limit"})
    with pytest.raises(IngestError):
        last_date({"daily": {"time": ["2016-04-01"], "temperature_2m_max": [1.0]}})
    empty = {k: [] for k in _payload()["daily"]}
    with pytest.raises(IngestError):
        last_date({"daily": empty})


def test_last_date():
    assert last_date(_payload()) == date(2016, 4, 3)
