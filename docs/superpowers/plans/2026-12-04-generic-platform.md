# Generic platform repo: Implementation Plan

> **Superseded on 2026-12-05 by `docs/superpowers/plans/2026-12-05-platform-v3.md`** (v3 is rebuilt from scratch; the migration steps here no longer apply).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the platform repo holds no domain words (stockout, supply_chain, M5, Kaggle, Walmart, Open-Meteo). Its names come from two settings, `domain` and `project`. The Next.js app moves to the jobs repo. Nothing in Databricks or AWS is recreated, apart from one App rename.

**Architecture:**
- **Settings, not literals:** the platform's code and Terraform take `domain` and `project` as inputs. The jobs repo's `platform.yml` supplies them to CI, the generator and the MCP configs. Vitor's `.env` supplies them to laptop applies.
- **One release:** platform `3.0.0` renames the wheel to `lakehouse-platform` and the commands to `lakehouse-context`, `lakehouse-generate` and `lakehouse-task`. One jobs repo PR moves to it.

**Tech Stack:** Python 3.12 (uv), Terraform 1.17 (Databricks provider 1.145, AWS 6.74), GitHub Actions reusable workflows, Databricks Apps, Next.js 24.

**Spec:** `docs/superpowers/specs/2026-12-04-generic-platform-design.md`.

## Global Constraints

- **Today's values, unchanged:**
  - `domain = supply_chain`, `project = stockout_radar`. The derived names must equal today's: catalogs `<env>_supply_chain`; groups `supply_chain_engineers` and `supply_chain_analysts`; scopes `supply_chain_<env>`; service principals `sp_stockout_radar_{staging,prod,app}`; AWS `stockout-radar-*` and the tag `Project=stockout-radar`; jobs `stockout_radar_pipeline`, `stockout_radar_context` and `stockout_radar_context_app_restart`.
  - Every Terraform plan of every stack and env shows `No changes`, except the staging App replace in Task 6.
- **The one recreate:** the App `mcp-stockout-context` becomes `mcp-stockout-radar-context` (`mcp-${replace(project, "_", "-")}-context`). `plan_guard` allows replacing exactly that resource, through an explicit flag that only the jobs-deploy workflow passes, and only when the old name differs.
- **Repo rules (`AGENTS.md`) as always:**
  - files of at most 300 lines, no `noqa`;
  - tests through public entries, mocking only Databricks, HTTP and the clock;
  - DECISIONS rows; Conventional Commits with no AI attribution; never `--no-verify`.
- **Agents run plans only;** applies are Vitor's. The platform and AWS plans should be no-ops, so no apply is expected. If one isn't a no-op, stop and report.
- **One implementer at a time** (Sonnet), each one verified by the coordinator before merge. Merges go through a PR with CI green.
- **Compute quota:** each jobs repo merge runs the full staging pipeline, so batch the changes there into as few merges as possible.

## Review Focus

1. **A derived name that differs by one character** (an underscore against a hyphen, a plural) would make Terraform recreate a catalog or a principal. The `No changes` plans are the test. Run them for every stack and env before any merge.
2. **A missing setting must fail loudly:** the MCP server without `--domain`, the generator without `platform.yml`'s `domain`, Terraform without the variables. Silently defaulting to a domain is not allowed (no defaults in the platform).
3. **The App replace:** the old App, its service principal's grants and the restart job's `--app-name` all move to the new name in one deploy. The bridge smoke test runs through the new URL.
4. **The app's move keeps its contract test working:** it now reads `jobs/stockout_risk/contract.json` from its own repo, so `JOBS_ROOT` and the sibling checkout go away.
5. **Leftover domain words:** the acceptance grep must list every remaining hit with a reason (history, fixtures).

---

### Task 1: Settings in the Python platform (platform repo)

