# Stockout Radar

> **Status: under construction.** Commands below describe the finished project; see `docs/DESIGN.md` for the build plan.

Which stores risk running out of an item next week, and why?

Stockout Radar answers that question with a Databricks lakehouse built entirely as code. Real Walmart M5 sales and real historical weather flow from an API and legacy files through bronze, silver and gold Delta tables into a Kimball star schema. A local Next.js app reads the gold layer through a service principal, shows data quality checks and pipeline status, and can trigger the pipeline.

- **Databricks:** Unity Catalog, Lakeflow Jobs (PySpark and SQL tasks), Auto Loader, Delta MERGE, SQL warehouse, service principals with OAuth M2M, Asset Bundles
- **Infrastructure as code:** Terraform for Databricks and AWS, with remote state in S3
- **CI/CD:** GitHub Actions with OIDC, deploys to dev, staging and prod
- **App:** Next.js reading Databricks through the official SQL driver and REST APIs

```mermaid
flowchart LR
  subgraph Sources
    A[Open-Meteo API<br/>real weather]
    B[M5 legacy extract<br/>wide CSV]
    C[M5 weekly feed<br/>long CSV]
  end
  subgraph Databricks["Databricks · prod_supply_chain"]
    L[stockout_radar_landing<br/>volumes]
    BR[stockout_radar_bronze<br/>Auto Loader]
    SI[stockout_radar_silver<br/>MERGE + quality]
    GO[stockout_radar_gold<br/>star schema]
    WH[(SQL warehouse)]
  end
  APP[Next.js app<br/>localhost:3000]
  A -- job task --> L
  B -- make upload --> L
  C -- make replay --> L
  L --> BR --> SI --> GO --> WH
  WH -- service principal<br/>OAuth M2M --> APP
  APP -- Jobs API run-now --> Databricks
```

## Real vs simulated

| Data | Source | Status |
|---|---|---|
| Daily unit sales, prices, calendar, store and item IDs | Walmart M5 (Kaggle) | **Real** |
| Daily temperature and precipitation | Open-Meteo archive API | **Real** |
| Inventory on hand, purchase orders, lead times, supplier delays | `stockout_radar_silver.sim_*` tables | **Simulated** (deterministic, seeded, labeled `data_source = 'SIMULATED'`) |
| Test data | `scripts/generate_synthetic.py` | **Synthetic** (tests only) |

M5 has no inventory data, so inventory is simulated. The pipeline replays history: its "today" is 2016-04-24, the last day of the M5 subset. This is a personal portfolio project, not production software.

## Requirements

| Tool | Version | Used for |
|---|---|---|
| git | any recent | Source control |
| make | any recent | Runs every project command (macOS: included with the Xcode command line tools) |
| Python | 3.12 | Pipeline code (same version as Databricks serverless) |
| uv | 0.13 or later | Python environments and packages |
| Node.js + npm | 24 LTS or later | The app |
| Terraform | 1.10 or later | Databricks and AWS infrastructure (needs S3 native state locking) |
| Databricks CLI | 1.28 or later | Login, bundle deploy and run |
| AWS CLI | v2 | Terraform state, OIDC role, budget |
| Java | 17 | Local PySpark tests only |
| gitleaks | 8.x | Secret scanning (pre-commit and CI) |
| GitHub CLI | 2.x | Optional: repo, secrets, environments |

