# Stockout Radar v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build milestones M0–M9 of `docs/DESIGN.md`: a Databricks lakehouse (Terraform, an Asset Bundle job, GitHub Actions) that answers "which stores risk running out of item X next week, and why?", read by a local Next.js app through a service principal.

**Architecture:** Python modules in `src/stockout_radar/` (config, ingest, bronze, quality, silver, simulation, tasks) are built into one wheel. A single job entry point, `tasks.main`, runs every PySpark task on serverless jobs compute. Gold is plain SQL files in `sql/gold/`, run as SQL tasks on the warehouse. Terraform has five stacks under `infra/` with S3 state. The app in `frontend/` calls Databricks only from server code.

**Tech Stack:** Python 3.12, uv (`uv_build` backend), PySpark + delta-spark (local tests only), pandas, requests; Terraform ≥ 1.10 (aws + databricks providers); Databricks CLI ≥ 1.28 and Asset Bundles; GitHub Actions; Next.js (App Router, TypeScript), `@databricks/sql`, Vitest.

**Spec:** `docs/DESIGN.md` (build spec), `docs/NAMING.md`, `AGENTS.md` (repo rules). Executors read all three. The artifacts listed in `prep/HANDOFF.md` §2 mirror the spec.

## Global Constraints

- Names exactly as `docs/NAMING.md`: catalogs `<env>_supply_chain`; schemas `stockout_radar_landing|bronze|silver|gold|ops`; groups `supply_chain_engineers`, `supply_chain_analysts`; SPs `sp_stockout_radar_staging|prod|app`; AWS `stockout-radar-*`; job `stockout_radar_pipeline`; tasks `<layer>_<entity>` or a verb.
- Columns: snake_case, `_id`, `_key`, `_date`, `_ts`, `is_`, unit suffixes; technical columns start with `_`; simulated rows have `data_source = 'SIMULATED'`.
- Modules: one public entry (`__init__.py`); allowed dependencies come from the AGENTS.md module map; only `tasks` reads argv, `dbutils` or environment variables; no `utils/`, `helpers/` or `common/` folders; files ≤ 300 lines.
- Tests: through each module's public entry, written from acceptance criteria; mock only HTTP, the clock and Databricks APIs; module tests in `<module>/tests/`, cross-module tests in `tests/spark/`; no M5 data in the repo.
- Free Edition: serverless only; `trigger(availableNow=True)` on every stream; ≤ 5 tasks running at once; small data; a new limit gets a `docs/LIMITATIONS_LOG.md` row with the exact error text.
- AWS: S3 (SSE-S3), IAM, Budgets and SNS only; every resource named `stockout-radar-*` and tagged `Project=stockout-radar`, `ManagedBy=terraform`, `Repo=<owner>/stockout-radar` through `default_tags`; reuse an existing GitHub OIDC provider with `create_github_oidc_provider = false`.
- Secrets: never in git, Terraform state, logs or chat. Agents never read `.env`, `~/.aws/*`, `~/.databrickscfg` or `~/.kaggle/*`, and never print environment variables. SP secrets come only from `scripts/sp_secrets.py`.
- Agents never run `terraform apply|destroy|import|state`, `make tf-bootstrap|tf-aws|tf-platform|tf-project|sp-secrets|teardown`, `git push`, or staging and prod deploys. They print the command for Vitor.
- Commits: Conventional Commits (`type(scope): summary`, see `AGENTS.md` Conventions), small, authored by Vitor only; no `Co-Authored-By` or AI attribution trailers. Trunk-based: `main` only; environments are bundle targets, not branches. One branch per milestone (`m0-tooling`, `m1-data`, …). After Vitor's "ok", `git merge --ff-only` into local `main`.
- Docs change in the same commit as the behavior. Decisions (stack, schemas, naming, identities, dependencies, check limits) get a row in `docs/DECISIONS.md` in the same commit.
- Docs quote only numbers measured in this repo; otherwise `<!-- measured in Mn -->` placeholders.
- No workspace URL, account ID, ARN or email in committed files. `databricks.yml` has no `host`; the CLI profile or the environment provides it.

## Execution

Approved 2026-11-28. The main session (Opus, high) coordinates and verifies. Well-defined tasks go to one subagent at a time (Sonnet medium–xhigh by default, Opus medium at most), never in parallel. The coordinator checks each result (tests, `make check`, diff) before the next dispatch. Graphify is deferred: revisit after M5.

## Review Focus

1. **Re-running with no new files must change nothing.** Bronze streams ingest 0 rows. Silver MERGE writes no new Delta version when it re-reads identical rows. Simulation output is byte-identical. Pinned by `test_rerun_is_idempotent` (Task 5.4) and `test_merge_skips_unchanged_rows` (Task 5.2).
2. **A series with zero or constant demand** (std = 0, forecast = 0) must not divide by zero or return NULL `p_stockout`. Pinned by `test_risk_zero_std_and_zero_forecast` (Task 6.2).
3. **The weekly feed replays a day the backfill already holds, or the same key twice in one batch.** The latest `_ingest_ts` wins and the row count stays at one row per key. Pinned by `test_feed_overrides_backfill_and_dedupes` (Task 5.2).
4. **Adding a week of sales must not rewrite simulated history**: the simulation for days 1..n is a prefix of the one for days 1..n+7. Pinned by `test_extending_sales_keeps_history` (Task 1.3).
5. **Open-Meteo returns 429/5xx, or a payload whose daily arrays differ in length.** Retries with backoff, then a clear failure; the watermark does not advance on a failure. Pinned by `test_fetch_retries_then_raises` and `test_parse_rejects_ragged_arrays` (Task 4.2), and by `test_watermark_unchanged_on_failure` (Task 4.4).

---

## Before M0: decisions and steps for Vitor

### A. Adjustments (all approved by Vitor on 2026-11-28; none re-opens the design)

| # | Adjustment | Why |
|---|---|---|
| A1 | The DAG runs `ingest_weather` **after** `silver_sales_daily`, not first. | Weather is fetched "up to the latest loaded sales date" (DESIGN §7). That date exists only after silver sales load. Running it first would leave weather one week behind. |
| A2 | Weather windows are up to **366 days**; one run loops windows until it catches up (≤ 3 calls per city). | A strict 90-day window per run would take 9 runs to load 730 days. |
| A3 | Staging and prod SPs also get **CAN_USE on the warehouse**. | Their jobs `run_as` the SP, and the gold SQL tasks run on the warehouse. Without it the job fails. |
| A4 | Gold row counts are asserted **inside `dq_checks`** (rows at the latest as-of = series in silver). `deploy.yml` checks the run result. | No extra script; the same check protects every environment, not only CI. |
| A5 | Table comments live in the DDL. Unity Catalog tags for all layers live in `sql/gold/99_tags.sql`, the last gold task. | `SET TAGS` is Databricks-only, so the local Spark tests run files 01–09 and skip 99. |
| A6 | `make teardown` destroys the three project stacks and `aws/main`. For the shared platform stack and the bootstrap bucket it prints the manual steps. | Catalogs have `prevent_destroy`, and other repos may share them. The README line changes to say this. |
| A7 | `.env.example` default `STOCKOUT_RADAR_ENV=prod`. | The app SP has grants only in prod (DESIGN §5), so `dev` would fail on the first query. |
| A8 | Bronze lands CSV columns **as strings**, so bad values reach silver and quarantine instead of failing the stream. | "As landed" bronze, and a quarantine count that can be tested. |
| A9 | The bundle finds the warehouse with a variable `lookup` by name ("Serverless Starter Warehouse"). | No warehouse ID is needed for dev deploys; CI gets the ID from a secret. |
| A10 | Failure emails go to a bundle variable `notification_email` (local: `TF_VAR_alert_email`; CI: a new repository secret `ALERT_EMAIL`). | In staging and prod the deployer is an SP with no mailbox, and the email must not be committed. |

### B. New packages and tools (approved 2026-11-28; each gets a DECISIONS row in the task that adds it)

- Python runtime (in the wheel; already present on serverless): `requests`, `pandas`, `numpy`.
- Python dev group: `pytest`, `ruff`, `import-linter`, `vulture`, `deptry`, `pyspark` 4.0.x, `delta-spark` 4.0.x, `pyarrow`, `databricks-sdk` (the `dbutils` import, used only on Databricks).
- Run through `uvx`, not project dependencies: `kaggle` (for `make data`), `pre-commit` (already installed).
- Frontend: `next`, `react`, `react-dom`, `@databricks/sql`, `server-only`. Dev: `typescript`, `@types/node`, `@types/react`, `@types/react-dom`, `eslint`, `eslint-config-next`, `vitest`.
- GitHub Actions, pinned by SHA: `actions/checkout`, `astral-sh/setup-uv`, `actions/setup-java`, `actions/setup-node`, `hashicorp/setup-terraform`, `aws-actions/configure-aws-credentials`, `databricks/setup-cli`, `gitleaks/gitleaks-action` (or the gitleaks binary).

### C. Initial check limits (approved 2026-11-28; changing them later needs Vitor's OK)

ruff `line-length = 100`, `target-version = "py312"`, rules `E,F,W,I,B,UP,SIM,C90,PL,RUF`, `max-complexity = 10`, pylint `max-args = 6`, `max-branches = 12`, `max-statements = 50`. File length ≤ 300 lines for `*.py *.ts *.tsx *.sql *.tf`. vulture `min_confidence = 80`. deptry ignores `DEP004` for `pyspark`, `delta_spark` and `databricks.sdk` (Databricks provides them at runtime). pytest markers: `spark` (local Spark suite).

### D. Vitor's steps before M0 (done 2026-11-28)

```bash
sudo apt-get install -y libatomic1     # Node 26 needs it on Ubuntu 24.04; `node --version` fails without it
node --version                         # expect v26.x
```

The README's Linux install line gets `libatomic1` in M9.

---

## File map

| Path | Responsibility | Milestone |
|---|---|---|
| `pyproject.toml`, `uv.lock` | Package, deps, ruff, import-linter, vulture, deptry, pytest config | M0 |
| `Makefile` | Every README command | M0, grows |
| `.github/workflows/ci.yml`, `deploy.yml` | CI checks; staging and prod deploys | M0 skeleton, M8 |
| `src/stockout_radar/config/` | Names per environment, constants (locations, dates) | M0 |
| `src/stockout_radar/simulation/` | Pure pandas (s, S) simulation | M1 |
| `src/stockout_radar/ingest/` | Open-Meteo windows, URL, fetch with retries, payload checks | M4 |
| `src/stockout_radar/bronze/` | Source specs and availableNow streams to bronze | M4 |
| `src/stockout_radar/quality/` | Rules, quarantine split, reconciliation, run evaluation, ops DDL | M5 |
| `src/stockout_radar/silver/` | Transforms, streaming MERGE, silver DDL | M5 |
| `src/stockout_radar/tasks/` | CLI dispatcher, one function per job task, pipeline_runs, task values | M4–M6 |
| `sql/gold/01…09_*.sql`, `98_comments.sql`, `99_tags.sql` | Gold star schema, forecast, risk, view, governance | M6 |
| `sql/analysis/*.sql` | Demo questions | M6 |
| `scripts/prepare_m5.py`, `generate_synthetic.py` | M5 subset and synthetic data | M1 |
| `scripts/plan_guard.py` | Terraform plan checks | M2 |
| `scripts/sp_secrets.py` | SP OAuth secrets into `.env` and GitHub | M3 |
| `scripts/tests/` | Tests for the scripts | M1–M3 |
| `infra/aws/bootstrap`, `infra/aws/main` | State bucket; OIDC role, budget, SNS | M2 |
| `infra/databricks/platform`, `project`, `account` | Catalogs, groups, SPs, warehouse; schemas, volumes, grants; code-only account setup | M3 |
| `databricks.yml`, `resources/stockout_radar_pipeline.job.yml` | Bundle targets, job, permissions | M4–M6 |
| `tests/spark/` | Local PySpark + Delta pipeline tests on synthetic data | M5–M6 |
| `frontend/` | Next.js app | M7 |
| `docs/RUNBOOK.md` | Operate, debug, recover | M9 |
| `AGENTS.md` + `CLAUDE.md` in each module and in `sql/`, `infra/`, `frontend/`, `scripts/` | Local rules | With each folder |