**Files:**
- `lakehouse/config`: `names.py`, `catalog_for(env, domain)`, and its tests.
- `lakehouse/context`: `server.py` (`--domain`, env `LAKEHOUSE_DOMAIN`), `live.py` (no `STAGING` literal; catalogs from the domain), `scaffold.py` (widget default from the domain), `answers.py` (generic examples).
- `lakehouse/generate`: reads `platform.yml` `domain`, `project` and `marts`; job names `<project>_pipeline` and `<project>_context`; the wheel URL and `package_name` from the new distribution name.
- `lakehouse/tasks/cli.py` (`--catalog` required, or `--domain`).
- `pyproject.toml`: `name = "lakehouse-platform"`, scripts `lakehouse-context`, `lakehouse-generate`, `lakehouse-task`, version `3.0.0`.
- Every module's `AGENTS.md` that names the old commands, `tests/fixtures/jobs/` (a `platform.yml` with test values), DECISIONS row 92.

**Interfaces:**
- `catalog_for(env: str, domain: str) -> str`.
- `lakehouse-context --domain <d>`, which fails with a clear message when there's no domain.
- The generator: `platform.yml` keys `version`, `domain`, `project` and `marts` (a list). A missing `domain` or `project` raises `ValueError` naming the key.
- The `RELEASE_WHEEL` URL uses `lakehouse_platform-{version}-py3-none-any.whl`.

- [ ] **Failing tests first:**
  - the generator writes `<project>_pipeline` from `platform.yml`;
  - the generator without `domain` fails with the key in the message;
  - `catalog_for("staging", "acme") == "staging_acme"`;
  - the server without a domain exits non-zero with the message;
  - `describe_table` builds SQL against `<env>_<domain>`.
- [ ] **Implement, then run** `make check` and `make test-spark`.
- [ ] **Commit:** `refactor(lakehouse): take domain and project as settings and rename the package and commands`.

### Task 2: Settings in Terraform and the plan guard (platform repo)

**Files:**
- `infra/aws/bootstrap`, `infra/aws/main`: variable `project`; names `${local.slug}-*` where `slug = replace(var.project, "_", "-")`; tags.
- `infra/databricks/platform`: variables `domain` and `project`; catalogs, groups, scopes and service principal names.
- `infra/databricks/project`:
  - variables `domain` and `project`, and `marts` read from `${jobs_root}/platform.yml` (`yamldecode`);
  - the schemas from `marts`;
  - the App name from `project`, and the restart job's name and `--app-name`.
- `infra/databricks/account`: same pattern.
- `scripts/plan_guard.py`: an `--allow-replace <address>` option, with tests; off-pattern name checks use the settings.
- `Makefile`: pass `TF_VAR_domain` and `TF_VAR_project`, and require them.
- `.env.example` and the README variable table.
- DECISIONS row 93.

