"""Check a `terraform show -json` plan before anyone applies it.

Fails when the plan deletes or replaces anything (unless allowed by address), touches a resource
type that has no rule below, names something outside the project's patterns, or creates an AWS
resource without the project tags. Schema and landing volume names must match the repo's
`datamarts/*` and `sources/*` folders (each with a job.yml) or a `jobs/*` folder with
`landing_volume: true`. Run it through the `make tf-*` apply
targets and in CI.
"""

import argparse
import json
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
REQUIRED_TAGS = {"Project": "stockout-radar", "ManagedBy": "terraform"}
BASE_SCHEMAS = frozenset({"landing", "bronze", "silver", "conformed", "ops", "gold"})


@dataclass(frozen=True)
class Rule:
    attribute: str | None  # attribute holding the name; None = allowed without a name check
    pattern: str | None
    search: bool = False  # True: the pattern may match anywhere; False: from the start
    create_only: bool = False  # True: any action other than a plain create is a violation


_BUCKET = "^stockout-radar-"
_TOPIC_ARN = ":stockout-radar-"
_SCOPE = "^supply_chain_(dev|staging|prod)$"
NAME_RULES: dict[str, Rule] = {
    "aws_s3_bucket": Rule("bucket", _BUCKET),
    "aws_s3_bucket_versioning": Rule("bucket", _BUCKET),
    "aws_s3_bucket_public_access_block": Rule("bucket", _BUCKET),
    "aws_s3_bucket_server_side_encryption_configuration": Rule("bucket", _BUCKET),
    "aws_s3_bucket_ownership_controls": Rule("bucket", _BUCKET),
    "aws_s3_bucket_lifecycle_configuration": Rule("bucket", _BUCKET),
    "aws_s3_bucket_policy": Rule("bucket", _BUCKET),
    "aws_iam_role": Rule("name", "^stockout-radar-"),
    "aws_iam_role_policy": Rule("role", "^stockout-radar-"),
    "aws_iam_openid_connect_provider": Rule(
        "url", r"^https://token\.actions\.githubusercontent\.com$", create_only=True
    ),
    "aws_sns_topic": Rule("name", "^stockout-radar-"),
    "aws_sns_topic_policy": Rule("arn", _TOPIC_ARN, search=True),
    "aws_sns_topic_subscription": Rule("topic_arn", _TOPIC_ARN, search=True),
    "aws_budgets_budget": Rule("name", "^stockout-radar-"),
    "databricks_catalog": Rule("name", "^(dev|staging|prod)_supply_chain$"),
    "databricks_schema": Rule(None, None),  # the name is checked against the folders
    "databricks_volume": Rule("schema_name", "^(landing|ops)$"),
    "databricks_secret_scope": Rule("name", _SCOPE),
    "databricks_secret_acl": Rule("scope", _SCOPE),
    "databricks_group": Rule("display_name", "^supply_chain_(engineers|analysts)$"),
    "databricks_service_principal": Rule("display_name", "^sp_stockout_radar_(staging|prod|app)$"),
    "databricks_sql_endpoint": Rule("name", "^Serverless Starter Warehouse$"),
    # These only attach to the objects above.
    "databricks_grants": Rule(None, None),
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


def _folders(repo_root: Path, parent: str) -> set[str]:
    """Names of the folders under `parent` that hold a job.yml and do not start with `_`."""
    return {
        job.parent.name
        for job in (repo_root / parent).glob("*/job.yml")
        if not job.parent.name.startswith("_")
    }


def _landing_job_volumes(repo_root: Path) -> set[str]:
    """Names of the jobs/* folders whose settings.yml has `landing_volume: true`."""
    names = set()
    for path in (repo_root / "jobs").glob("*/settings.yml"):
        settings = yaml.safe_load(path.read_text()) or {}
        if not path.parent.name.startswith("_") and settings.get("landing_volume") is True:
            names.add(path.parent.name)
    return names


def _folder_violation(rtype: str, change: dict, repo_root: Path) -> str | None:
    """Schemas and landing volumes must match the repo's folders (the Terraform derives them)."""
    side = change.get("after") or change.get("before") or {}
    if rtype == "databricks_schema":
        allowed = BASE_SCHEMAS | _folders(repo_root, "datamarts")
        if side.get("name") not in allowed:
            return f"name {side.get('name')!r} is not a base schema or a datamarts/<name>/job.yml"
    if rtype == "databricks_volume":
        schema, name = side.get("schema_name"), side.get("name")
        if schema == "landing" and name not in (
            _folders(repo_root, "sources") | _landing_job_volumes(repo_root)
        ):
            return (
                f"landing volume {name!r} has no sources/<name>/job.yml "
                "or jobs/<name>/settings.yml with landing_volume: true"
            )
        if schema == "ops" and name != "checkpoints":
            return f"ops volume {name!r} is not 'checkpoints'"
    return None


def _check_change(rc: dict, allow_delete: frozenset[str], repo_root: Path) -> list[str]:
    address, rtype, change = rc["address"], rc["type"], rc["change"]
    actions = change["actions"]
    problems = []
    if "delete" in actions and address not in allow_delete:
        kind = "replace" if "create" in actions else "delete"
        problems.append(f"{kind} is not allowed (pass --allow-delete {address} to permit it)")
    rule = NAME_RULES.get(rtype)
    if rule is None:
        problems.append(f"type {rtype} is not in plan_guard NAME_RULES; add a rule first")
        return [f"{address}: {problem}" for problem in problems]
    if rule.create_only and actions != ["create"]:
        problems.append(f"{rtype} may only be created, not {'+'.join(actions)}")
    if (problem := _name_violation(rule, rtype, change)) is not None:
        problems.append(problem)
    if (problem := _folder_violation(rtype, change, repo_root)) is not None:
        problems.append(problem)
    tags = (change.get("after") or {}).get("tags_all")
    if tags is not None:
        problems += [
            f"tag {key} must be {want!r}, found {tags.get(key)!r}"
            for key, want in REQUIRED_TAGS.items()
            if tags.get(key) != want
        ]
    return [f"{address}: {problem}" for problem in problems]


def check_plan(
    plan: dict, allow_delete: frozenset[str] = frozenset(), repo_root: Path = REPO_ROOT
) -> list[str]:
    """Return one message per violation, each starting with the resource address."""
    violations = []
    for rc in plan.get("resource_changes", []):
        if rc.get("mode") == "data" or rc["change"]["actions"] in (["no-op"], ["read"], ["forget"]):
            continue
        violations += _check_change(rc, allow_delete, repo_root)
    return violations


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plan_json", type=Path, help="output of `terraform show -json plan.out`")
    parser.add_argument("--allow-delete", action="append", default=[], metavar="ADDRESS")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        plan = json.loads(args.plan_json.read_text())
    except (OSError, ValueError) as error:
        parser.error(f"cannot read plan JSON {args.plan_json}: {error}")
    violations = check_plan(plan, frozenset(args.allow_delete), args.repo_root)
    for violation in violations:
        print(violation)
    if violations:
        return 1
    print(f"plan guard: OK ({len(plan.get('resource_changes', []))} resources checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
