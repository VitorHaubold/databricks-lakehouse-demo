# lakehouse.config

## Purpose
Settings and names: the layer catalogs (`<env>_bronze|silver|gold|ops`), the namespaces a job gets by kind, table ids resolved to full names, and the `ops` volume and checkpoint paths, plus a few constants of the sample domain. Every catalog name is built here; no other file spells a layer suffix. It knows nothing about where values come from; callers pass them in.

## Public entry
`__init__.py` exports:
- `LAYERS`, `ENVIRONMENTS` (`dev`, `staging`, `prod`), `catalog(env, layer) -> str` (`<env>_<layer>`; `ValueError` for an unknown env or layer).
- `KINDS` (`source`, `conformed`, `mart`) and `kind_parameters(kind)`: the parameter names a kind gets.
- `namespaces(env, domain, job, kind) -> dict[str, str]`: the job parameters by kind. `source`: `bronze`, `silver`, `ops`, `landing`. `conformed`: `silver`, `conformed`, `ops`. `mart`: `silver`, `conformed`, `gold`, `ops`. `bundle_namespaces(job, kind)` is the same with `${var.env}` and `${var.domain}` for the generated bundle files.
- `table_id(parameter, job, table)`: the id of a table named through a parameter (`silver.t`, `conformed.t`, `ops.t`, `bronze.<job>.t`, `gold.<job>.t`); `ValueError` for another parameter.
- `resolve(env, domain, table_id) -> str`: the full table name; `bundle_resolve(table_id)` the bundle form, for table triggers.
- `Names(namespace)` and `ops_names(env, domain)`: one `<catalog>.<schema>` with `table(name)`, `volume(name)` and `checkpoint(stream)`. `ValueError` for an invalid name.
- `WeatherLocation`, `WEATHER_LOCATIONS`, `HISTORY_START`, `REPLAY_TODAY`: constants the sample domain's jobs use.

## Depends on
Nothing.

## Must not
- Read environment variables, files, Spark or the network.
- Import any other module of this repo, or `requests`, `pandas`, `pyspark`, `numpy`.
- Hold constants that only one job uses; those live in that job.

## Decisions
- Weather-location coordinates are city centers — the sales data gives only the state, so one city per state stands in for its stores.
- `Names` checks a schema name with a pattern instead of a fixed list — a new mart needs no edit in config; a typo in a valid name shows up as a missing table in the drift check.
- Layer catalogs (`<env>_<layer>`), with one place spelling every catalog name including the bundle form — the generator and the tasks cannot drift apart.

## Testing
`uv run pytest lakehouse/config -q`.