Accounts: a [Databricks Free Edition](https://www.databricks.com/learn/free-edition) workspace, an AWS account (expected cost about US$0 a month), a Kaggle account, a GitHub account.

## Setup

### 1. Install the tools

macOS (Homebrew):

```bash
brew install git uv node terraform awscli openjdk@17 gitleaks gh
brew tap databricks/tap && brew install databricks
uv python install 3.12
```

Linux (bash, no root needed except for the apt-get line):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash && nvm install --lts
curl -fsSL https://raw.githubusercontent.com/databricks/setup-cli/main/install.sh | sh
sudo apt-get install -y make libatomic1 openjdk-17-jdk   # libatomic1: Node needs it on minimal Ubuntu
uv python install 3.12
# Terraform: https://developer.hashicorp.com/terraform/install
# AWS CLI v2: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html
# gitleaks:   https://github.com/gitleaks/gitleaks/releases
```

### 2. Clone and install

```bash
git clone https://github.com/<you>/stockout-radar.git && cd stockout-radar
cp .env.example .env
make setup          # Python env, pre-commit hooks, frontend packages
```

Load `.env` into any new shell before running commands:

```bash
set -a; source .env; set +a
```

### 3. Databricks

1. Sign up for [Free Edition](https://www.databricks.com/learn/free-edition). Choose **Free Edition**, not the free trial.
2. Copy the workspace URL from the browser address bar into `.env` as `DATABRICKS_HOST` (`https://dbc-….cloud.databricks.com`).
3. Log in with the CLI (OAuth, no token needed):
   ```bash
   set -a; source .env; set +a
   databricks auth login --host "$DATABRICKS_HOST" --profile stockout-radar
   databricks current-user me -p stockout-radar
   ```
   If it fails with `state mismatch`, close old login tabs and run it again with `BROWSER=echo`, then open the printed URL in a private window.
4. Copy the SQL warehouse ID into `.env` as `DATABRICKS_WAREHOUSE_ID`:
   ```bash
   databricks warehouses list -p stockout-radar
   ```
5. Create the two account groups in the workspace UI: **Settings → Identity and access → Groups → Add group**, named `supply_chain_engineers` and `supply_chain_analysts`; add yourself to `supply_chain_engineers`. (Unity Catalog grants need account groups; Terraform can't create them on Free Edition.)
6. Create the platform: catalogs, service principals, grants, warehouse permissions.
   ```bash
   make catalogs        # Free Edition: catalogs are created with SQL, then Terraform adopts them
   make tf-platform
   ```
7. Create the service principal OAuth secrets. They are written to `.env` (app) and to GitHub environment secrets (staging, prod), never printed.
   ```bash
   make sp-secrets
   ```
   The secrets last 90 days. Each `make sp-secrets` run creates a new secret (the old ones expire), so run it again to rotate them. Until the GitHub repository exists, run `make sp-secrets TARGETS=env`.
8. Create this project's schemas, volumes and grants in each environment:
   ```bash
   make tf-project ENV=dev
   make tf-project ENV=staging
   make tf-project ENV=prod
   ```

### 4. AWS

1. Create an AWS account and enable MFA on the root user. Don't create root access keys.
2. Create an admin identity for the CLI and log in:
   - Enable IAM Identity Center.
   - Add a user.
   - Create a permission set from the `AdministratorAccess` policy.
   - Assign the user and the permission set to your AWS account.
   ```bash
   aws configure sso --profile stockout-radar --use-device-code
   aws sts get-caller-identity --profile stockout-radar
   ```
   When the session expires, log in again with `aws sso login --profile stockout-radar --use-device-code`.
3. Check whether the account already has a GitHub OIDC provider, and set `TF_VAR_create_github_oidc_provider` in `.env` to `false` if it does:
   ```bash
   aws iam list-open-id-connect-providers --profile stockout-radar
   ```
4. Create the Terraform state bucket, then copy the printed bucket name into `.env` as `TF_STATE_BUCKET`:
   ```bash
   make tf-bootstrap
   ```
5. Create the GitHub Actions role and the US$1 budget alert. Confirm the subscription email AWS sends you.
   ```bash
   make tf-aws
   ```
6. In the Billing console, open **Cost allocation tags** and activate `Project` (it appears after step 5 and can take up to 24 h).

### 5. Environment variables

| Variable | Where to get it |
|---|---|
| `DATABRICKS_HOST` | Workspace URL in the browser address bar |
| `DATABRICKS_CONFIG_PROFILE` | Profile name used in `databricks auth login` (default `stockout-radar`) |
| `DATABRICKS_WAREHOUSE_ID` | `databricks warehouses list -p stockout-radar`, or SQL Warehouses → Connection details → last segment of the HTTP path |
| `DATABRICKS_APP_CLIENT_ID` | Written by `make sp-secrets` (`sp_stockout_radar_app` application ID) |
| `DATABRICKS_APP_CLIENT_SECRET` | Written by `make sp-secrets` |
| `STOCKOUT_RADAR_ENV` | `dev`, `staging` or `prod`; the environment the app reads. Default `prod`, because the app's service principal only has grants in prod |
| `KAGGLE_API_TOKEN` | kaggle.com → Settings → API → Create new token |
| `AWS_PROFILE` | Profile name from `aws configure sso` |
| `AWS_REGION` | Your choice; default `us-east-1` |
| `TF_STATE_BUCKET` | Printed by `make tf-bootstrap` |
| `TF_VAR_alert_email` | Your email for the budget alert |
| `TF_VAR_github_repository` | `<owner>/<repo>` of your fork |
| `TF_VAR_create_github_oidc_provider` | `true`, unless step 4.3 found an existing provider |

GitHub secrets for CI (not in `.env`):

| Secret | Scope | Value |
|---|---|---|
| `DATABRICKS_HOST` | Repository | Same as `.env` |
| `AWS_ROLE_ARN`, `TF_STATE_BUCKET`, `AWS_REGION` | Repository | Printed by `make tf-aws`; same as `.env` |
| `DATABRICKS_CLIENT_ID`, `DATABRICKS_CLIENT_SECRET` | Environments `staging` and `prod` | Set by `make sp-secrets`; valid 90 days, rotate by running it again |
| `ALERT_EMAIL` | Repository | Same as `TF_VAR_alert_email` |

GitHub variable for CI (not secret):

| Variable | Scope | Value |
|---|---|---|
| `APP_APPLICATION_ID` | Repository | `terraform -chdir=infra/databricks/platform output -json service_principal_application_ids \| jq -r .app`; lets the app run the prod job |

### 6. Load data and run the pipeline

1. Accept the [M5 competition rules](https://www.kaggle.com/competitions/m5-forecasting-accuracy/rules) on Kaggle.
2. Download, subset and split the data, then upload it to the landing volume:
   ```bash
   make data
   make upload ENV=dev
   ```
3. Deploy and run the job:
   ```bash
   make deploy ENV=dev
   make run ENV=dev
   ```
4. Release the next week of sales and run again (weeks 1 to 4):
   ```bash
   make replay WEEK=1 ENV=dev && make run ENV=dev
   ```

### 7. Run the app

```bash
cd frontend
npm install
npm run dev        # http://localhost:3000
npm run check      # ESLint, tsc --noEmit, Vitest
```

The app reads the environment in `STOCKOUT_RADAR_ENV` using the `sp_stockout_radar_app` service principal.

## CI/CD

| Trigger | Workflow | What happens |
|---|---|---|
| Pull request and push to `main` | `ci.yml` | Jobs `python` (`make check`), `spark` (local Spark tests), `gitleaks`, `terraform` (fmt and validate, all stacks), `tf-plan` (staging project plan and plan guard, same-repo runs only), `bundle` (validate for staging, same-repo runs only), `frontend` (lint, typecheck, tests) |
| Merge to `main`, or manual run with `target=staging` | `deploy.yml` | Deploy the bundle to **staging**, run the job, check gold row counts |
| Manual run with `target=prod` | `deploy.yml` | Deploy to staging first, then deploy the bundle to **prod** (no job run; approval in the `prod` environment once the repo is public) |

Terraform `apply` is always run by a person, never by CI.

## Documentation

- `docs/DESIGN.md`: architecture, data model, identities, build plan
- `docs/NAMING.md`: catalog, schema, table, column and identity naming
- `docs/DECISIONS.md`: decision log
- `docs/LIMITATIONS_LOG.md`: Databricks Free Edition limits found and their workarounds
- `docs/RUNBOOK.md`: operating, debugging and recovering the pipeline

## Cost and teardown

| Resource | Expected monthly cost |
|---|---|
| Databricks Free Edition | US$0 (daily fair-use quota) |
| S3 Terraform state | under US$0.01 |
| IAM role, AWS Budget, SNS email | US$0 |
| GitHub Actions | US$0 for public repos |

```bash
make teardown      # project stacks (dev, staging, prod) and the AWS main stack; the shared platform stack and the state bucket are removed by hand with the printed steps
```

## Next steps

- **Run the app on AWS ECS Fargate.** Add a multi-stage Dockerfile (Next.js `standalone` output, non-root user, `/api/health`), publish the image to a registry, and add a Terraform stack for the ECS service, task definition and load balancer. Secrets come from SSM Parameter Store through the task definition. Not deployed by default because it costs about US$25 a month.
- **MCP server over gold**, so an AI assistant can answer stockout questions with read-only tools.
- **Lakebase or Delta Sharing** as a serving layer for other applications.
- **Weather as a forecast input** and a measured backtest.

## License

MIT for the code. The M5 data is not included and is subject to the Kaggle competition rules.
