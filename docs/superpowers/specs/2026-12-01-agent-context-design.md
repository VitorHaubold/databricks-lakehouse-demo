# Agent context layer and the jobs repo split: design

Status: draft for Vitor's approval (2026-12-01). Brainstormed with Vitor in the session of 2026-12-01.

## 1. Intent

Engineers may use any coding agent and any model (a company Claude account, a personal one, Copilot, Cursor, Codex). The organisation wants every session to follow its rules *while it develops*, not to be caught after the fact.

The answer is to make connecting to the platform the cheapest way to work. The platform serves small, live, authenticated context through MCP, which every mainstream agent speaks. An agent that connects gets the rules, the table graph and the checks at the moment it needs them, for a few hundred tokens each. An agent that does not connect still meets the same checks before anything lands, so the gate stays only as a backstop.

Engineers should also see only what they work on. The plumbing (Terraform, the shared Python, CI, the generator) moves out of their way into the platform repo, and the jobs live in their own repo.

### Goals

- Any MCP-capable agent, opened in the jobs repo, connects to the platform's context server with no setup beyond the Databricks CLI login the engineer already has.
- The context is queried, not pre-loaded: a short map at session start, then tool calls for exactly the table, rule or job at hand.
- The rules have one owner (the platform), one version, and one implementation, used by the agent tool, the jobs repo CI and the generator alike.
- Admins can see which tools agents call and which rules fail, once the server runs as a Databricks App (phase 4).
- The jobs repo holds only job folders and what deploys them. Engineers never need the platform repo.
- Everything stays under US$1 a month: Free Edition, public GitHub repositories, no new AWS resource.

### Non-goals

- Proving what an agent read or obeyed. Context lives on the client; no server can attest it (discussed and accepted).
- Hiding the platform code. The goal is focus, not confidentiality, so both repositories stay public.
- A single writer (the `submit_change` tool that alone opens pull requests). Deferred: it is a gate, and this design is about the pull. It can come later on top of phase 1's validator.
- Neo4j or another graph database. The graph is small and lives in Delta tables; Free Edition cannot host a graph database.

### Anti-goals (failure even if it works)

- Two copies of a rule: one in the agent tool and another in CI.
- An engineer needing the platform repo, Terraform, or AWS to add a job.
- A credential stored anywhere new (no AWS secret, no new GitHub token for engineers).
- Breaking what the README promises today, or the `v1.0.0` behavior, during the move.

## 2. Approaches considered

**Where the MCP server runs.**
1. Local process over stdio, started by the agent (`uvx`), reading the context from Unity Catalog as the engineer. Works with every client, no hosting, the engineer's grants apply. No central log of tool calls.
2. Databricks App over HTTP. One version for everyone and a central log, but on Free Edition it stops 24 hours after each start, the documented sign-in for outside clients needs an account-level OAuth integration (Free Edition has no account console), and acting as the engineer needs the App's user authorization, which may be missing.
3. **Chosen: one server, both transports.** Ship the local mode first (phase 2); deploy the same code as an App in phase 4 if the probes pass, restarted daily by a scheduled Databricks job (no AWS Lambda: same result, but a new identity, a stored secret and a Terraform stack).

**The repositories.**
- a. **Chosen: two repositories.** The current `databricks-lakehouse-demo` stays the platform (its URL, history, README and releases are what reviewers already have). A new public repository holds the jobs.
- b. One repository, focus only through the MCP server. Cheaper, but engineers still clone the plumbing.

## 3. Architecture

