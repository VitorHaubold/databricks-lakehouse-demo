# ingest

## Purpose
Open-Meteo archive client: date windows, request URLs, fetch with retries, payload checks. It knows nothing about Spark, files or where the watermark is stored; the `tasks` module does the I/O.

## Public entry
`__init__.py` exports:
- `DateWindow(start, end)`: frozen dataclass, an inclusive range of days.
- `next_windows(last_loaded, upper, first=HISTORY_START, max_days=366) -> list[DateWindow]`: consecutive windows from the day after `last_loaded` (or `first`) to `upper`; empty when caught up.
- `build_url(location, window) -> str`: archive API URL for one location and window.
- `landing_file(location_id, window) -> str`: `daily/<location_id>/<start>_<end>.json`, relative to the open_meteo landing volume.
- `fetch_json(url, get, retries, backoff_s, sleep, timeout_s) -> dict`: GET with retries; raises `IngestError`.
- `last_date(payload) -> date`: checks the daily arrays line up and returns the latest day.
- `IngestError(url, status, detail)`: a request or payload that cannot be used.

## Depends on
`config`.

## Must not
- Read environment variables or the clock directly (`get` and `sleep` are passed in).
- Write files or store the watermark.
- Import Spark or pandas, or touch tables.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Windows are up to 366 days; a run loops windows until caught up. | Two calls per location load the 730-day history; one file per window. |
| 2026-11-28 | `retries` is the total number of attempts (default 3), with sleeps of `backoff_s * 2**attempt` (2 s, 4 s). Retry on connection errors, timeouts, 429 and 5xx; other 4xx fail at once. | Transient failures heal; client errors never will. |
| 2026-11-28 | `IngestError` keeps at most 200 characters of the response body. | Readable job logs; no large HTML pages in error messages. |