---

## M0 · Tooling (branch `m0-tooling`)

### Task 0.1: Sync docs and artifacts with the approved adjustments

**Files:**
- Modify: `docs/DESIGN.md` (§7 weather window, §8 DAG order, §5 warehouse grants, §9 dq row counts), `docs/DECISIONS.md` (one row per adjustment A1–A10), `README.md` (teardown line), `.env.example` (A7)
- Artifacts: Claude Doc (Summary §8 and Detailed §6, §8, §12), `prep/artifacts/architecture.html`, `prep/artifacts/application.html`

- [ ] **Step 1:** Apply A1–A10 to the docs above (A10 also adds `ALERT_EMAIL` to the README secrets table).
- [ ] **Step 2:** Fix artifact drift found while planning. The architecture page "Repository" section still shows `tests/unit/`, `docs/adr/`, `ARCHITECTURE`/`COST_AND_SAFETY` docs, "Conventional Commits", a `report` Make target and "config: settings from env". The Ops table says "dashboard's health tile". The Detailed tab mentions a "Databricks PAT", an `Owner` tag, ADRs and "teardown destroys aws/main only". Make all of these match `AGENTS.md` and the README.
- [ ] **Step 3:** Republish the two HTML pages to their existing URLs (`Artifact` read, then publish with `url`) and edit the Claude Doc in place.
- [ ] **Step 4: Commit:** `git commit -m "Align design docs with implementation plan adjustments"`

### Task 0.2: Python package, checks and `make check`

**Files:**
- Create: `pyproject.toml`, `Makefile`, `src/stockout_radar/__init__.py` (empty), `src/stockout_radar/config/{__init__.py,names.py,constants.py,AGENTS.md,CLAUDE.md}`, `src/stockout_radar/config/tests/test_names.py`
- Modify: `.pre-commit-config.yaml` (add a local `make check` hook: `pass_filenames: false`, `always_run: true`), `AGENTS.md` (module map: `config` → exists), `docs/DECISIONS.md` (rows: Python deps and check limits from section C)

**Interfaces (Produces), all exported from `stockout_radar.config`:**
- `PROJECT = "stockout_radar"`, `ENVIRONMENTS = ("dev", "staging", "prod")`, `LAYERS = ("landing", "bronze", "silver", "gold", "ops")`
- `catalog_for(env: str) -> str`: returns `f"{env}_supply_chain"`; raises `ValueError` for an unknown env.
- `@dataclass(frozen=True) class Names: catalog: str` with:
  - `schema(layer: str) -> str` → `"<catalog>.stockout_radar_<layer>"` (`ValueError` for an unknown layer)
  - `table(layer: str, name: str) -> str` → `"<catalog>.stockout_radar_<layer>.<name>"`
  - `volume(layer: str, volume: str) -> str` → `"/Volumes/<catalog>/stockout_radar_<layer>/<volume>"`
  - `checkpoint(stream: str) -> str` → `volume("ops", "checkpoints") + "/" + stream`
- `@dataclass(frozen=True) class WeatherLocation: location_id: str; state_id: str; latitude: float; longitude: float; timezone: str`
- `WEATHER_LOCATIONS: tuple[WeatherLocation, ...]` = `los_angeles` CA 34.05 −118.24 `America/Los_Angeles`; `houston` TX 29.76 −95.37 `America/Chicago`; `milwaukee` WI 43.04 −87.91 `America/Chicago`
- `STATE_NAMES = {"CA": "California", "TX": "Texas", "WI": "Wisconsin"}`
- `HISTORY_START = date(2014, 4, 26)` (d_1184), `BACKFILL_END = date(2016, 3, 27)` (d_1885), `REPLAY_TODAY = date(2016, 4, 24)` (d_1913)

- [ ] **Step 1: Write the failing tests** in `config/tests/test_names.py`:

```python
def test_catalog_per_environment():
    assert catalog_for("prod") == "prod_supply_chain"
    with pytest.raises(ValueError):
        catalog_for("test")

def test_fully_qualified_names():
    n = Names("dev_supply_chain")
    assert n.table("gold", "fact_stockout_risk") == "dev_supply_chain.stockout_radar_gold.fact_stockout_risk"
    assert n.volume("landing", "m5") == "/Volumes/dev_supply_chain/stockout_radar_landing/m5"
    assert n.checkpoint("m5_sales_feed") == "/Volumes/dev_supply_chain/stockout_radar_ops/checkpoints/m5_sales_feed"
    with pytest.raises(ValueError):
        n.schema("platinum")

def test_every_state_has_one_weather_location():
    assert sorted(l.state_id for l in WEATHER_LOCATIONS) == sorted(STATE_NAMES)
```

- [ ] **Step 2:** Write `pyproject.toml` with `[build-system] requires = ["uv_build"]`, `requires-python = ">=3.12,<3.13"`, runtime deps `requests`, `pandas`, `numpy`, `[dependency-groups] dev = [...]` (section B), the section C configs (Task 4.4 adds `[project.scripts] stockout-radar-task = "stockout_radar.tasks:main"`), and `[tool.importlinter]` with one `forbidden` contract per module from the AGENTS.md module map plus "no module imports `stockout_radar.tasks`". Then run `uv sync`.
- [ ] **Step 3:** Run `uv run pytest src/stockout_radar/config -q`. Expected: FAIL (`ImportError`).
- [ ] **Step 4:** Implement `config/names.py` and `config/constants.py`; `__init__.py` re-exports them. Write `config/AGENTS.md` from `docs/MODULE_TEMPLATE.md` (Must not: read env vars, files or Spark).
- [ ] **Step 5:** Write the `Makefile`. `SHELL := bash`. A `require-%` helper fails with "Load .env first: set -a; source .env; set +a" when a variable is empty. The Makefile never `include`s `.env`. Targets now:
  - `setup`: `uv sync`, `pre-commit install`, then `npm install` in `frontend/` if it exists
  - `lint`: `uv run ruff check .`, `uv run ruff format --check .`, and a line-count loop over `git ls-files '*.py' '*.ts' '*.tsx' '*.sql' '*.tf'` that fails above 300
  - `imports`: `uv run lint-imports`
  - `unused`: `uv run vulture src scripts`, `uv run deptry src`
  - `test`: `uv run pytest -m "not spark" -q`
  - `test-spark`: `uv run pytest -m spark -q`
  - `check`: `lint imports unused test`
  - `tf-check`: a placeholder that M2 fills in
- [ ] **Step 6:** Run `make check`. Expected: all green, under 60 s. Run `time make check` and note the seconds.
- [ ] **Step 7: Commit:** `git commit -m "Add Python tooling, config module and make check"`

### Task 0.3: CI skeleton

**Files:** Create `.github/workflows/ci.yml`. Modify `docs/DECISIONS.md` (Actions pinned by SHA).

- [ ] **Step 1:** Look up the SHA of each action's latest release tag with `gh api repos/<owner>/<action>/commits/<tag> --jq .sha`, and note the tag in a comment next to each `uses:`.
- [ ] **Step 2:** Write `ci.yml`. It runs on `pull_request` and on `push` to `main`, with `permissions: contents: read` and a `concurrency` group per ref. Job `python`: checkout (`fetch-depth: 0`), setup-uv, `uv sync --frozen`, `make check`. Job `gitleaks`: full-history scan with `.gitleaks.toml`.
- [ ] **Step 3:** Validate the syntax locally: `uvx --from check-jsonschema check-jsonschema --builtin-schema vendor.github-workflows .github/workflows/ci.yml`. Expected: `ok`.
- [ ] **Step 4: Commit:** `git commit -m "Add CI workflow skeleton"`

**M0 acceptance (show Vitor):** `make check` output and its time; pre-commit runs `make check` on a test commit; `ci.yml` validates.

---

## M1 · Data and simulation core (branch `m1-data`)

### Task 1.1: `scripts/prepare_m5.py`

**Files:** Create `scripts/prepare_m5.py`, `scripts/AGENTS.md`, `scripts/CLAUDE.md`, `scripts/tests/test_prepare_m5.py`, `tests/fixtures/m5_mini/{sales_train_evaluation.csv,calendar.csv,sell_prices.csv}` (hand-made: 2 stores, 4 FOODS_3 items, 1 HOBBIES item, days d_1180–d_1945). Modify the `Makefile` (`data` target).

