# scripts

## Purpose
Repo scripts that run on a laptop, started by Make targets (`prepare_m5.py`, `generate_synthetic.py`, `plan_guard.py`, `sp_secrets.py`, `put_secrets.py` and `create_catalogs.py`). They are not packages: the Python packages never import them. Their tests live in `scripts/tests/`.

## Must not
- Commit data. M5 files and everything derived from them stay under the gitignored `data/`.
- Print secrets or environment variable values.
- Read `.env` directly. A script gets values from the environment that the Makefile or the caller provides.

## Commands
- `make data`: downloads the M5 files (needs `KAGGLE_API_TOKEN`) and runs `scripts/prepare_m5.py`, which writes the subset to `data/m5/`.
- `uv run python scripts/generate_synthetic.py --out-dir <dir> [--bad-rows k]`: the same layout and columns on synthetic data (2 stores, 3 items), plus Open-Meteo-shaped weather JSON; for tests and CI.
- `uv run python scripts/plan_guard.py PLAN_JSON [--allow-delete ADDRESS]...`: checks `terraform show -json` output (deletes, resource names, project tags, unknown resource types). Run by the `make tf-*` apply targets and CI before any apply; never skip it.
- `make sp-secrets [TARGETS=env|github|env,github]` (Vitor only): `scripts/sp_secrets.py` creates a 90-day OAuth secret per service principal and writes it to `.env` (app SP) and GitHub environment secrets (staging, prod). Never run it as an agent; tests use a fake CLI runner.
- `make source-secrets [ENVS=dev,staging,prod]` (Vitor only, after `make tf-platform`): `scripts/put_secrets.py` writes each source API key listed in its `SECRETS` (today `FRED_API_KEY` as `fred_api_key`) from the environment into every `supply_chain_<env>` scope, on stdin. Never run it as an agent; tests use a fake CLI runner.
- `make catalogs` (Vitor only, before `make tf-platform`): `scripts/create_catalogs.py` creates the three `<env>_supply_chain` catalogs with SQL (`CREATE CATALOG IF NOT EXISTS`) through the Statement API; the platform stack then imports them. Free Edition workaround, see `docs/LIMITATIONS_LOG.md`.
- `uv run pytest scripts/tests -q`: the scripts' tests.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | The Kaggle CLI runs through `uvx --with six kaggle==2.2.5`, not as a dependency (DECISIONS #29). | 2.2.5 forgets to declare `six`; only `make data` needs the CLI. |
| 2026-11-28 | Test inputs for `prepare_m5.py` are built in code (`tests/conftest.py`), not committed as CSV. | A file with 762 day columns is not hand-made; the code shows exactly what each test relies on. |
| 2026-11-28 | Unknown resource types fail the plan guard. | A new resource type forces a deliberate rule in `NAME_RULES` instead of slipping through unchecked. |
| 2026-11-28 | Secrets go to `gh secret set` on stdin, never argv. | argv is visible in process listings and shell history. |
