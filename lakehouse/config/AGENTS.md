# lakehouse.config

## Purpose
Settings and names: environment to catalog, schema, table, volume and checkpoint names, plus project constants (schemas, weather locations, history dates). It knows nothing about where its values come from; callers pass them in. Constants that only one source or mart uses live in that package, not here.

## Public entry
`__init__.py` exports:
- `catalog_for(env) -> str`: catalog name for `dev`, `staging` or `prod`; `ValueError` otherwise.
- `Names(catalog)`: frozen dataclass with `schema(schema)`, `table(schema, name)`, `volume(schema, volume)` and `checkpoint(stream)`. A schema is `landing`, `bronze`, `silver`, `conformed`, `ops` or the name of a datamart (any lowercase identifier, `^[a-z][a-z0-9_]*$`), with no project prefix (`dev_supply_chain.silver.sales_daily`); `ValueError` for an invalid name (uppercase, dots, spaces, empty). A mistyped but valid name is not caught here: the drift check in `dq_checks` reports its table as missing at run time.
- `WeatherLocation`, `WEATHER_LOCATIONS`: one weather location per state (used by `sources.m5` and `sources.open_meteo`).
- `ENVIRONMENTS`, `BASE_SCHEMAS` (the platform's five schemas; a mart adds its own with no edit here), `STATE_NAMES`: names and lookups.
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
| 2026-11-30 | `Names` checks a schema name with a pattern instead of a fixed list (DECISIONS #71). | A new datamart needs no edit in config; invalid names still raise, and a typo in a valid name shows up as a missing table in the drift check. |
