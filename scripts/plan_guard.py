"""Check a `terraform show -json` plan before anyone applies it.

Fails when the plan deletes or replaces anything (unless allowed by address), touches a resource
type that has no rule below, names something outside the patterns of the `domain` and `project`
settings, or creates an AWS resource without the project tags. Schema names must be the base
schemas (`BASE_SCHEMAS`) or a mart listed in `platform.yml`, and a landing volume must match a
`jobs/*` folder with `landing_volume: true`; both are read from the jobs repo (`--repo-root`).
`--allow-delete ADDRESS` permits a delete or replace of that address; `--allow-replace ADDRESS`
permits only a replace whose `name` changed (a rename). Run it through the `make tf-*` targets
and in CI.
"""

import argparse
import json
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

DOMAIN_VARIABLE = "TF_VAR_domain"
PROJECT_VARIABLE = "TF_VAR_project"
REPO_ROOT = Path(__file__).resolve().parents[1]
BASE_SCHEMAS = frozenset({"landing", "bronze", "silver", "conformed", "ops", "gold"})


@dataclass(frozen=True)
class Rule:
    attribute: str | None  # attribute holding the name; None = allowed without a name check
    pattern: str | None
    search: bool = False  # True: the pattern may match anywhere; False: from the start
    create_only: bool = False  # True: any action other than a plain create is a violation


def name_rules(domain: str, project: str) -> dict[str, Rule]:
    """The name pattern of every resource type, derived from the two settings (see NAMING.md)."""
    slug = re.escape(project.replace("_", "-"))
    domain, project = re.escape(domain), re.escape(project)
    bucket, aws_name, topic_arn = f"^{slug}-", f"^{slug}-", f":{slug}-"
    scope = f"^{domain}_(dev|staging|prod)$"
    return {
        "aws_s3_bucket": Rule("bucket", bucket),
        "aws_s3_bucket_versioning": Rule("bucket", bucket),
        "aws_s3_bucket_public_access_block": Rule("bucket", bucket),
        "aws_s3_bucket_server_side_encryption_configuration": Rule("bucket", bucket),
        "aws_s3_bucket_ownership_controls": Rule("bucket", bucket),
        "aws_s3_bucket_lifecycle_configuration": Rule("bucket", bucket),
        "aws_s3_bucket_policy": Rule("bucket", bucket),
        "aws_iam_role": Rule("name", aws_name),
        "aws_iam_role_policy": Rule("role", aws_name),
        "aws_iam_openid_connect_provider": Rule(
            "url", r"^(https://)?token\.actions\.githubusercontent\.com$", create_only=True
        ),
        "aws_sns_topic": Rule("name", aws_name),
        "aws_sns_topic_policy": Rule("arn", topic_arn, search=True),
        "aws_sns_topic_subscription": Rule("topic_arn", topic_arn, search=True),
        "aws_budgets_budget": Rule("name", aws_name),
        "databricks_catalog": Rule("name", f"^(dev|staging|prod)_{domain}$"),
        "databricks_schema": Rule(None, None),  # the name is checked against the schemas
        "databricks_volume": Rule("schema_name", "^(landing|ops)$"),
        "databricks_secret_scope": Rule("name", scope),
        "databricks_secret_acl": Rule("scope", scope),
        "databricks_group": Rule("display_name", f"^{domain}_(engineers|analysts)$"),
        "databricks_service_principal": Rule("display_name", f"^sp_{project}_(staging|prod|app)$"),
        "databricks_sql_endpoint": Rule("name", "^Serverless Starter Warehouse$"),
        # The context App (staging) and the job that restarts it nightly: exactly these two names.
        "databricks_app": Rule("name", f"^mcp-{slug}-context$"),
        "databricks_job": Rule("name", f"^{project}_context_app_restart$"),
        # These only attach to the objects above.
        "databricks_grants": Rule(None, None),
        "databricks_grant": Rule(None, None),
        "databricks_permissions": Rule(None, None),
        "databricks_group_member": Rule(None, None),
        "databricks_entitlements": Rule(None, None),
    }


# Their name points at a parent created in the same plan, so it is unknown until apply.
# The parent is name-checked on its own.
CHILD_TYPES = frozenset(
    {
        "aws_sns_topic_policy",
        "aws_sns_topic_subscription",
        "aws_iam_role_policy",
        "aws_s3_bucket_versioning",
        "aws_s3_bucket_public_access_block",
        "aws_s3_bucket_server_side_encryption_configuration",
        "aws_s3_bucket_ownership_controls",
        "aws_s3_bucket_lifecycle_configuration",
        "aws_s3_bucket_policy",
    }
)


def _name_violation(rule: Rule, rtype: str, change: dict) -> str | None:
    """Return what is wrong with the resource's name attribute, or None."""
    if rule.attribute is None or rule.pattern is None:
        return None
    side = change.get("after") or change.get("before")  # a plain delete has no `after`
    value = (side or {}).get(rule.attribute)
    if value is None and (change.get("after_unknown") or {}).get(rule.attribute) is True:
        if rtype in CHILD_TYPES:
            return None
        return f"{rule.attribute} is unknown at plan time; it must be known to check its name"
    match = re.search if rule.search else re.match
    if not isinstance(value, str) or not match(rule.pattern, value):
        return f"{rule.attribute} {value!r} does not match {rule.pattern}"
    return None


def _landing_job_volumes(repo_root: Path) -> set[str]:
    """Names of the jobs/* folders whose settings.yml has `landing_volume: true`."""
    names = set()
    for path in (repo_root / "jobs").glob("*/settings.yml"):
        settings = yaml.safe_load(path.read_text()) or {}
        if not path.parent.name.startswith("_") and settings.get("landing_volume") is True:
            names.add(path.parent.name)
    return names