```
platform repo (databricks-lakehouse-demo)            jobs repo (stockout-radar-jobs, name to confirm)
  infra/, frontend/, docs/                             jobs/<name>/   numbered steps + settings.yml
  lakehouse/ (wheel)                                   jobs/_generate.ipynb
    config, quality, runtime, tasks                    databricks.yml, resources/ (generated)
    validate   ← the rules, as code (new)              tests/          the job notebooks' Spark tests
    generate   ← the generator, moved from scripts/    .mcp.json, .cursor/mcp.json, .vscode/mcp.json
    context    ← graph build + MCP server (new)        AGENTS.md       three lines: connect, then ask
  .github/workflows/                                   .github/workflows/  thin callers, pinned to a
    reusable: jobs-ci, jobs-deploy, jobs-release           platform tag
  release: wheel as a GitHub release asset

          staging deploy (jobs repo CI, as the staging SP)
                │ after the bundle deploy and run
                ▼
   staging_supply_chain.ops.context_nodes / context_edges / context_rules
                ▲
                │ SQL as the engineer (engineers already read staging)
   MCP server: local stdio (phase 2) or Databricks App (phase 4)
                ▲
   any agent in the jobs repo
```

### 3.1 The rules as code (`lakehouse.validate`)

- Every rule an agent must follow becomes a check function with a stable id, a one-paragraph text and a fix hint. Examples: notebook steps are linear (today's `tests/test_job_notebook_style.py`), `settings.yml` keys and values, step file names, one owning job per table, every `CREATE` names `f"{catalog}..."`, no hard-coded catalog, a job touches only its own folder.
- One entry: `validate(jobs_dir, changed=None) -> list[Violation]`, where `Violation` has `rule_id`, `path`, `line`, `message`, `fix`. Deterministic, no Spark, no network, under a second.
- `get_rules(topic)` reads the same registry, so the text an agent reads is the text of the check that runs.
- The jobs repo CI runs `validate` as its first, required check. The existing style test is replaced by it, not duplicated.

### 3.2 The graph

Built from what already exists, never maintained by hand:
- **Nodes:** jobs, steps, tables and views (with columns, types, comments and tags from Unity Catalog), landing volumes, rules.
- **Edges:** `job OWNS table` (discovery's `declared_by`), `job RUNS_AFTER table` (`settings.yml`), `step READS table` and `step WRITES table` (parsed from the steps where possible; Unity Catalog lineage system tables if Free Edition exposes them, to probe), `rule APPLIES_TO step kind`.
- Written as three Delta tables in `staging_supply_chain.ops` (`context_nodes`, `context_edges`, `context_rules`) by a step at the end of every staging deploy, so the graph is always what is on `main`. Staging is chosen because engineers already read it and it is what passed CI; dev changes per engineer.
- The tables are declared and drift-checked like every other table.

### 3.3 The MCP server (`lakehouse.context`)

Tools, each answering in a few hundred tokens:

| Tool | Returns |
|---|---|
| `start_here()` | The short map: what the repo is, the rule topics, which tool answers what. The jobs repo's `AGENTS.md` says to call it first |
| `get_rules(topic)` | The rules of one topic (notebook step, SQL step, settings, quality rules, incremental silver), with ids |
| `describe_table(name)` | Columns, types, comments, tags, owning job, row count and last update in staging |
| `lineage(name)` | Upstream and downstream tables and jobs |
| `job_info(name)` | Steps, schedule or `run_after`, tables owned and read |
| `scaffold_job(name, kind)` | The files of a new job folder, correct by construction (the agent writes them) |
| `validate(files)` | `lakehouse.validate` on the agent's working copy, violations with rule text and fix |
| `job_status(name)` / `explain_failure(run_id)` | The latest runs and failures from `ops.pipeline_runs`, `dq_results`, `quarantine` |

- Same code, two transports: stdio for the local mode, streamable HTTP for the App.
- Local mode authenticates with the engineer's Databricks CLI profile and queries through the SQL warehouse, so the engineer's grants decide what it can see.
- The server refuses to start when it is older than the minimum version stored in `context_rules`, so a stale laptop cannot serve old rules.
- The wheel's `context` extra carries the MCP SDK, so job runs never install it.

### 3.4 The jobs repo

- **Contents:** `jobs/`, `jobs/_generate.ipynb`, `databricks.yml`, generated `resources/`, `tests/` for the existing jobs' notebook tests, the three committed MCP config files, a three-line `AGENTS.md`, `CODEOWNERS`, and thin workflows.
- **The platform as a pinned dependency:** one version string in `databricks.yml` (a bundle variable). Job tasks install the wheel from the platform's GitHub release URL (to probe on serverless); CI checks out the platform at that tag for the reusable workflows, the generator and Terraform.
- **Moving the folders:** `git subtree split` keeps their history; the platform repo then deletes `jobs/` and `tests/` for jobs in one commit.
- **`dq_checks` and discovery** no longer import a `jobs` package. They take the job folders' path as a parameter: the bundle's synced workspace files at run time, a checkout in CI.
- **Engineer flow in the workspace UI** stays as in `docs/ADDING_A_JOB.md`: a Git folder of the jobs repo, Run all in `jobs/_generate` (which installs the pinned wheel), Deploy to dev from the Deployments panel.
- **CI:**
  - `ci.yml` calls the platform's reusable `jobs-ci`: validate, generate and diff, notebook tests;
  - `deploy.yml` calls `jobs-deploy`: project Terraform plan, guard and apply, bundle deploy, run, graph build;
  - `release.yml` calls `jobs-release` on a tag.
- **Secrets and identities:** the GitHub environments `staging` and `prod`, their service principal secrets and the AWS role trust move to the jobs repo. The AWS role must trust the jobs repo's environments, a change to `infra/aws/main` that Vitor applies. The platform repo keeps CI for its own tests and the app.
- **The platform's release:** a tag builds the wheel and attaches it to a GitHub release. Upgrading the jobs is a one-line pull request in the jobs repo that bumps the pin, and staging proves it.

### 3.5 The App and its restart (phase 4, only if the probes pass)

- The same server deployed as a Databricks App (`mcp-` prefix as the docs advise). Free Edition allows 3 Apps per account.
- A scheduled Databricks job in the platform's bundle stops and starts it daily at 04:00 UTC, resetting the 24-hour stop. About two minutes of downtime a night.
- Clients reach it through a small local bridge that forwards the engineer's CLI token, unless the probes find a native path.
- Tool calls are logged to an `ops` table (who, which tool, which rule failed), which is the admins' view of agent work.
- If a probe fails, local mode stays the product and the App waits for a paid workspace.

## 4. Phases

Each phase ships on its own and leaves the repo working.

0. **Probes in dev, no repo change:**
   - an App deploys on Free Edition and serves a hello-world MCP tool;
   - a CLI OAuth token can call it;
   - whether user authorization exists;
   - whether App compute counts against the daily quota;
   - a serverless job task installs a wheel from a GitHub release URL;
   - whether Unity Catalog lineage system tables are readable.
1. **`lakehouse.validate`** in the current repo; the style test and the other job checks move into it; CI runs it.
2. **The graph and the local MCP server** in the current repo. Vitor's own sessions use it first; the README gets a section.
3. **The split:**
   - the generator moves into the wheel;
   - discovery takes a path;
   - the platform releases the wheel;
   - the reusable workflows;
   - the jobs repo with history;
   - secrets and AWS trust moved (Vitor applies);
   - the platform deletes `jobs/`.

   Staging and prod must show the same tables and row counts before and after.
4. **The App and its restart job**, if phase 0 allows.

## 5. Constraints

- Free Edition: serverless only, one warehouse, 5 concurrent tasks, a daily compute quota, no account console, Apps limited to 3 and stopped after 24 hours.
- Cost under US$1 a month. Nothing in AWS changes except the role's trust policy.
- Repo rules from `AGENTS.md` apply to both repositories. The jobs repo gets its own short `AGENTS.md`, which points to the MCP server.
- Notebook steps stay linear scripts; this design adds no Python an engineer writes.

## 6. Settled points (from the builder check)

Already true today, kept as is:
- **Engineers and grants.** `supply_chain_engineers` already has read on staging and prod (including `ops`) and use of the warehouse ([GOVERNANCE.md](../../GOVERNANCE.md)). Today Vitor is the only member; the design works the same for any member.
- **Terraform in CI.** Since v1, CI applies the project stack of staging and prod as that environment's service principal, after `plan_guard`, on merge and on tag. The reusable `jobs-deploy` does exactly that from the jobs repo. The state bucket and keys (`databricks/project/<env>.tfstate`) stay the same.
- **AWS role trust.** It trusts only the `staging` and `prod` environments, now of the jobs repo instead of the platform repo. Pull requests get no AWS access.
- **A public repo holding environment secrets.** The same model as today's public platform repo:
  - CI on pull requests uses `pull_request` (never `pull_request_target`), so forks get no secrets;
  - `jobs-ci` needs no secrets;
  - `staging` deploys only from `main` (environment branch policy);
  - `prod` deploys only from a tag and waits for Vitor's approval.
- **`datamarts/` and `lakehouse.silver`** were deleted in v1, so the jobs repo has no Python package, only steps and tests.

Settled by the designer (Vitor can overrule any of them):
- **Work in progress is in the graph in local mode.** The local server runs discovery on the working copy's `jobs/` and merges it over the staging graph, so a new job's tables and edges show up before they reach `main`. It reuses discovery's parser; no new parsing. The App cannot see a working copy, so it serves `main` only.
- **Live numbers per environment.** `describe_table` and `job_status` take `env` (default `staging`; `dev` reads the engineer's own dev objects; `prod` is read-only like the rest). Only staging holds `context_*` tables, so there is one writer.
- **`validate` takes file contents, not paths:** `validate(files: dict[str, str])` mapping repo paths to text. That works over stdio and HTTP alike, and phase 1 builds it this way.
- **Fallback if serverless can't install the wheel from a release URL:**
  - In CI, the deploy downloads the release asset and the bundle uploads it as a local artifact.
  - In the workspace UI, `jobs/_generate` downloads it into the bundle folder before Deploy.
  - Serverless already reaches the internet (the M5 ingest downloads from Kaggle), and the bundle already deploys with existing credentials, so no new credential is needed.
- **MCP config files:**
  - They run `uvx --from <release wheel URL at the pinned version> stockout-context`, with no per-engineer values.
  - The server uses `DATABRICKS_CONFIG_PROFILE` when set and the CLI's default profile otherwise. It takes the warehouse from `DATABRICKS_WAREHOUSE_ID` when set, otherwise the workspace's only warehouse.
  - The pin bump updates `databricks.yml` and the three config files in the same pull request.
  - The staging deploy writes the pinned version into `context_rules` as the minimum version.

## 7. Decisions this needs from Vitor

- **Decided 2026-12-01: the jobs repo deploys.**
  - A merge to the jobs repo's `main` deploys staging; a `v*` tag there releases prod after Vitor's approval.
  - The platform repo's tags only build and publish the wheel (`platform-v*`). Its Actions run the platform's tests, the app's checks and the wheel release.
  - The deploy logic stays in the platform repo as the reusable workflows.
  - Phase 3 is accepted only after a prod release from the jobs repo shows the same tables and row counts as before.
  - The `v1.0.0` tag and its history stay in the platform repo.
- New modules `lakehouse.validate`, `lakehouse.generate` and `lakehouse.context` (module map), and the MCP Python SDK as a dependency in an optional extra (DECISIONS).
- The new repository's name, and `ops.context_*` as table names (NAMING).
- Staging as the graph's home.
- The AWS trust change and moving the environment secrets (applied by Vitor).

## 8. Left to the builder

- The exact check list in `validate` beyond those named, and their ids.
- Parsing reads and writes from steps: best effort; an unparsed step simply has fewer edges.
- Tool response formats, as long as each stays small.
- The bridge's implementation in phase 4.