**Interfaces (Produces):**
- `subset(sales: pd.DataFrame, calendar: pd.DataFrame, prices: pd.DataFrame, top_n: int = 150) -> dict[str, pd.DataFrame]`. Keys: `sales_wide`, `feed_week_1` … `feed_week_4`, `calendar`, `sell_prices`, `holdout`.
- `main(argv: list[str] | None = None) -> int` with `--raw-dir` (default `data/m5/raw`) and `--out-dir` (default `data/m5`).
- Output layout (Task 4.5's upload relies on it): `data/m5/landing/sales_wide/sales_wide.csv`, `data/m5/feed/week=<n>/sales_feed_week_<n>.csv`, `data/m5/landing/calendar/calendar.csv`, `data/m5/landing/sell_prices/sell_prices.csv`, `data/m5/holdout/sales_holdout.csv`.

Rules from the spec: department `FOODS_3`; all stores; top `top_n` items by total units over `d_1184…d_1913` summed across stores; wide columns `id,item_id,dept_id,cat_id,store_id,state_id,d_1184…d_1885`; feed week n covers `d_(1886+7(n−1))…d_(1892+7(n−1))` as `store_id,item_id,date,units`; calendar rows `d_1184…d_1941`; prices filtered to the subset's store × item and the calendar's `wm_yr_wk` range; holdout `d_1914…d_1941` in long form. Rows sorted by `store_id, item_id[, date]`, so the output is byte-identical between runs.

- [ ] **Step 1: Write the failing tests** (fixture top_n = 3):

```python
def test_subset_shapes(m5_mini):
    out = subset(*m5_mini, top_n=3)
    assert list(out["sales_wide"].columns[:6]) == ["id","item_id","dept_id","cat_id","store_id","state_id"]
    assert out["sales_wide"].columns[6] == "d_1184" and out["sales_wide"].columns[-1] == "d_1885"
    assert len(out["sales_wide"]) == 2 * 3                       # stores × top items
    assert set(out["sales_wide"]["dept_id"]) == {"FOODS_3"}
    assert [len(out[f"feed_week_{n}"]) for n in range(1, 5)] == [2 * 3 * 7] * 4
    assert out["feed_week_1"]["date"].min() == "2016-03-28" and out["feed_week_4"]["date"].max() == "2016-04-24"
    assert out["calendar"]["d"].iloc[0] == "d_1184" and out["calendar"]["d"].iloc[-1] == "d_1941"

def test_top_items_ranked_by_units_in_window(m5_mini): ...   # the fixture item with the most units outside the window is excluded

def test_output_is_deterministic(m5_mini, tmp_path):          # main() twice → identical file bytes
```

- [ ] **Step 2:** Run `uv run pytest scripts/tests/test_prepare_m5.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement `subset` and `main` (pandas; `main` prints each file's rows and size in MB).
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5:** Add the `data` target. It runs `uvx kaggle competitions download -c m5-forecasting-accuracy -p data/m5/raw`, unzips, then `uv run python scripts/prepare_m5.py`. It requires `KAGGLE_API_TOKEN`.
- [ ] **Step 6: Commit:** `git commit -m "Add M5 subset preparation script"`

### Task 1.2: `scripts/generate_synthetic.py`

**Files:** Create `scripts/generate_synthetic.py`, `scripts/tests/test_generate_synthetic.py`.

**Interfaces (Produces):** `main(argv) -> int` with `--out-dir`, `--stores CA_1,TX_1` (default), `--items 3`, `--seed 7`, `--bad-rows 0`. It writes the same layout and columns as Task 1.1, using the real d-codes and dates (`d_1184…d_1941`). It also writes Open-Meteo-shaped JSON for each store's state at `open_meteo/daily/<location_id>/<start>_<end>.json` (same file names as `ingest.landing_file`), so local tests skip the API. `--bad-rows k` writes k invalid rows into `feed/week=1`, cycling through three kinds: negative `units`, empty `item_id`, unknown store `ZZ_9`. It prints `bad_rows=k`.

- [ ] **Step 1: Write the failing tests:** `test_same_columns_as_prepare_m5` (header lists equal those from Task 1.1's fixture run); `test_deterministic_for_seed`; `test_bad_rows_count` (for `--bad-rows 5`, exactly 5 feed rows fail `units >= 0 and item_id != '' and store_id in stores`).
- [ ] **Step 2:** Run them. Expected: FAIL. **Step 3:** Implement. **Step 4:** Run them. Expected: PASS.
- [ ] **Step 5: Commit:** `git commit -m "Add synthetic M5-shaped data generator"`

### Task 1.3: `simulation` module

**Files:** Create `src/stockout_radar/simulation/{__init__.py,policy.py,AGENTS.md,CLAUDE.md}` and `simulation/tests/test_simulation.py`. Modify `AGENTS.md` (map: exists) and `docs/DECISIONS.md` (the simulation parameters).

**Interfaces (Produces), from `stockout_radar.simulation`:**
- `@dataclass(frozen=True) class SimParams: review_weekday: int = 0` (Monday), `lead_time_days: tuple[int, int] = (2, 5)`, `delay_probability: float = 0.05`, `delay_days: tuple[int, int] = (3, 7)`, `safety_z: float = 1.0`, `window_days: int = 28`
- `simulate_inventory(sales: pd.DataFrame, params: SimParams = SimParams()) -> pd.DataFrame`. Input: one series with `store_id, item_id, sales_date (date), units_sold (int)`, any order. Output columns, in order: `store_id, item_id, inventory_date, opening_units, received_units, sold_units, lost_sales_units, closing_units, data_source`.
- `simulate_purchase_orders(sales, params) -> pd.DataFrame`. Columns: `po_id, store_id, item_id, order_date, qty_ordered, expected_arrival_date, actual_arrival_date, is_delayed, data_source`.
- `INVENTORY_SCHEMA: str`, `PURCHASE_ORDER_SCHEMA: str`: Spark DDL strings for `applyInPandas` (ints `INT`, dates `DATE`, `is_delayed BOOLEAN`, strings `STRING`).

Algorithm (the spec fixes the policy; these are the decisions the implementer cannot make alone):
- Seed = `zlib.crc32(f"{store_id}|{item_id}".encode())`; `rng = numpy.random.default_rng(seed)`.
- Lead time `L` is drawn once per series: `rng.integers(lo, hi + 1)`.
- On a day t: mean and std (population, `ddof=0`) of `units_sold` over the previous `window_days` days (expanding before day 28; mean 0 and std 0 on day 0). Then `s = ceil(mean·(7+L) + z·std·sqrt(7+L))` (the reorder point covers the review period plus the lead time) and `S = s + ceil(mean·7)`. (Changed in M1: the first version sized s for the lead time only and lost 19% of demand.)
- Day 0 opening = `S` computed from day 0's first 7 days of sales (the warm start; documented as such).
- Each day: `opening = previous closing`; `received` = qty of POs whose `actual_arrival_date == t`; `available = opening + received`; `sold = min(demand, available)`; `lost = demand − sold`; `closing = available − sold`.
- On `review_weekday`: position = closing + open on-order qty. If position ≤ s, order `S − position` (only if > 0). `expected = t + L`. A delay draw `rng.random() < p` adds `rng.integers(3, 8)` days to `actual`. The rng is called in the same order every run, so a longer input keeps every earlier draw.
- `po_id = f"{store_id}_{item_id}_{order_date:%Y%m%d}"`; `data_source = "SIMULATED"`.

- [ ] **Step 1: Write the failing tests:**

```python
def test_inventory_balances_every_day(series):          # opening + received - sold == closing; closing >= 0; sold + lost == demand
def test_deterministic_per_series(series):              # two calls → frames equal
def test_different_series_get_different_draws(two_series)
def test_extending_sales_keeps_history(series):         # simulate(first n days) == simulate(n + 7 days)[:n], both outputs
def test_orders_only_on_review_day(series):             # every order_date.weekday() == 0
def test_delay_marks_late_arrivals(series_long):        # is_delayed == (actual > expected); delay in 3..7 days
def test_zero_demand_series_never_orders_or_loses(zero_series)
def test_labels_simulated(series):                      # set(data_source) == {"SIMULATED"} in both outputs
```

- [ ] **Step 2:** Run `uv run pytest src/stockout_radar/simulation -q`. Expected: FAIL.
- [ ] **Step 3:** Implement `policy.py` (one internal `_run(sales, params) -> tuple[list, list]` shared by both public functions) and re-export from `__init__.py`.
- [ ] **Step 4:** Run the tests again. Expected: PASS. Then `make check`.
- [ ] **Step 5: Commit:** `git commit -m "Add inventory simulation core"`

**M1 acceptance:** Vitor accepts the Kaggle rules and runs `make data`; I show the printed row counts (1,500 wide rows; 10,500 per weekly file; 758 calendar rows) and sizes (target under 60 MB); a second `make data` gives identical `sha256sum data/m5/**/*.csv`; the simulation tests pass.

---

## M2 · AWS (branch `m2-aws`)

### Task 2.1: `scripts/plan_guard.py`

**Files:** Create `scripts/plan_guard.py`, `scripts/tests/test_plan_guard.py`, `scripts/tests/fixtures/plans/*.json` (hand-made `terraform show -json` excerpts).

**Interfaces (Produces):**
- `check_plan(plan: dict, allow_delete: frozenset[str] = frozenset()) -> list[str]`: the violations; empty means pass.
- `main(argv) -> int`: `plan_guard.py PLAN_JSON [--allow-delete ADDRESS]...`. It prints the violations and exits 1 if any.

Rules: skip `mode == "data"`. A `delete` action (including both halves of a replace) is a violation unless the address is in `allow_delete`. Every managed resource type must appear in `NAME_RULES: dict[str, tuple[str, str]]` (type → attribute in `change.after` (or `before` for deletes), regex); an unknown type is a violation, so a new type forces a guard update. Patterns: AWS names `^stockout-radar-`; S3 sub-resources by `bucket`; IAM policy attachments and inline policies by `role`; SNS subscriptions and topic policies by an `arn`/`topic_arn` containing `:stockout-radar-`; `aws_iam_openid_connect_provider` allows `create` only; `databricks_catalog` `^(dev|staging|prod)_supply_chain$`; `databricks_schema` `^stockout_radar_(landing|bronze|silver|gold|ops)$`; `databricks_volume` by `schema_name`; `databricks_group` `^supply_chain_`; `databricks_service_principal` (`display_name`) `^sp_stockout_radar_`; `databricks_grants` and `databricks_permissions` allowed (their target is already constrained by the objects above); `databricks_sql_endpoint` (`name`) `^Serverless Starter Warehouse$`. AWS resources with `tags_all` must include `Project = stockout-radar`.

- [ ] **Step 1: Write the failing tests** (one fixture per case): `test_clean_create_passes`; `test_unprefixed_bucket_fails`; `test_delete_fails_unless_allowed`; `test_replace_counts_as_delete`; `test_unknown_resource_type_fails`; `test_missing_project_tag_fails`; `test_oidc_provider_update_fails`; `test_databricks_names`.
- [ ] **Steps 2–4:** Run (FAIL), implement, run (PASS).
- [ ] **Step 5: Commit:** `git commit -m "Add Terraform plan guard"`

### Task 2.2: `infra/aws/bootstrap` and `infra/aws/main`

**Files:** Create `infra/AGENTS.md`, `infra/CLAUDE.md`, `infra/aws/bootstrap/{versions.tf,main.tf,variables.tf,outputs.tf}`, `infra/aws/main/{versions.tf,backend.tf,oidc.tf,budget.tf,variables.tf,outputs.tf}`. Modify the `Makefile` (`tf-check`, `tf-bootstrap`, `tf-aws`, `tf-plan-aws`), `ci.yml` (job `terraform`: `make tf-check`), `docs/DECISIONS.md`.

Content (values the spec pins):
- Both stacks: `required_version = ">= 1.10"`, provider `aws` with `default_tags { tags = { Project = "stockout-radar", ManagedBy = "terraform", Repo = var.github_repository } }`. Region from `AWS_REGION`, credentials from `AWS_PROFILE`.
- bootstrap (local state): `aws_s3_bucket` `stockout-radar-tfstate-${data.aws_caller_identity.current.account_id}`, `force_destroy = false`; versioning on; public access block (all four true); SSE `AES256`; ownership `BucketOwnerEnforced`; lifecycle rule expiring noncurrent versions after 30 days. Output `bucket_name`.
- main: `backend "s3" { key = "aws/main.tfstate", use_lockfile = true, encrypt = true }` with bucket and region from `-backend-config`. OIDC provider: `count`-switched resource vs data source on `var.create_github_oidc_provider` for `https://token.actions.githubusercontent.com`. Role `stockout-radar-github-actions`: trust `sts:AssumeRoleWithWebIdentity`, `aud = sts.amazonaws.com`, `sub` in `repo:${var.github_repository}:pull_request`, `…:ref:refs/heads/main`, `…:environment:staging`, `…:environment:prod`. Inline policy: `s3:ListBucket` on the bucket; `s3:GetObject` on `*`; `s3:PutObject` and `s3:DeleteObject` only on `*.tflock`. SNS topic `stockout-radar-budget-alerts` with a policy allowing `budgets.amazonaws.com` to publish, plus an email subscription to `var.alert_email`. Budget `stockout-radar-monthly`, `COST`, `MONTHLY`, limit `1.0 USD`, `cost_filter TagKeyValue = ["user:Project$stockout-radar"]`, notifications at 50% and 100% `ACTUAL` and 100% `FORECASTED`, all to the topic. Outputs `role_arn`, `bucket_name` (echo).
- `make tf-aws`: `terraform init -backend-config=bucket=$TF_STATE_BUCKET -backend-config=region=$AWS_REGION`, `plan -out=plan.out`, `show -json plan.out > plan.json`, `uv run python scripts/plan_guard.py plan.json`, then `apply plan.out`. `tf-plan-aws` stops before apply. `tf-bootstrap` runs the same steps without a backend.

- [ ] **Step 1:** Write the stacks. Run `terraform fmt -recursive infra` and `terraform -chdir=infra/aws/bootstrap init -backend=false && terraform -chdir=infra/aws/bootstrap validate` (same for main). Expected: `Success! The configuration is valid.`
- [ ] **Step 2:** Run `make tf-check` and `make check`. Both green.
- [ ] **Step 3: Commit:** `git commit -m "Add AWS bootstrap and main Terraform stacks"`

**M2 Vitor steps (print, don't run):**

```bash
aws configure sso --profile stockout-radar        # or reuse an existing admin profile; set AWS_PROFILE in .env
aws sts get-caller-identity --profile stockout-radar
aws iam list-open-id-connect-providers --profile stockout-radar   # provider exists → TF_VAR_create_github_oidc_provider=false
set -a; source .env; set +a
make tf-bootstrap                                  # copy bucket_name into .env as TF_STATE_BUCKET
set -a; source .env; set +a
make tf-plan-aws                                   # paste me the plan summary line and the guard output
make tf-aws                                        # then confirm the SNS email; activate the Project cost tag in Billing
```

**M2 acceptance:** the plan guard passes; the plan creates only prefixed resources; the budget email is confirmed.

---

## M3 · Databricks platform and project (branch `m3-databricks-iac`)

### Task 3.1: `infra/databricks/platform`

**Files:** Create `infra/databricks/platform/{versions.tf,backend.tf,catalogs.tf,identities.tf,warehouse.tf,variables.tf,outputs.tf}`. Modify the `Makefile` (`tf-platform`, `tf-plan-platform`).

Content: provider `databricks` with no arguments (the CLI profile from `DATABRICKS_CONFIG_PROFILE` locally, SP env vars in CI). Backend key `databricks/platform.tfstate`.
- Catalogs: `for_each = toset(["dev","staging","prod"])`, name `${each.key}_supply_chain`, comment, `lifecycle { prevent_destroy = true }`.
- Groups `supply_chain_engineers` and `supply_chain_analysts`. `data "databricks_current_user" "me"` + `databricks_group_member` adds the current user to engineers.
- SPs `sp_stockout_radar_staging|prod|app` with `workspace_access` and `databricks_sql_access` entitlements.
- Catalog grants (`databricks_grants`, one per catalog):
  - dev: engineers `ALL_PRIVILEGES`
  - staging: engineers `USE_CATALOG`, `USE_SCHEMA`, `SELECT`; staging SP `USE_CATALOG`
  - prod: engineers the same; prod SP `USE_CATALOG`; app SP and analysts `USE_CATALOG`
- Warehouse: an `import { to = databricks_sql_endpoint.starter, id = var.warehouse_id }` block. The resource mirrors the current settings (name `Serverless Starter Warehouse`, `cluster_size = "2X-Small"`, `auto_stop_mins = 10`, `max_num_clusters = 1`, `enable_serverless_compute = true`). `databricks_permissions` on it: engineers `CAN_MANAGE`; staging, prod and app SPs `CAN_USE` (A3). `var.warehouse_id` comes from `TF_VAR_warehouse_id`, which the Makefile sets from `DATABRICKS_WAREHOUSE_ID`.
- Outputs: the SPs' `application_id`s (not secrets).

- [ ] **Step 1:** Write the stack. Run `terraform fmt`, `init -backend=false`, `validate`. Expected: valid.
- [ ] **Step 2:** Run `make tf-check`. **Step 3: Commit:** `git commit -m "Add Databricks platform stack"`

### Task 3.2: `infra/databricks/project` and `infra/databricks/account`

**Files:** Create `infra/databricks/project/{versions.tf,backend.tf,schemas.tf,volumes.tf,grants.tf,variables.tf}` and `infra/databricks/account/{versions.tf,main.tf,variables.tf,README.md}`. Modify the `Makefile` (`tf-project ENV=`, `tf-plan-project ENV=`).

- project: `var.env` validated against dev/staging/prod; `local.catalog = "${var.env}_supply_chain"`. The backend key comes from `-backend-config=key=databricks/project/$(ENV).tfstate` (the Makefile runs `init -reconfigure`). Schemas `stockout_radar_{landing,bronze,silver,gold,ops}` with comments. Managed volumes `landing.m5`, `landing.open_meteo`, `ops.checkpoints`. Schema and volume grants (`databricks_grants`, authoritative per schema) per the DESIGN §5 matrix:
  - env SP (`sp_stockout_radar_<env>` in staging/prod): `USE_SCHEMA, CREATE_TABLE, CREATE_VOLUME, MODIFY, SELECT, READ_VOLUME, WRITE_VOLUME` on all five schemas
  - engineers in staging/prod: `WRITE_VOLUME` on the landing volumes
  - analysts and app in prod: `USE_SCHEMA, SELECT` on gold; app also on ops
  - in dev, engineers already have `ALL_PRIVILEGES` from the catalog, so no schema grants
- SP application IDs come from `data "databricks_service_principal"` looked up by display name (no cross-stack state).
- account: `provider "databricks" { host = "https://accounts.cloud.databricks.com", account_id = var.account_id }`. `databricks_metastore`, `databricks_metastore_assignment` × 3 workspace IDs (variables), `databricks_workspace_binding` binding each `<env>_supply_chain` to its workspace, `databricks_cluster_policy` "stockout-radar-jobs" (max workers, auto-termination, a forced tag). The README says "never applied; Free Edition has no account console".

- [ ] **Step 1:** Write both stacks. Run `fmt` and `validate` on each. **Step 2:** Run `make tf-check` (now covers all five stacks).
- [ ] **Step 3:** Run `make tf-plan-project ENV=dev`. Agents may plan. It needs Vitor's applied platform first; if that isn't done yet, defer this step to the M3 acceptance.
- [ ] **Step 4: Commit:** `git commit -m "Add Databricks project and account stacks"`

### Task 3.3: `scripts/sp_secrets.py`

**Files:** Create `scripts/sp_secrets.py`, `scripts/tests/test_sp_secrets.py`. Modify the `Makefile` (`sp-secrets`), the README (§5 note about lifetime and rotation).

**Interfaces (Produces):**
- `set_env_values(path: Path, values: dict[str, str]) -> None`: replaces `KEY=` lines in place, keeps comments and every other line, appends missing keys, writes with mode 600.
- `create_secret(sp_display_name: str, run: Callable[[list[str]], str] = _run_cli) -> tuple[str, str]`: `databricks service-principals list --filter "displayName eq <name>" -o json` → `id`, `applicationId`; then `databricks service-principal-secrets-proxy create <id> --lifetime 7776000s -o json` (90 days) → `secret`. Returns `(application_id, secret)`. Neither value is printed.
- `main(argv) -> int`: `--targets env,github` (default both). `env` writes `DATABRICKS_APP_CLIENT_ID` and `DATABRICKS_APP_CLIENT_SECRET` to `.env`. `github` runs `gh secret set DATABRICKS_CLIENT_ID|DATABRICKS_CLIENT_SECRET --env staging|prod` with the value on **stdin**. It prints only `wrote <KEY>` lines.

- [ ] **Step 1: Write the failing tests:** `test_set_env_values_replaces_and_keeps_comments` (a tmp `.env` with comments, blank values and inline comments → only target lines change; mode 0o600); `test_create_secret_parses_cli_json` (fake `run` returning hand-made JSON; asserts the exact argv lists); `test_main_never_prints_secret` (capsys output has no secret string).
- [ ] **Steps 2–4:** Run (FAIL), implement, run (PASS).
- [ ] **Step 5: Commit:** `git commit -m "Add service principal secret script"`

**M3 Vitor steps:**

```bash
set -a; source .env; set +a
make tf-plan-platform          # expect: 3 catalogs, 2 groups, 1 membership, 3 SPs + entitlements, 1 import, grants, permissions
make tf-platform
make tf-platform               # second run: "No changes."
make sp-secrets TARGETS=env    # GitHub targets wait until M8, when the repo exists
for e in dev staging prod; do make tf-project ENV=$e; done
make tf-project ENV=prod       # second run: "No changes."
# app SP can query (prints the SP's identity, then the schema list):
set -a; source .env; set +a
env -u DATABRICKS_CONFIG_PROFILE DATABRICKS_CLIENT_ID="$DATABRICKS_APP_CLIENT_ID" DATABRICKS_CLIENT_SECRET="$DATABRICKS_APP_CLIENT_SECRET" \
  databricks current-user me -o json | jq -r .displayName
env -u DATABRICKS_CONFIG_PROFILE DATABRICKS_CLIENT_ID="$DATABRICKS_APP_CLIENT_ID" DATABRICKS_CLIENT_SECRET="$DATABRICKS_APP_CLIENT_SECRET" \
  databricks api post /api/2.0/sql/statements --json "{\"warehouse_id\":\"$DATABRICKS_WAREHOUSE_ID\",\"statement\":\"SHOW SCHEMAS IN prod_supply_chain\",\"wait_timeout\":\"30s\"}" | jq '.status.state, .result.data_array'
```

If the warehouse import or a grant fails on Free Edition, I add a LIMITATIONS_LOG row and propose a fallback (for example, a data source plus permissions only).

**M3 acceptance:** a second plan of platform and project shows no changes; grants in Catalog Explorer match DESIGN §5; the app SP lists the prod schemas.

---

## M4 · Bundle, weather ingestion, bronze (branch `m4-bronze`)

### Task 4.1: Bundle skeleton and SQL dialect check

**Files:** Create `databricks.yml`, `resources/stockout_radar_pipeline.job.yml`. Modify `.gitignore` if needed (`.databricks/` is already ignored).

- `databricks.yml`: `bundle.name: stockout_radar`. `artifacts.default: {type: whl, build: uv build --wheel, path: .}`. Variables `env`, `catalog` and `warehouse_id` (`lookup: {warehouse: "Serverless Starter Warehouse"}`). `include: [resources/*.yml]`. Targets:
  - `dev`: `mode: development`, `default: true`, catalog `dev_supply_chain`
  - `staging`: `mode: production`, catalog `staging_supply_chain`, `run_as.service_principal_name: ${var.run_as_application_id}` (a bundle variable; CI passes the environment's `DATABRICKS_CLIENT_ID`)
  - `prod`: the same with prod
  - `permissions`: engineers `CAN_MANAGE` in dev and `CAN_VIEW` in staging/prod; the app SP `CAN_MANAGE_RUN` in prod
- Job: `max_concurrent_runs: 1`, schedule paused, `email_notifications.on_failure: ["${var.notification_email}"]` (the Makefile passes `--var notification_email=$TF_VAR_alert_email`; CI uses a repository secret `ALERT_EMAIL`, added to the README's secrets table), job parameters `as_of_date` (default `""`) and `run_id` (default `{{job.run_id}}`), `environments: [{environment_key: default, spec: {environment_version: "3", dependencies: [../dist/*.whl]}}]`.
- [ ] **Step 1:** Run `DATABRICKS_CONFIG_PROFILE=stockout-radar databricks bundle validate -t dev`. Expected: `Validation OK!`
- [ ] **Step 2:** Check the gold SQL convention on the warehouse with the Statement API (one cheap call): statement `USE IDENTIFIER(:catalog || '.stockout_radar_gold')` with `parameters: [{name: catalog, value: dev_supply_chain}]`. Expected `SUCCEEDED`. On failure, log it and switch the convention before M6.
- [ ] **Step 3: Commit:** `git commit -m "Add bundle skeleton"`

### Task 4.2: `ingest` module

**Files:** Create `src/stockout_radar/ingest/{__init__.py,windows.py,client.py,AGENTS.md,CLAUDE.md}` and `ingest/tests/{test_windows.py,test_client.py}`. Modify `AGENTS.md` (map), `pyproject.toml` (import-linter: ingest → config).

**Interfaces (Produces), from `stockout_radar.ingest`:**
- `@dataclass(frozen=True) class DateWindow: start: date; end: date`
- `next_windows(last_loaded: date | None, upper: date, first: date = HISTORY_START, max_days: int = 366) -> list[DateWindow]`: consecutive inclusive windows from `(last_loaded + 1 day) or first` to `upper`; empty if caught up.
- `build_url(location: WeatherLocation, window: DateWindow) -> str`: `https://archive-api.open-meteo.com/v1/archive?latitude=…&longitude=…&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&daily=temperature_2m_max,temperature_2m_min,precipitation_sum&timezone=<tz>`
- `landing_file(location_id: str, window: DateWindow) -> str` → `"daily/<location_id>/<start>_<end>.json"`
- `fetch_json(url: str, get: Callable[..., Any] = requests.get, retries: int = 3, backoff_s: float = 2.0, sleep: Callable[[float], None] = time.sleep) -> dict`: retries on connection errors, 429 and 5xx with backoff `backoff_s * 2**attempt`; other 4xx fail at once; raises `IngestError(url, status)` when it gives up.
- `last_date(payload: dict) -> date`: checks that `daily.time` and the three metric arrays exist and have equal length; raises `IngestError` otherwise; returns the max date.
- `class IngestError(Exception)`

- [ ] **Step 1: Write the failing tests:** `test_windows_from_scratch` (first 2014-04-26, upper 2016-04-24 → 2 windows, the first ending 2015-04-26, the last ending upper); `test_windows_resume_after_watermark`; `test_windows_empty_when_caught_up`; `test_build_url_has_exact_daily_fields`; `test_fetch_retries_then_raises` (fake `get` returning 503 three times, then the test expects `IngestError` and two sleeps of 2.0 and 4.0 recorded by a fake `sleep`); `test_fetch_no_retry_on_400`; `test_fetch_succeeds_after_429`; `test_parse_rejects_ragged_arrays`; `test_last_date`.
- [ ] **Steps 2–4:** Run (FAIL), implement, run (PASS). **Step 5: Commit:** `git commit -m "Add Open-Meteo ingest module"`

### Task 4.3: `bronze` module

**Files:** Create `src/stockout_radar/bronze/{__init__.py,sources.py,stream.py,AGENTS.md,CLAUDE.md}`, `bronze/tests/test_sources.py`, `tests/spark/conftest.py` (session fixture: local Spark + Delta via `configure_spark_with_delta_pip`, `spark.sql.shuffle.partitions=2`, warehouse in `tmp_path_factory`), `tests/spark/test_bronze.py`.

**Interfaces (Produces), from `stockout_radar.bronze`:**
- `@dataclass(frozen=True) class BronzeSource: table: str; volume: str; subdir: str; fmt: str; schema: StructType`
- `SOURCES: dict[str, BronzeSource]`:
  - `m5_sales_wide` (`m5`, `sales_wide`, csv; all-string columns `id,item_id,dept_id,cat_id,store_id,state_id,d_1184…d_1885`)
  - `m5_sales_feed` (`m5`, `sales_feed`, csv; strings `store_id,item_id,date,units`)
  - `m5_calendar` (`m5`, `calendar`, csv; the 14 M5 calendar columns as strings)
  - `m5_sell_prices` (`m5`, `sell_prices`, csv; strings)
  - `open_meteo_daily` (`open_meteo`, `daily`, json; `latitude DOUBLE, longitude DOUBLE, timezone STRING, daily STRUCT<time ARRAY<STRING>, temperature_2m_max ARRAY<DOUBLE>, temperature_2m_min ARRAY<DOUBLE>, precipitation_sum ARRAY<DOUBLE>>`)
- `M5_SOURCES = ("m5_sales_wide", "m5_sales_feed", "m5_calendar", "m5_sell_prices")`
- `stream_to_bronze(spark, source: BronzeSource, names: Names, *, autoloader: bool = True, landing_root: str | None = None, checkpoint_root: str | None = None) -> int` (renamed from `ingest` to avoid clashing with the `ingest` module): `readStream` with `format("cloudFiles")` plus `cloudFiles.format`, `cloudFiles.schemaLocation = names.checkpoint(source.table) + "/schema"`, `cloudFiles.schemaEvolutionMode = "rescue"`, an explicit schema, `header=true` for CSV. With `autoloader=False` (local tests) it uses `format(source.fmt)` and adds `_rescued_data` as a NULL string. It adds `_ingest_ts = current_timestamp()` and `_source_file = _metadata.file_path`; for `open_meteo_daily` also `location_id = regexp_extract(_metadata.file_path, '/daily/([^/]+)/', 1)`. It writes with `trigger(availableNow=True)`, `checkpointLocation = names.checkpoint(source.table)`, `toTable(names.table("bronze", source.table))`, waits, and returns the sum of `numInputRows` over `query.recentProgress`.
- Paths: `names.volume("landing", source.volume) + "/" + source.subdir`. In local tests, `Names("spark_catalog")` with `volume` paths redirected by passing a `landing_root` override: `ingest(..., landing_root: str | None = None)`.

- [ ] **Step 1: Write the failing tests:** unit `test_sales_wide_schema_has_702_day_columns`; spark `test_bronze_counts_equal_file_rows` (synthetic files → each table's row count = CSV data rows); `test_rerun_ingests_zero_rows`; `test_new_file_ingests_only_that_file` (add `week=2` → return value = its rows); `test_weather_location_from_path`.
- [ ] **Steps 2–4:** Run (FAIL), implement, run `make test-spark` (PASS). **Step 5: Commit:** `git commit -m "Add bronze Auto Loader streams"`

### Task 4.4: `tasks` module (first tasks) and the job

**Files:** Create `src/stockout_radar/tasks/{__init__.py,cli.py,runs.py,ingest_tasks.py,bronze_tasks.py,AGENTS.md,CLAUDE.md}`, `tasks/tests/test_cli.py`. Modify `pyproject.toml` (`[project.scripts]`), the job YAML, `AGENTS.md` (map).

**Interfaces (Produces), from `stockout_radar.tasks`:**
- `main(argv: list[str] | None = None) -> int`: `--task <name>` (required), `--env`, `--catalog` (defaults to `catalog_for(env)`), `--run-id` (default `"local"`), `--as-of-date` (default `""`), and two flags for local tests only, `--landing-root PATH`, `--checkpoint-root PATH` and `--no-autoloader`. It dispatches through `TASKS: dict[str, Callable[[TaskContext], int]]` (keys = job task names) and returns the exit code.
- `@dataclass(frozen=True) class TaskContext: spark: SparkSession; names: Names; env: str; run_id: str; as_of_date: date | None; landing_root: str | None; checkpoint_root: str | None; autoloader: bool`
- `record_run(ctx, task_name: str, rows_in: int, rows_out: int, status: str, started_ts: datetime) -> None`: appends to `ops.pipeline_runs` (`run_id, task_name, env, rows_in, rows_out, status, started_ts, finished_ts`) and, when `DATABRICKS_RUNTIME_VERSION` is set, calls `dbutils.jobs.taskValues.set("rows_out", rows_out)`.
- Task functions: `ingest_weather(ctx, get=requests.get) -> int`, `bronze_m5(ctx) -> int`, `bronze_weather(ctx) -> int`.
- `ingest_weather`: reads `ops.ingest_watermarks` (DDL created if missing: `source_name STRING, location_id STRING, last_loaded_date DATE, updated_ts TIMESTAMP`). `upper = max(sales_date)` from `silver.sales_daily` (A1). For each location it calls `next_windows`, `fetch_json`, `last_date`, writes the JSON to `names.volume("landing","open_meteo") + "/" + landing_file(...)`, then MERGEs the watermark. On an `IngestError` it records `status="failed"` and re-raises, leaving the watermark unchanged.

- [ ] **Step 1: Write the failing tests:** `test_unknown_task_exits_2`; `test_catalog_defaults_from_env` (it calls `main` with `--task` set to a task name and checks the `TaskContext` it builds, through a recording entry added to `TASKS` by the test); spark `tests/spark/test_ingest_task.py::test_watermark_unchanged_on_failure` (it calls `ingest_weather(ctx, get=fake_get)` where `fake_get` returns 503; expects `IngestError`, no new rows in `ops.ingest_watermarks`, and a `failed` row in `ops.pipeline_runs`).
- [ ] **Steps 2–4:** Run (FAIL), implement, run (PASS).
- [ ] **Step 5:** Add the first job task, `bronze_m5`: python_wheel_task, `package_name: stockout_radar`, `entry_point: stockout-radar-task`, `parameters: ["--task","bronze_m5","--catalog","${var.catalog}","--env","${var.env}","--run-id","{{job.run_id}}"]`, `max_retries: 2`, `timeout_seconds: 1800`. The weather tasks join the DAG in M5, after `silver_sales_daily` exists (A1).
- [ ] **Step 6: Commit:** `git commit -m "Add task entry point and bronze job task"`

### Task 4.5: Upload and replay targets; first dev run

**Files:** Modify the `Makefile` (`upload ENV=`, `replay WEEK= ENV=`, `deploy ENV=`, `run ENV=`).

- `upload`: `databricks fs cp -r --overwrite data/m5/landing/<x> dbfs:/Volumes/<env>_supply_chain/stockout_radar_landing/m5/<x>` for `sales_wide`, `calendar` and `sell_prices`.
- `replay`: copies `data/m5/feed/week=$(WEEK)` to `.../m5/sales_feed/week=$(WEEK)`; `WEEK` must be 1–4.
- `deploy`: `databricks bundle deploy -t $(ENV)`. `run`: `databricks bundle run -t $(ENV) stockout_radar_pipeline`.

- [ ] **Step 1:** Vitor runs `make upload ENV=dev`. I run `make deploy ENV=dev && make run ENV=dev`.
- [ ] **Step 2:** Count rows with the Statement API on the dev profile (`SELECT count(*) FROM dev_supply_chain.stockout_radar_bronze.m5_sales_wide`, and so on). Expected: 1,500 and 758 calendar rows; prices equal the CSV lines − 1.
- [ ] **Step 3:** `make run ENV=dev` again. `pipeline_runs` shows `rows_out = 0` for `bronze_m5`.
- [ ] **Step 4: Commit:** `git commit -m "Add upload, replay, deploy and run targets"`

**M4 acceptance:** bronze counts equal file rows; a re-run ingests 0 rows. Evidence: the `pipeline_runs` rows.

---

## M5 · Silver, quality, reconciliation, simulation task (branch `m5-silver`)

### Task 5.1: `quality` module

**Files:** Create `src/stockout_radar/quality/{__init__.py,rules.py,reconcile.py,ops_tables.py,evaluate.py,AGENTS.md,CLAUDE.md}` and `quality/tests/{test_rules.py,test_reconcile.py,test_evaluate.py}`. Modify `AGENTS.md` and `pyproject.toml` (import-linter).

**Interfaces (Produces), from `stockout_radar.quality`:**
- `@dataclass(frozen=True) class Rule: name: str; expr: str`: a Spark SQL boolean that is TRUE for a valid row; NULL counts as a failure.
- `RULES: dict[str, tuple[Rule, ...]]`:
  - `sales_daily`: `keys_not_null` (`store_id IS NOT NULL AND item_id IS NOT NULL AND sales_date IS NOT NULL`), `units_sold_non_negative` (`units_sold >= 0`), `known_store_and_item` (`_is_known_store AND _is_known_item`)
  - `item_prices_weekly`: keys, `sell_price_positive` (`sell_price > 0`), known store and item
  - `calendar_days`: keys
  - `weather_daily`: keys, `temperature_in_range` (`temp_max_c BETWEEN -40 AND 55 AND temp_min_c BETWEEN -50 AND 45 AND temp_min_c <= temp_max_c`), `precipitation_in_range` (`precipitation_mm BETWEEN 0 AND 500`)
  - `items`, `stores`: keys
- `@dataclass(frozen=True) class RuleResult: table_name: str; rule_name: str; rows_checked: int; rows_failed: int` with property `passed`
- `split(df: DataFrame, table_name: str, run_id: str) -> tuple[DataFrame, DataFrame, list[RuleResult]]`: valid rows (every rule TRUE); quarantine rows (`run_id, source_table, rule_name` = the first failing rule, `record_json = to_json(struct(*))`, `quarantined_ts`); per-rule counts from a single aggregation.
- `record(spark, names: Names, quarantined: DataFrame, results: list[RuleResult], run_id: str) -> None`: appends to `ops.quarantine` and `ops.dq_results` (`run_id, table_name, rule_name, rows_checked, rows_failed, passed, checked_ts`).
- `@dataclass(frozen=True) class ReconResult: check_name: str; legacy_value: int; lakehouse_value: int` with property `matches`
- `reconcile_backfill(bronze_wide: DataFrame, silver_sales: DataFrame, quarantined_backfill_cells: int) -> list[ReconResult]`. Checks:
  - `rows_x_day_columns`: legacy = rows × day columns; lakehouse = silver rows with `record_source = 'legacy_backfill'` + quarantined cells
  - `total_units`: legacy = the sum of `try_cast` day values that are valid; lakehouse = the silver backfill sum
- `evaluate_run(results: list[RuleResult], latest_sales_date: date, latest_risk_as_of: date | None, risk_rows_latest: int, series_count: int) -> list[str]`: failure messages for any failed rule, `stale gold` when `latest_risk_as_of != latest_sales_date`, and a `row count` message when `risk_rows_latest != series_count` (A4).
- `ensure_ops_tables(spark, names) -> None`: `CREATE TABLE IF NOT EXISTS` for `quarantine`, `dq_results` and `reconciliation`, with table and column comments.

- [ ] **Step 1: Write the failing tests:** spark `test_split_routes_each_bad_row_once` (3 bad rows of 3 kinds → valid count = total − 3; quarantine rule names as expected; results rows_failed per rule); `test_null_counts_as_failure`; `test_reconcile_matches_and_detects_missing_cells` (drop one silver row → `rows_x_day_columns` mismatches); `test_reconcile_counts_quarantined_cells`; unit `test_evaluate_run_flags_stale_and_counts`.
- [ ] **Steps 2–4:** Run (FAIL), implement, run (PASS). **Step 5: Commit:** `git commit -m "Add quality rules, quarantine and reconciliation"`

### Task 5.2: `silver` module

**Files:** Create `src/stockout_radar/silver/{__init__.py,transforms.py,merge.py,tables.py,AGENTS.md,CLAUDE.md}` and `tests/spark/test_silver.py`. Modify `AGENTS.md` and `pyproject.toml`.

**Interfaces (Produces), from `stockout_radar.silver`:**
- Transforms (bronze DataFrame → silver-shaped DataFrame with `_ingest_ts` kept for dedupe):
  - `calendar_days(bronze_calendar) -> DataFrame` (`calendar_date, d_code, wm_yr_wk INT, day_name, event_*, is_snap_ca|tx|wi BOOLEAN`)
  - `sales_from_wide(bronze_wide, calendar: DataFrame) -> DataFrame` (`DataFrame.unpivot` over the `d_*` columns, joined on `d_code`, `units_sold = try_cast(... AS INT)`, `record_source = 'legacy_backfill'`)
  - `sales_from_feed(bronze_feed) -> DataFrame` (`record_source = 'weekly_feed'`)
  - `item_prices_weekly(bronze_prices, calendar) -> DataFrame` (`week_start_date` = min `calendar_date` per `wm_yr_wk`; `sell_price DECIMAL(10,2)`)
  - `weather_daily(bronze_weather) -> DataFrame` (`arrays_zip` + `explode`; `state_id` from `WEATHER_LOCATIONS`)
  - `items(bronze_wide) -> DataFrame`, `stores(bronze_wide) -> DataFrame` (`weather_location_id` from the state)
  - `flag_known(df, items: DataFrame, stores: DataFrame) -> DataFrame` adds `_is_known_store` and `_is_known_item`
- `KEYS: dict[str, list[str]]` per silver table (from DESIGN §7).
- `merge(spark, target: str, updates: DataFrame, keys: list[str]) -> None`: keeps the max `_ingest_ts` row per key (window `row_number`), then `DeltaTable.forName(target).merge(...)`. `whenMatchedUpdate` only where a non-key value differs (`NOT (t.c <=> s.c)` OR'd); `whenNotMatchedInsert`; sets `_updated_ts = current_timestamp()`.
- `stream_to_silver(spark, names, bronze_table: str, target_table: str, transform: Callable[[DataFrame], DataFrame], run_id: str) -> int`: an availableNow `readStream.table(bronze)` with `foreachBatch`: transform → `quality.split` → `merge(valid)` → `quality.record(...)`. The checkpoint is `names.checkpoint(f"silver_{target_table}_from_{bronze_table}")`. Returns the rows read.
- `ensure_silver_tables(spark, names) -> None`: DDL with comments for the eight silver tables (DESIGN §7 columns and types).

- [ ] **Step 1: Write the failing tests** (spark, on synthetic data loaded into bronze through `bronze.stream_to_bronze(autoloader=False, ...)`):
  - `test_unpivot_rows_equal_series_times_days` (2 stores × 3 items × 702 days)
  - `test_feed_overrides_backfill_and_dedupes` (a feed row for a backfill key with a later `_ingest_ts` wins; two copies of one key in a batch → one row)
  - `test_merge_skips_unchanged_rows` (the Delta history version count is unchanged after merging identical rows)
  - `test_bad_rows_quarantined` (generator `--bad-rows 5` → `ops.quarantine` count 5)
  - `test_weather_explodes_one_row_per_day`
- [ ] **Steps 2–4:** Run (FAIL), implement, run (PASS). **Step 5: Commit:** `git commit -m "Add silver transforms and streaming MERGE"`

### Task 5.3: Silver, simulation and reconcile tasks in the job

**Files:** Create `src/stockout_radar/tasks/{silver_tasks.py,simulation_tasks.py,quality_tasks.py}`. Modify `tasks/cli.py` (register), the job YAML.

Task functions:
- `silver_reference(ctx)`: calendar_days, items, stores, then item_prices_weekly (with `flag_known`), in that order.
- `silver_sales_daily(ctx)`: wide, then feed, both with `flag_known`.
- `silver_weather_daily(ctx)`
- `simulate_inventory(ctx)`: fills missing days per series with `units_sold = 0` first (the pure function rejects date gaps; a quarantined sales row would leave one), then `groupBy("store_id","item_id").applyInPandas(simulate_inventory, INVENTORY_SCHEMA)` and the same for POs; each is a full overwrite of `silver.sim_inventory_daily` and `silver.sim_purchase_orders`.
- `reconcile(ctx)`: writes `ops.reconciliation`; raises `RuntimeError` on a mismatch.

Job DAG (A1; ≤ 5 tasks at once):

```
bronze_m5 → silver_reference → silver_sales_daily → { ingest_weather → bronze_weather → silver_weather_daily, simulate_inventory, reconcile }
```

`ingest_weather` and `bronze_*` get `max_retries: 2`; every task gets `timeout_seconds`.

- [ ] **Step 1:** Wire the tasks. Run `databricks bundle validate -t dev`. **Step 2:** `make check` and `make test-spark` green.
- [ ] **Step 3: Commit:** `git commit -m "Add silver, simulation and reconcile job tasks"`

### Task 5.4: Local end-to-end idempotency test

**Files:** Create `tests/spark/test_pipeline.py`.

- [ ] **Step 1: Write the test** `test_rerun_is_idempotent`. It generates synthetic data with `--bad-rows 3`, then runs `tasks.main` for every Python task in DAG order with `--catalog spark_catalog`, `--landing-root <generator out-dir>`, `--no-autoloader`, and `ingest_weather` skipped (the generator already landed the weather JSON). It snapshots `count(*)`, the Delta version and a `sum(hash(*))` of each silver table, and the quarantine count (== 3). It runs everything again and asserts the counts and hashes are equal, silver Delta versions unchanged, the quarantine count still 3, and every `reconciliation.matches` TRUE.
- [ ] **Step 2:** Run `make test-spark`. Expected: PASS. If it fails, fix the code, not the test.
- [ ] **Step 3: Commit:** `git commit -m "Add local pipeline idempotency test"`

**M5 acceptance (dev):** `make deploy ENV=dev && make run ENV=dev` twice. The second run leaves silver unchanged (the `DESCRIBE HISTORY` version count is equal), the reconciliation rows match (1,053,000 = 1,053,000), and quarantine is 0 on M5. The injected-bad-rows case is shown by `test_rerun_is_idempotent`.

---

## M6 · Gold, forecast, risk (branch `m6-gold`)

### Task 6.1: Dimensions and base facts

**Files:** Create `sql/AGENTS.md`, `sql/CLAUDE.md`, `sql/gold/01_dim_date.sql`, `02_dim_store.sql`, `03_dim_item.sql`, `04_fact_sales_daily.sql`, `05_fact_weather_daily.sql`, `06_fact_inventory_daily.sql`, and `tests/spark/test_gold.py` (with fixture `run_gold_sql(names, files, params)`: it reads each file, splits statements on `;` at line end, replaces the markers textually (`USE IDENTIFIER(:catalog || '.stockout_radar_gold')` → `USE spark_catalog.stockout_radar_gold`, `:as_of_date` → a quoted date literal or `''`), and runs `spark.sql(stmt)`). Measured in M4: on local pyspark 4.2 + delta-spark 4.4, `spark.sql(..., args=...)` binds no named parameter (`UNBOUND_SQL_PARAMETER`, and IDENTIFIER rejects a concatenated parameter as not constant), while the warehouse accepts the same SQL with bound parameters (Statement API `SUCCEEDED`). The SQL files keep `:catalog` and `:as_of_date`; only the test harness substitutes.

SQL conventions (recorded in `sql/AGENTS.md`):
- The first statement is `USE IDENTIFIER(:catalog || '.stockout_radar_gold');`, and other schemas are referenced by two-part names (`stockout_radar_silver.sales_daily`).
- No `;` inside string literals; parameters only `:catalog` and `:as_of_date`.
- Dims and full-history facts are rebuilt each run with `CREATE OR REPLACE TABLE … (cols with COMMENT) COMMENT '…' AS SELECT …`. Facts add `CLUSTER BY (store_id, item_id)` (`fact_weather_daily`: `CLUSTER BY (state_id)`).
- `dim_date.date_key = CAST(date_format(calendar_date,'yyyyMMdd') AS INT)`; `event_name = event_name_1`, `event_type = event_type_1`; `day_of_week = dayofweek(calendar_date)`; `is_weekend` for Saturday and Sunday.
- `fact_sales_daily.revenue = units_sold * sell_price` (NULL when no price).
- `fact_inventory_daily` and `fact_stockout_risk` carry `data_source`.

- [ ] **Step 1: Write the failing tests:** `test_dim_date_keys` (2016-04-24 → 20160424, `is_weekend` TRUE); `test_fact_sales_joins_weekly_price` (hand-computed revenue for one row); `test_fact_grains_unique` (no duplicate keys in each fact).
- [ ] **Steps 2–4:** Run (FAIL), write the SQL, run (PASS).
- [ ] **Step 5:** Add SQL tasks `gold_dim_date|store|item` (after `silver_reference`), `gold_fact_sales_daily` (after `silver_sales_daily` + dims), `gold_fact_weather_daily` (after `silver_weather_daily`, `gold_dim_date`) and `gold_fact_inventory_daily` (after `simulate_inventory`, `gold_dim_date`). Each is `sql_task: {file: {path: ../sql/gold/NN_x.sql}, warehouse_id: ${var.warehouse_id}, parameters: {catalog: ${var.catalog}, as_of_date: "{{job.parameters.as_of_date}}"}}`. Deploy to dev and run once to confirm multi-statement SQL file tasks work; if they don't, log it and split the files.
- [ ] **Step 6: Commit:** `git commit -m "Add gold dimensions and base facts"`

### Task 6.2: Forecast, risk and the consumer view

**Files:** Create `sql/gold/07_fact_demand_forecast.sql`, `08_fact_stockout_risk.sql`, `09_vw_stockout_risk_latest.sql`, `98_comments.sql` (bronze and ops table comments), `99_tags.sql` (A5: `layer`, `source`, `simulated` tags on every project table), `sql/analysis/{01_top_risk_by_store.sql,02_weather_vs_sales.sql,03_delayed_po_impact.sql}`. Modify `tests/spark/test_gold.py` and the job YAML.

Formulas (DESIGN §7, with the decisions pinned):
- `as_of` = `COALESCE(TRY_CAST(NULLIF(:as_of_date,'') AS DATE), (SELECT max(sales_date) FROM stockout_radar_silver.sales_daily))`
- Level `m` = the mean of `units_sold` over `(as_of − 27) … as_of`. DOW factor `f(w)` = the mean over the last 56 days for weekday w ÷ the mean over the last 56 days (1.0 when the denominator is 0). `forecast_units(d) = m · f(dow(d))` for d in `as_of+1 … as_of+7`. `forecast_std` = `stddev_pop(units_sold − m·f(dow))` over the last 28 days.
- Writes: `07` and `08` `MERGE INTO` on their keys (snapshots per as-of accumulate; a re-run for the same as-of replaces it). The target tables are created first with `CREATE TABLE IF NOT EXISTS … CLUSTER BY (store_id, item_id)`.
- Risk per series at `as_of`:
  - `on_hand_units` = `closing_units` on `as_of`
  - open PO = `order_date ≤ as_of < actual_arrival_date`; overdue = open and `expected_arrival_date ≤ as_of`
  - `inbound_units_7d` = qty of open, not overdue POs with `expected_arrival_date ≤ as_of + 7`
  - `μ = forecast_units_7d = Σ forecast_units`; `σ = forecast_std_7d = forecast_std · sqrt(7)`; `supply = on_hand + inbound`
  - `p_stockout` = `1 − Φ((supply − μ)/σ)` when σ > 0, else `IF(μ > supply, 1.0, 0.0)`. Φ(z) ≈ `1/(1+exp(−(1.5976·z + 0.070566·z³)))` (Bowling et al. 2009, max error 1.4e-4); z is clamped to ±8.
  - `days_of_cover` = `on_hand / (μ/7)`, NULL when μ = 0. `est_stockout_date` = `as_of + ceil(days_of_cover)` when `days_of_cover ≤ 7`, else NULL.
  - `risk_level` = `high` when p ≥ 0.6, `medium` when p ≥ 0.3, else `low`
  - `top_reason` (NULL when `risk_level = 'low'`, decided 2026-11-28 after the M6 dev run), first match: `delayed_po` (any overdue PO), `demand_spike` (sales over the last 7 days > 1.5 · 7 · m_prev, where m_prev is the 28-day mean ending as_of − 7), `no_inbound` (inbound = 0), else `low_cover`
  - `data_source = 'SIMULATED'`
- The view `vw_stockout_risk_latest` uses the columns listed in the architecture artifact (`as_of_date, store_id, state_id, item_id, dept_id, category_id, on_hand_units, inbound_units_7d, forecast_units_7d, days_of_cover, est_stockout_date, p_stockout, risk_level, top_reason, data_source`) and keeps only `as_of_date_key = max(as_of_date_key)`.

- [ ] **Step 1: Write the failing tests.** Expected values are computed in the test with plain Python and `math.erf` from the formulas above, not read back from the SQL.
  - `test_forecast_constant_series` (4 units/day → level 4, each forecast 4, std 0)
  - `test_forecast_weekly_pattern` (weekday-dependent sales → factors as expected)
  - `test_risk_matches_normal_cdf` (a noisy series; `abs(p − expected) < 1e-3`)
  - `test_risk_zero_std_and_zero_forecast` (constant series with on_hand < μ → p = 1.0 and `high`; zero sales → p = 0.0, `days_of_cover` NULL)
  - `test_overdue_po_is_delayed_reason_and_not_inbound`
  - `test_one_row_per_series_per_as_of` (two as-of dates → 2 × series rows; a re-run for the same date keeps the count)
  - `test_view_shows_latest_only`
- [ ] **Steps 2–4:** Run (FAIL), write the SQL, run `make test-spark` (PASS).
- [ ] **Step 5:** Add the SQL tasks `gold_fact_demand_forecast`, `gold_fact_stockout_risk` (also after `simulate_inventory`), `gold_vw_stockout_risk_latest`, `gold_comments_and_tags` (runs 98 then 99) and `dq_checks` (python, `run_if: ALL_DONE`, depends on every task; calls `quality.evaluate_run` and raises on failures). Register `dq_checks` in `tasks`.
- [ ] **Step 6: Commit:** `git commit -m "Add demand forecast, stockout risk and consumer view"`

### Task 6.3 (stretch, cut first after the backtest): row filter

`sql/gold/10_rf_store_state.sql`: a function `rf_store_state(state_id STRING)` that returns TRUE for engineers, the SPs and everyone outside `supply_chain_analysts` (`is_account_group_member` / `is_member`), and otherwise checks a small mapping table `stockout_radar_ops.analyst_state_access`. Then `ALTER TABLE fact_stockout_risk SET ROW FILTER rf_store_state ON (state_id)`, which needs `state_id` added to the fact. Databricks only; it gets a note in `sql/AGENTS.md`. Skip it if M7 is late.

**M6 acceptance (dev):** run, then `make replay WEEK=1 ENV=dev && make run ENV=dev`. Then `SELECT as_of_date_key, count(*) FROM fact_stockout_risk GROUP BY 1` shows 1,500 per as-of; `dq_checks` is green; the hand-computed tests pass.

---

## M7 · Next.js app (branch `m7-app`)

### Task 7.1: Server library

**Files:** Create `frontend/{package.json,tsconfig.json,next.config.ts,eslint.config.mjs,vitest.config.ts,AGENTS.md,CLAUDE.md}`, `frontend/src/lib/server/{env.ts,auth.ts,rest.ts,sql.ts,queries.ts,cache.ts}`, `frontend/src/lib/server/*.test.ts`. Modify `docs/DECISIONS.md` (frontend deps) and the `Makefile` (`setup` runs `npm install`).

Scripts: `dev` (`next dev`), `build`, `start`, `lint` (`eslint .`), `typecheck` (`tsc --noEmit`), `test` (`vitest run`), `check` (lint + typecheck + test). `next.config.ts` calls `loadEnvConfig(path.resolve(__dirname, ".."))` from `@next/env`, so the app reads the root `.env`.

**Interfaces (Produces):** every file starts with `import "server-only"`.
- `env.ts`: `getConfig(): AppConfig` → `{ host, clientId, clientSecret, warehouseId, environment, catalog }` from `DATABRICKS_HOST`, `DATABRICKS_APP_CLIENT_ID`, `DATABRICKS_APP_CLIENT_SECRET`, `DATABRICKS_WAREHOUSE_ID`, `STOCKOUT_RADAR_ENV`; it throws `ConfigError` listing missing names (names only, never values).
- `auth.ts`: `getToken(cfg, fetchFn = fetch): Promise<string>`: POST `${host}/oidc/v1/token` (`grant_type=client_credentials`, `scope=all-apis`, basic auth). It caches the token until 60 s before `expires_in`.
- `cache.ts`: `cached<T>(key: string, ttlMs: number, load: () => Promise<T>): Promise<T>`
- `rest.ts`:
  - `getStatus(): Promise<Status>`: `{ workspaceReachable, identity, environment, warehouseState, lastRuns: RunSummary[] }` from SCIM Me, `GET /api/2.0/sql/warehouses/{id}` and `GET /api/2.2/jobs/runs/list?job_id=…&limit=5`; cached 15 s
  - `findJobId(): Promise<number>` (`/api/2.2/jobs/list?name=stockout_radar_pipeline`)
  - `runPipeline(): Promise<{ runId: number }>` (`/api/2.2/jobs/run-now`)
  - `getRun(runId): Promise<RunDetail>` (`/api/2.2/jobs/runs/get`, tasks with state)
- `sql.ts`: `query<T>(sql: string, params: Record<string, string>): Promise<T[]>` with `@databricks/sql` (`authType: "databricks-oauth"`, `oauthClientId`, `oauthClientSecret`, path `/sql/1.0/warehouses/<id>`), named parameters, and the session closed in `finally`.
- `queries.ts`:
  - `getQuality()`: the last run's `dq_results`, quarantine counts by table and rule, reconciliation and the last 10 `pipeline_runs`; cached 60 s
  - `getRisk({ store?, item?, level? })`: from `<catalog>.stockout_radar_gold.vw_stockout_risk_latest` with bound parameters, at most 500 rows, ordered by `p_stockout DESC`; cached 60 s per filter. The catalog name comes from `getConfig`, never from the request.

- [ ] **Step 1: Write the failing tests** (Vitest; `fetch` and the SQL client mocked, being external):
  - `getConfig reports missing names without values`
  - `getToken caches until expiry` (a fake clock with `vi.useFakeTimers`)
  - `getStatus maps STOPPED warehouse and run states`
  - `getStatus reports unreachable workspace on network error` (no throw; `workspaceReachable: false`)
  - `getRisk rejects an invalid level` (only `high|medium|low`)
  - `getRisk passes filters as bound parameters` (no string concatenation)
- [ ] **Steps 2–4:** `npm run test` (FAIL), implement, run (PASS); `npm run check` green.
- [ ] **Step 5: Commit:** `git commit -m "Add app server library for Databricks"`

### Task 7.2: Routes and views

**Files:** Create `frontend/src/app/{layout.tsx,page.tsx,globals.css}`, `app/quality/page.tsx`, `app/risk/page.tsx`, `app/api/health/route.ts`, `app/api/status/route.ts`, `app/api/quality/route.ts`, `app/api/risk/route.ts`, `app/api/pipeline/run/route.ts`, `app/api/pipeline/runs/[runId]/route.ts`, `src/components/{ConnectionPanel.tsx,RunButton.tsx,RiskFilters.tsx}`.

- Pages are server components that call `lib/server` directly. `RunButton` is a client component: `POST /api/pipeline/run`, then `GET /api/pipeline/runs/<id>` every 10 s while the run is active. `/api/health` returns `{ ok: true }` without touching Databricks.
- The layout follows `prep/artifacts/application.html`: a side menu (Status, Pipeline quality, Stockout risk) and the connection panel. Plain CSS with variables; dark mode through `prefers-color-scheme`.
- Errors show the problem without secrets: "Workspace unreachable", "Missing DATABRICKS_APP_CLIENT_ID".
- [ ] **Step 1:** Implement. `npm run check` and `npm run build` green.
- [ ] **Step 2:** The app SP can read only prod, and prod has no job or data until M8. Vitor runs `cd frontend && npm run dev` with `STOCKOUT_RADAR_ENV=prod`: the status view shows the identity and warehouse state now, the job shows "not deployed", and the quality and risk views show "no data yet" (not an error). They fill in at the M8 acceptance. `curl -s localhost:3000/api/health` returns `{"ok":true}`.
- [ ] **Step 3:** Test system-table access once (`SELECT * FROM system.lakeflow.job_run_timeline LIMIT 1` as the app SP). If it is readable, add the run history to the status view; if not, add a LIMITATIONS_LOG row and use `pipeline_runs` (cut-order item).
- [ ] **Step 4: Commit:** `git commit -m "Add app views and API routes"`

**M7 acceptance:** the app runs locally with the app SP and shows status, identity, warehouse state and runs; Run pipeline starts the prod job (after M8 deploys it, or demonstrated in M8).

---

## M8 · CI/CD (branch `m8-cicd`)

### Task 8.0: Rebuild the local history before the first push

Approved 2026-11-28: one commit per logical area, Conventional Commits, done once, right before the first push.

- [ ] **Step 1:** Polish first, as normal commits: README true end to end for a fresh clone (tools, Free Edition steps incl. `make catalogs` and the UI account groups, AWS Identity Center, `.env` table), `.gitignore` complete (`git status --ignored` shows only expected local files), no fix-up wording left in docs.
- [ ] **Step 2:** Back up: `git branch pre-rewrite main`.
- [ ] **Step 3:** Pick boundary commits, oldest first, one per logical area (the grouping lives in the handoff, not here). Each new commit reuses the **tree** of its boundary commit, which already passed `make check` and gitleaks when it was made: `git commit-tree <boundary>^{tree} -p <previous new> -m "<type(scope): summary>"`, with `GIT_AUTHOR_*`/`GIT_COMMITTER_*` set to Vitor's repo identity and the boundary's dates. Merge commits are used as boundaries where a side branch was merged, so the history becomes linear.
- [ ] **Step 4:** Verify: `git diff pre-rewrite <new tip>` is empty; every new commit message matches Conventional Commits; `git log --format=%B | grep -ci co-authored` is 0; gitleaks over the new history is clean.
- [ ] **Step 5:** Point `main` at the new tip (`git branch -f main <new tip>`), keep `pre-rewrite` until the push is verified, then delete it. Vitor pushes.


### Task 8.1: Full `ci.yml`

**Files:** Modify `.github/workflows/ci.yml`.

Jobs:
- `python`: `make check`
- `spark`: Java 17 + `make test-spark`
- `gitleaks`
- `terraform`: `make tf-check` over all five stacks
- `tf-plan`: `environment: staging`, only for same-repo PRs and pushes. It gets `id-token: write`, assumes `AWS_ROLE_ARN`, uses the staging SP env vars, then `terraform plan` of `infra/databricks/project` with `ENV=staging`, `-lock=false`, plan guard, and a summary to `$GITHUB_STEP_SUMMARY`.
- `bundle`: `databricks bundle validate -t staging`
- `frontend`: Node 24 + `npm ci && npm run check`

No `pull_request_target`; fork PRs get no secrets (`if: github.event.pull_request.head.repo.full_name == github.repository`).

- [ ] **Step 1:** Write it. Validate with check-jsonschema. **Step 2: Commit:** `git commit -m "Add full CI checks"`

### Task 8.2: `deploy.yml`

**Files:** Create `.github/workflows/deploy.yml`.

- On `push` to `main` and `workflow_dispatch` (input `target: staging|prod`).
- Job `staging` (`environment: staging`): `databricks bundle deploy -t staging --var run_as_application_id=$DATABRICKS_CLIENT_ID --var notification_email=$ALERT_EMAIL`, `databricks bundle run -t staging stockout_radar_pipeline`. A green run means `dq_checks` passed, including the gold row counts (A4).
- Job `prod` (`needs: staging`, `environment: prod`): deploy only, with `--var run_as_application_id=$DATABRICKS_CLIENT_ID --var app_application_id=$APP_APPLICATION_ID --var notification_email=$ALERT_EMAIL` (bundle-level permissions reject CAN_MANAGE_RUN, so the app's job permission uses the `app_application_id` variable; `APP_APPLICATION_ID` is a repository variable set from `terraform -chdir=infra/databricks/platform output`). While the repo is private it runs only from `workflow_dispatch` with `target=prod`. When the repo goes public, the required reviewer on the `prod` environment becomes the gate.
- [ ] **Step 1:** Write it and validate it. **Step 2: Commit:** `git commit -m "Add staging and prod deploy workflow"`

**M8 Vitor steps:**

```bash
gh repo create VitorHaubold/stockout-radar --private --source . --remote origin
gh api -X PUT repos/VitorHaubold/stockout-radar/environments/staging
gh api -X PUT repos/VitorHaubold/stockout-radar/environments/prod
set -a; source .env; set +a
gh secret set DATABRICKS_HOST --body "$DATABRICKS_HOST"
gh secret set DATABRICKS_WAREHOUSE_ID --body "$DATABRICKS_WAREHOUSE_ID"
gh secret set TF_STATE_BUCKET --body "$TF_STATE_BUCKET"
gh secret set AWS_REGION --body "$AWS_REGION"
gh secret set AWS_ROLE_ARN --body "$(terraform -chdir=infra/aws/main output -raw role_arn)"
gh secret set ALERT_EMAIL --body "$TF_VAR_alert_email"
gh variable set APP_APPLICATION_ID --body "$(terraform -chdir=infra/databricks/platform output -json service_principal_application_ids | jq -r .app)"
make sp-secrets TARGETS=github
make upload ENV=staging && make upload ENV=prod
git push -u origin main             # then open a PR from a test branch to see CI
gh workflow run deploy.yml -f target=prod
```

**M8 acceptance:** a PR is green; the staging deploy and run are green; prod deploys after the manual dispatch (approval gate after the public flip); the app's Run pipeline starts the prod job and the quality and risk views show prod data.

---

## M9 · Public readiness (branch `m9-public`)

### Task 9.1: README, RUNBOOK, checklist

**Files:** Create `docs/RUNBOOK.md` (run, replay, debug a failed task, quarantine triage, reconciliation mismatch, Terraform drift demo: change a grant in the UI → `make tf-plan-project ENV=prod` shows it, rotate SP secrets, teardown). Modify `README.md`: remove the "under construction" banner; add `libatomic1` to the Linux install line; fill measured numbers (job duration, rows, `make check` time); CI badge; teardown wording (A6). Modify `AGENTS.md` (module map all "exists"; commands table).

- [ ] **Step 1:** Walk through the README on a fresh clone: `git clone ~/stockout-radar /tmp/claude-…/scratchpad/fresh && cd … && cp .env.example .env && make setup && make check && (cd frontend && npm run check)`. Every command works or gets fixed.
- [ ] **Step 2:** Run `gitleaks git --redact --verbose` over the full history (clean), and `git log -p | grep -nE 'dbc-[a-z0-9]+|[0-9]{12}|@gmail|arn:aws'` (no hits outside docs patterns).
- [ ] **Step 3:** Print the public-flip checklist for Vitor: secret scanning and push protection on; branch protection on `main`; a required reviewer on `prod`; Actions approval for outside contributors; then `gh repo edit --visibility public --accept-visibility-change-consequences`.
- [ ] **Step 4: Commit:** `git commit -m "Finish README and add runbook"`

**M9 acceptance:** the fresh-clone walkthrough works; gitleaks over the full history is clean.

---

## Cut order (from DESIGN §13)

backtest → row filter (Task 6.3) → file-arrival trigger → system tables in the app (Task 7.2 step 3) → Terraform plan in CI (Task 8.1 `tf-plan` job) → the app's risk view. Never cut: Terraform platform and project, the end-to-end job, star schema, quality and reconciliation, the app's status and quality views, CI, README, secret hygiene.