def _schemas(repo_root: Path) -> frozenset[str]:
    """The base schemas and the marts that `platform.yml` in `repo_root` lists."""
    path = repo_root / "platform.yml"
    marts = (yaml.safe_load(path.read_text()) or {}).get("marts") if path.exists() else None
    return BASE_SCHEMAS | frozenset(marts or [])


def _folder_violation(rtype: str, change: dict, repo_root: Path) -> str | None:
    """Schemas must be the project's, and landing volumes must match the repo's job folders."""
    side = change.get("after") or change.get("before") or {}
    if rtype == "databricks_schema" and side.get("name") not in _schemas(repo_root):
        return f"name {side.get('name')!r} is not one of the project's schemas"
    if rtype == "databricks_volume":
        schema, name = side.get("schema_name"), side.get("name")
        if schema == "landing" and name not in _landing_job_volumes(repo_root):
            return (
                f"landing volume {name!r} has no jobs/<name>/settings.yml with landing_volume: true"
            )
        if schema == "ops" and name != "checkpoints":
            return f"ops volume {name!r} is not 'checkpoints'"
    return None


def _delete_violation(rc: dict, allow_delete: frozenset[str], allow_replace: frozenset[str]) -> str:
    """What is wrong with a plan that deletes or replaces this resource; '' when it is allowed."""
    address, change = rc["address"], rc["change"]
    actions = change["actions"]
    if address in allow_delete:
        return ""
    kind = "replace" if "create" in actions else "delete"
    if address in allow_replace and kind == "replace":
        before, after = change.get("before") or {}, change.get("after") or {}
        if before.get("name") != after.get("name"):
            return ""
        return (
            f"replace keeps the name {after.get('name')!r}; --allow-replace only permits a rename"
        )
    return f"{kind} is not allowed (pass --allow-delete {address} to permit it)"


def _only_tags_updated(change: dict) -> bool:
    """True for an in-place update that changes nothing but `tags` and `tags_all`."""
    if change["actions"] != ["update"]:
        return False
    before, after = change.get("before") or {}, change.get("after") or {}
    differing = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    return differing <= {"tags", "tags_all"}


def _check_change(
    rc: dict,
    project: str,
    rules: dict[str, Rule],
    allow_delete: frozenset[str],
    allow_replace: frozenset[str],
    repo_root: Path,
) -> list[str]:
    address, rtype, change = rc["address"], rc["type"], rc["change"]
    actions = change["actions"]
    problems = []
    if "delete" in actions and (problem := _delete_violation(rc, allow_delete, allow_replace)):
        problems.append(problem)
    rule = rules.get(rtype)
    if rule is None:
        problems.append(f"type {rtype} is not in plan_guard name_rules; add a rule first")
        return [f"{address}: {problem}" for problem in problems]
    if rule.create_only and actions != ["create"] and not _only_tags_updated(change):
        problems.append(f"{rtype} may only be created, not {'+'.join(actions)}")
    if (problem := _name_violation(rule, rtype, change)) is not None:
        problems.append(problem)
    if (problem := _folder_violation(rtype, change, repo_root)) is not None:
        problems.append(problem)
    tags = (change.get("after") or {}).get("tags_all")
    if tags is not None:
        required = {"Project": project.replace("_", "-"), "ManagedBy": "terraform"}
        problems += [
            f"tag {key} must be {want!r}, found {tags.get(key)!r}"
            for key, want in required.items()
            if tags.get(key) != want
        ]
    return [f"{address}: {problem}" for problem in problems]


def check_plan(
    plan: dict,
    *,
    domain: str,
    project: str,
    allow_delete: frozenset[str] = frozenset(),
    allow_replace: frozenset[str] = frozenset(),
    repo_root: Path = REPO_ROOT,
) -> list[str]:
    """Return one message per violation, each starting with the resource address."""
    rules = name_rules(domain, project)
    violations = []
    for rc in plan.get("resource_changes", []):
        if rc.get("mode") == "data" or rc["change"]["actions"] in (["no-op"], ["read"], ["forget"]):
            continue
        violations += _check_change(rc, project, rules, allow_delete, allow_replace, repo_root)
    return violations


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plan_json", type=Path, help="output of `terraform show -json plan.out`")
    parser.add_argument("--allow-delete", action="append", default=[], metavar="ADDRESS")
    parser.add_argument(
        "--allow-replace",
        action="append",
        default=[],
        metavar="ADDRESS",
        help="permit a replace of this address, only when its name changed (a rename)",
    )
    parser.add_argument(
        "--domain",
        default=os.environ.get(DOMAIN_VARIABLE),
        help="data domain in snake_case (default: TF_VAR_domain)",
    )
    parser.add_argument(
        "--project",
        default=os.environ.get(PROJECT_VARIABLE),
        help="project name in snake_case (default: TF_VAR_project)",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="the folder that holds jobs/<name>/settings.yml (the jobs repo)",
    )
    args = parser.parse_args(argv)
    try:
        plan = json.loads(args.plan_json.read_text())
    except (OSError, ValueError) as error:
        parser.error(f"cannot read plan JSON {args.plan_json}: {error}")
    if not (args.domain and args.project):
        parser.error("pass --domain and --project, or set TF_VAR_domain and TF_VAR_project")
    violations = check_plan(
        plan,
        domain=args.domain,
        project=args.project,
        allow_delete=frozenset(args.allow_delete),
        allow_replace=frozenset(args.allow_replace),
        repo_root=args.repo_root,
    )
    for violation in violations:
        print(violation)
    if violations:
        return 1
    print(f"plan guard: OK ({len(plan.get('resource_changes', []))} resources checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