- [ ] **Edit** the stacks and the guard.
- [ ] **Run** `make tf-check`.
- [ ] **Plan every stack** with `TF_VAR_domain=supply_chain TF_VAR_project=stockout_radar` set inline (Vitor's `.env` gets them in Task 5). Run bootstrap, aws, platform, and project for dev, staging and prod. Expected: `No changes` everywhere, except project staging, which shows the App replace (and its permissions and grant resources).
- [ ] **Commit:** `refactor(infra): name every resource from the domain and project settings`.

### Task 3: Workflows (platform repo)

**Files:** `.github/workflows/jobs-ci.yml`, `jobs-deploy.yml`, `jobs-release.yml`, `platform-release.yml`, `ci.yml`.

- [ ] **The reusable workflows read `domain`, `project` and `marts`** from the caller's `platform.yml` (`yq` or Python). They pass them:
  - to Terraform with `-var`;
  - to `app.yaml` (`LAKEHOUSE_DOMAIN`), along with the new App name;
  - to the commands under their new names.
- [ ] **`jobs-deploy` passes `--allow-replace`** for the App address to `plan_guard`, only when the live App name differs from the derived one.
- [ ] **`platform-release` publishes** `lakehouse_platform-<v>-py3-none-any.whl`.
- [ ] **Run** actionlint (a checksum-verified binary).
- [ ] **Commit:** `ci: pass the domain and project settings and the new command names`.

### Task 4: Generic docs (platform repo)

- [ ] **README:**
  - rewrite the top as a general Databricks platform: infra, governance, docs, compute, the agent context layer;
  - use generic examples;
  - link the jobs repo as the example domain.
  - Move the Stockout Radar story, the real-against-simulated table, the M5 and Kaggle setup and the app section into the jobs repo's README in Task 6. Leave only a link here.
- [ ] **Generic text in** `AGENTS.md`, `docs/DESIGN.md`, `GOVERNANCE.md`, `RUNBOOK.md`, `ADDING_A_JOB.md`, `NAMING.md`, `LIMITATIONS_LOG.md`, `infra/**/README.md` and `AGENTS.md`. `NAMING.md` is Vitor's: write the proposed text in the PR description and change it only after his yes. It's fine to use a placeholder like `<domain>`.
- [ ] **Run the acceptance grep** and list each remaining hit with its reason in the PR body.
- [ ] **Commit:** `docs: describe the platform without a domain`.
- [ ] **Open one PR** for Tasks 1–4. CI must be green. Merge it, then tag `platform-v3.0.0` and check that the release has the wheel.

### Task 5: Vitor's `.env` (Vitor)

- [ ] **Print these lines for Vitor:**
  ```bash
  echo "TF_VAR_domain=supply_chain" >> .env
  echo "TF_VAR_project=stockout_radar" >> .env
  ```
- [ ] **Then he runs** `make tf-plan-platform` and `make tf-plan-aws`. Both must say `No changes`; no apply is needed.

### Task 6: The jobs repo moves to 3.0.0 and takes the app (jobs repo)

- [ ] **`platform.yml`:** `version: 3.0.0`, `domain: supply_chain`, `project: stockout_radar`, `marts: [stockout_risk]`.
- [ ] **The pins:** the workflow refs `@platform-v3.0.0`, `pyproject.toml` (the new wheel name and URL), and `jobs/_generate.ipynb`.
- [ ] **The MCP configs:** `lakehouse-context --domain supply_chain --bridge https://mcp-stockout-radar-context-7474646993089421.aws.databricksapps.com`. Check that the URL pattern matches the App naming.
- [ ] **Regenerate `resources/`:** only `package_name`, `entry_point` and the wheel URL may change, and the job names stay.
- [ ] **Move the app in:**
  - copy `frontend/` from the platform (keep history with `git subtree split` if it's simple, otherwise copy and note it);
  - the contract test reads `../jobs/stockout_risk/contract.json` with no `JOBS_ROOT`;
  - the app's env file is `frontend/.env.local` or the jobs repo's own `.env`, documented with no values (`DATABRICKS_HOST`, `DATABRICKS_WAREHOUSE_ID`, `DATABRICKS_APP_CLIENT_ID`, `DATABRICKS_APP_CLIENT_SECRET`, `APP_ENV`, renamed from `STOCKOUT_RADAR_ENV`);
  - add a `frontend` job to `ci.yml` (Node 24, `npm ci`, `npm run check`), and add `ci / frontend`, or the job's actual check name, to the jobs repo's ruleset after the first run;
  - say how `make sp-secrets TARGETS=env` now writes the app's secrets, or document the manual step.
- [ ] **The README** takes the Stockout Radar story from the platform.
- [ ] **Local proof:**
  - `validate`, `generate` with no diff, the fast tests, and the Spark tests;
  - `npm run check`;
  - `databricks bundle validate -t dev`;
  - a dev deploy, then run the context job.
- [ ] **Open the PR and merge when CI is green** (one staging run). The deploy must end `SUCCESS`:
  - Terraform replaces the App;
  - the new App is `RUNNING`;
  - the pipeline and the context graph end `SUCCESS`;
  - the bridge smoke test passes through the new URL;
  - `ops.context_calls` gets new rows.
- [ ] **Tag `v3.0.0` in the jobs repo.** Vitor approves prod. Prod's row counts must match a baseline taken just before.

### Task 7: The platform drops the app (platform repo)

- [ ] **Delete** `frontend/`, the `frontend` job in `ci.yml`, and `.jobs/` from `.gitignore`.
- [ ] **Update the README, `AGENTS.md` and CODEOWNERS,** and `tests/test_codeowners.py`.
- [ ] **Remove `frontend`** from the platform `main` ruleset's required checks (`gh api` PUT on the ruleset).
- [ ] **Run the final acceptance grep.** Open the PR and merge it when CI is green.

## Rollback

- **The jobs repo:** revert its 3.0.0 PR (back to `platform-v2.1.0`, and the old App name returns on the next deploy).
- **The platform:** revert the merge. Tags `platform-v2.1.0` and `pre-split` stay.
