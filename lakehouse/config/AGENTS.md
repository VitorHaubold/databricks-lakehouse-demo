# lakehouse.config

## Purpose
Settings and names: the layer catalogs (`<env>_bronze|silver|gold|ops`), the namespaces a job gets, table ids resolved to full names, and the `ops` volume and checkpoint paths, plus project constants (weather locations, history dates). Every catalog name is built here; no other file spells a layer suffix. It knows nothing about where its values come from; callers pass them in. Constants that only one source or mart uses live in that package, not here.

## Public entry
`__init__.py` exports:
- `LAYERS`: `("bronze", "silver", "gold", "ops")`. `catalog(env, layer) -> str`: `<env>_<layer>`; `ValueError` for an unknown env or layer.
- `namespaces(env, domain, job, kind) -> dict[str, str]`: the job parameters by kind. `source`: `bronze` (`<env>_bronze.<job>`), `silver` (`<env>_silver.<domain>`), `ops` (`<env>_ops.<domain>`) and `landing` (`/Volumes/<env>_bronze/<job>/landing`). `conformed`: `silver`, `conformed` (`<env>_gold.<domain>`) and `ops`. `mart`: `silver`, `conformed`, `gold` (`<env>_gold.<job>`) and `ops`. `ValueError` for an unknown kind or an invalid domain or job.
- `bundle_namespaces(job, kind)`: the same keys with `${var.env}` and `${var.domain}` in place of the environment and domain, for the generated bundle files.
- `KINDS` (`source`, `conformed`, `mart`) and `kind_parameters(kind) -> tuple[str, ...]`: the parameter names a kind gets (the keys of `namespaces`); `ValueError` for an unknown kind.
- `table_id(parameter, job, table) -> str`: the id of a table named through a parameter: `silver.t`, `conformed.t`, `ops.t`, or `bronze.<job>.t` and `gold.<job>.t`; `ValueError` for another parameter (`landing`, `catalog`) or an invalid name.
- `resolve(env, domain, table_id) -> str`: `silver.t` is `<env>_silver.<domain>.t`, `conformed.t` is `<env>_gold.<domain>.t`, `ops.t` is `<env>_ops.<domain>.t`, `bronze.<job>.t` and `gold.<job>.t` are in the job's schema; `ValueError` otherwise. `bundle_resolve(table_id)`: the same in bundle form (`${var.env}_silver.${var.domain}.t`), for table triggers.
- `Names(namespace)` and `ops_names(env, domain)`: `Names` wraps one `<catalog>.<schema>` with `table(name)`, `volume(name)` and `checkpoint(stream)` (`/Volumes/<env>_ops/<domain>/checkpoints/<stream>`); `ops_names` gives the `ops.<domain>` one. `ValueError` for an invalid name (uppercase, dots, spaces, empty).
- `WeatherLocation`, `WEATHER_LOCATIONS`: one weather location per state (used by the demo jobs of the jobs repo).
- `ENVIRONMENTS`: `dev`, `staging`, `prod`.
- `HISTORY_START`, `REPLAY_TODAY`: the first and last day of the sales history the demo jobs replay.

## Depends on
Nothing.

## Must not
- Read environment variables, files, Spark or the network.
- Import any other module of this repo.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Weather-location coordinates are city centers. | Documented assumption from DESIGN §7: the sales data gives only the state, so one city per state stands in for its stores. |
| 2026-11-30 | `Names` checks a schema name with a pattern instead of a fixed list (DECISIONS #71). | A new datamart needs no edit in config; invalid names still raise, and a typo in a valid name shows up as a missing table in the drift check. |
| 2026-12-05 | Layer catalogs replace `<env>_<domain>`; `Names` wraps one namespace and `catalog_for` is gone (DECISIONS #94). | One place spells every catalog name, including the bundle-template form, so the generator and the tasks cannot drift apart. |
