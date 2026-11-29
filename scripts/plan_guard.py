"""Check a `terraform show -json` plan before anyone applies it.

Fails when the plan deletes or replaces anything (unless allowed by address), touches a resource
type that has no rule below, names something outside the project's patterns, or creates an AWS
resource without the project tags. Run it through the `make tf-*` apply targets and in CI.
"""

import argparse
import json
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

REQUIRED_TAGS = {"Project": "stockout-radar", "ManagedBy": "terraform"}


@dataclass(frozen=True)
class Rule:
    attribute: str | None  # attribute holding the name; None = allowed without a name check
    pattern: str | None
    search: bool = False  # True: the pattern may match anywhere; False: from the start
    create_only: bool = False  # True: any action other than a plain create is a violation


_BUCKET = "^stockout-radar-"
_TOPIC_ARN = ":stockout-radar-"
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
    # The stockout_radar_ schemas are legacy until M10 Task 10.2 (DECISIONS #60).
    "databricks_schema": Rule(
        "name",
        "^(landing|bronze|silver|conformed|stockout_risk|ops"
        "|stockout_radar_(landing|bronze|silver|gold|ops))$",
    ),
    "databricks_volume": Rule("schema_name", "^(landing|ops|stockout_radar_(landing|ops))$"),
    "databricks_group": Rule("display_name", "^supply_chain_(engineers|analysts)$"),
    "databricks_service_principal": Rule(
        "display_name", "^(sp_supply_chain_(staging|prod)|sp_stockout_radar_app)$"
    ),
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


def _check_change(rc: dict, allow_delete: frozenset[str]) -> list[str]:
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
    tags = (change.get("after") or {}).get("tags_all")
    if tags is not None:
        problems += [
            f"tag {key} must be {want!r}, found {tags.get(key)!r}"
            for key, want in REQUIRED_TAGS.items()
            if tags.get(key) != want
        ]
    return [f"{address}: {problem}" for problem in problems]


def check_plan(plan: dict, allow_delete: frozenset[str] = frozenset()) -> list[str]:
    """Return one message per violation, each starting with the resource address."""
    violations = []
    for rc in plan.get("resource_changes", []):
        if rc.get("mode") == "data" or rc["change"]["actions"] in (["no-op"], ["read"], ["forget"]):
            continue
        violations += _check_change(rc, allow_delete)
    return violations


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plan_json", type=Path, help="output of `terraform show -json plan.out`")
    parser.add_argument("--allow-delete", action="append", default=[], metavar="ADDRESS")
    args = parser.parse_args(argv)
    try:
        plan = json.loads(args.plan_json.read_text())
    except (OSError, ValueError) as error:
        parser.error(f"cannot read plan JSON {args.plan_json}: {error}")
    violations = check_plan(plan, frozenset(args.allow_delete))
    for violation in violations:
        print(violation)
    if violations:
        return 1
    print(f"plan guard: OK ({len(plan.get('resource_changes', []))} resources checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
