# lakehouse.config

## Purpose
Settings and names: environment to catalog, schema, table, volume and checkpoint names, plus project constants (schemas, weather locations, history dates). It knows nothing about where its values come from; callers pass them in. Constants that only one source or mart uses live in that package, not here.

## Public entry
`__init__.py` exports:
- `catalog_for(env) -> str`: catalog name for `dev`, `staging` or `prod`; `ValueError` otherwise.
- `Names(catalog)`: frozen dataclass with `schema(schema)`, `table(schema, name)`, `volume(schema, volume)` and `checkpoint(stream)`. Schemas are `landing`, `bronze`, `silver`, `conformed`, `stockout_risk` and `ops`, with no project prefix (`dev_supply_chain.silver.sales_daily`); `ValueError` for any other schema.
- `WeatherLocation`, `WEATHER_LOCATIONS`: one weather location per state (used by `sources.m5` and `sources.open_meteo`).
- `ENVIRONMENTS`, `SCHEMAS`, `STATE_NAMES`: names and lookups.
- `HISTORY_START`, `BACKFILL_END`, `REPLAY_TODAY`: M5 dates for d_1184, d_1885 and d_1913.

## Depends on
Nothing.

## Must not
- Read environment variables, files, Spark or the network.
- Import any other module of this repo.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Weather-location coordinates are city centers. | Documented assumption from DESIGN §7: M5 gives only the state, so one city per state stands in for its stores. |
