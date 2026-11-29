# sources.open_meteo

## Purpose
Everything for the Open-Meteo weather source, from the API to silver: the archive client (date windows, request URLs, fetch with retries, payload checks), the bronze source definition, the `weather_daily` transform, its silver table spec and rules, and the tasks `ingest_weather`, `bronze_weather` and `silver_weather_daily`. `client.py` and `windows.py` know nothing about Spark, files or where the watermark is stored; `tasks.py` does the I/O. It knows nothing about M5 or any mart.

The source also owns its job `source_open_meteo` (`job.yml`, paths relative to the file) and `sql/98_comments.sql` and `sql/99_tags.sql` (tasks `open_meteo_comments`, `open_meteo_tags`, Databricks only): the bronze table comments, and tags of `open_meteo_daily`, `weather_daily` and the ops table `ingest_watermarks`. The orchestrator runs the job after `source_m5`, because `ingest_weather` reads the latest M5 sales date.

## Public entry
`__init__.py` exports:
- `TASKS`: `dict[str, Callable[[TaskContext], int]]` with `ingest_weather`, `bronze_weather`, `silver_weather_daily`.
- `ingest_weather(ctx, get=requests.get) -> int`: also exported so cross-module Spark tests can inject a fake HTTP `get`.
- `DECLARED`: the columns of the source's bronze, silver and ops (`ingest_watermarks`) tables, keyed `schema.table`, read by `dq_checks` (`declared.py`).
- `SOURCES`, `KEYS`, `RULES`, `TABLES`: the `open_meteo_daily` bronze source, and the merge keys, rules and table spec of `weather_daily`.
- `weather_daily(bronze_weather) -> DataFrame`: one row per day of the daily arrays; `state_id` from `WEATHER_LOCATIONS`.
- `DateWindow(start, end)`: frozen dataclass, an inclusive range of days.
- `next_windows(last_loaded, upper, first=HISTORY_START, max_days=366) -> list[DateWindow]`: consecutive windows from the day after `last_loaded` (or `first`) to `upper`; empty when caught up.
- `build_url(location, window) -> str`: archive API URL for one location and window.
- `landing_file(location_id, window) -> str`: `daily/<location_id>/<start>_<end>.json`, relative to the open_meteo landing volume.
- `fetch_json(url, get, retries, backoff_s, sleep, timeout_s) -> dict`: GET with retries; raises `IngestError`.
- `last_date(payload) -> date`: checks the daily arrays line up and returns the latest day.
- `IngestError(url, status, detail)`: a request or payload that cannot be used.

## Depends on
`lakehouse.config`, `lakehouse.bronze`, `lakehouse.quality`, `lakehouse.silver`, `lakehouse.runtime`.

## Must not
- Import `sources.m5`, any mart or `lakehouse.tasks`.
- In `client.py` and `windows.py`: read environment variables or the clock directly (`get` and `sleep` are passed in), write files or store the watermark, import Spark or pandas, or touch tables.
- Read environment variables or job parameters in `tasks.py` beyond the `TaskContext`.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Windows are up to 366 days; a run loops windows until caught up. | Two calls per location load the 730-day history; one file per window. |
| 2026-11-28 | `retries` is the total number of attempts (default 3), with sleeps of `backoff_s * 2**attempt` (2 s, 4 s). Retry on connection errors, timeouts, 429 and 5xx; other 4xx fail at once. | Transient failures heal; client errors never will. |
| 2026-11-28 | `IngestError` keeps at most 200 characters of the response body. | Readable job logs; no large HTML pages in error messages. |
| 2026-11-28 | `ingest_weather` writes landing files with plain file I/O and moves the watermark after each file. | Volumes are FUSE-mounted, so no `dbutils` is needed; a later failure keeps earlier progress. |
