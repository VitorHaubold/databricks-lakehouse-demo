# Creating a module

A module is one folder under `lakehouse/` (shared platform), `sources/` (one source system) or `datamarts/` (one mart) holding everything for one feature: code, tests and its own `AGENTS.md`.

## Steps

1. Agree the module with Vitor (new modules are his call, see `AGENTS.md`).
2. Create the folder:
   ```
   <lakehouse|sources|datamarts>/<module>/
   ├── __init__.py      # the public entry: re-exports what other modules may use, nothing else
   ├── AGENTS.md        # from the template below
   ├── CLAUDE.md        # one line: @AGENTS.md
   ├── <feature>.py     # internal files, imported only inside the module
   └── tests/
       └── test_<behavior>.py
   ```
3. Add a row to the module map in the root `AGENTS.md`.
4. Add the module's allowed dependencies to the import-linter contracts in `pyproject.toml`.
5. Add a line to `docs/DECISIONS.md`.
6. Run `make check`.

## `AGENTS.md` template

```markdown
# <module>

## Purpose
One or two sentences: what this module does and what it knows nothing about.

## Public entry
`__init__.py` exports:
- `name(args) -> type`: what it does, in one line.

## Depends on
Modules from the module map, or "Nothing".

## Must not
- Things this module must never do (for example: call `dbutils`, read environment variables, touch another module's tables).

## Decisions
| Date | Decision | Reason |
|---|---|---|
```

## Non-Python areas

`sql/`, `infra/`, `frontend/` and `scripts/` are not modules, but each has its own `AGENTS.md` with the same sections where they apply (Purpose, Must not, Decisions) plus its commands.
