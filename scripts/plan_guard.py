"""Check a `terraform show -json` plan before anyone applies it.

Fails when the plan deletes or replaces anything (unless allowed by address), touches a resource
type its stack (`--stack bootstrap|aws|shared|domain`) has no rule for, names something outside
the stack's patterns, or creates an AWS resource without the platform tags. AWS names derive from
the platform name (`--platform-name`, default `TF_VAR_platform_name`); Databricks names derive from
the `domain` and `project` of each jobs root's `platform.yml` (`--jobs-root`, one for the domain
stack, any number for the shared stack). `--allow-delete ADDRESS` permits a delete or replace of
that address; `--allow-replace ADDRESS` permits only a replace whose `name` changed (a rename).
Run it through the `make tf-*` targets.
"""

import argparse
import json
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from lakehouse.generate import read_settings

PLATFORM_VARIABLE = "TF_VAR_platform_name"
AWS_STACKS = ("bootstrap", "aws")
STACKS = (*AWS_STACKS, "shared", "domain")
LAYER_CATALOG = "(dev|staging|prod)_(bronze|silver|gold|ops)"
GROUP_KEYS = "(engineers|analysts|viewers)"


@dataclass(frozen=True)
class Rule:
    attribute: str | None  # attribute holding the name; None = checked elsewhere or not at all
    pattern: str | None
    search: bool = False  # True: the pattern may match anywhere; False: from the start


def _any(names: Sequence[str]) -> str:
    return "(" + "|".join(re.escape(name) for name in names) + ")"


def name_rules(
    stack: str, platform_name: str, domains: Sequence[str], projects: Sequence[str]
) -> dict[str, Rule]:
    """The name pattern of every resource type the stack may manage (see NAMING.md)."""
    prefix = f"^{re.escape(platform_name.replace('_', '-'))}-"
    domain, project = _any(domains), _any(projects)
    bucket, topic_arn = Rule("bucket", prefix), f":{prefix[1:]}"
    rules = {
        "bootstrap": {
            f"aws_s3_bucket{suffix}": bucket
            for suffix in (
                "",
                "_versioning",
                "_public_access_block",
                "_server_side_encryption_configuration",
                "_ownership_controls",
                "_lifecycle_configuration",
                "_policy",
            )
        },
        "aws": {
            "aws_sns_topic": Rule("name", prefix),
            "aws_sns_topic_policy": Rule("arn", topic_arn, search=True),
            "aws_sns_topic_subscription": Rule("topic_arn", topic_arn, search=True),
            "aws_budgets_budget": Rule("name", prefix),
        },
        "shared": {
            "databricks_catalog": Rule("name", f"^{LAYER_CATALOG}$"),
            "databricks_sql_endpoint": Rule("name", "^Serverless Starter Warehouse$"),
            "databricks_permissions": Rule(None, None),  # its groups: _acl_violation
        },
        "domain": {
            "databricks_service_principal": Rule(
                "display_name", f"^sp_{project}_(staging|prod|app)$"
            ),
            "databricks_secret_scope": Rule("name", f"^{domain}_(dev|staging|prod)$"),
            # No ACL on the dev scope in code: engineers get WRITE by a CLI step (GOVERNANCE).
            "databricks_secret_acl": Rule("scope", f"^{domain}_(staging|prod)$"),
            "databricks_grant": Rule(None, None),  # its securable and principal: _grant_violation
        },
    }
    return rules[stack]


# Their name points at a parent created in the same plan, so it is unknown until apply.
# The parent is name-checked on its own.
CHILD_TYPES = frozenset(
    {
        "aws_sns_topic_policy",
        "aws_sns_topic_subscription",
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


def _group_violation(name: object, domains: Sequence[str]) -> str | None:
    if isinstance(name, str) and re.fullmatch(f"{_any(domains)}_{GROUP_KEYS}", name):
        return None
    return f"group {name!r} is not a domain group <domain>_{GROUP_KEYS}"


def _grant_violation(after: dict, domains: Sequence[str]) -> str | None:
    """A grant targets a layer catalog or a schema in one, and never names a group."""
    catalog, schema = after.get("catalog"), after.get("schema")
    if not (
        (isinstance(catalog, str) and re.fullmatch(LAYER_CATALOG, catalog))
        or (isinstance(schema, str) and re.fullmatch(rf"{LAYER_CATALOG}\.[a-z0-9_]+", schema))
    ):
        return f"grant on {catalog or schema!r} is not on a layer catalog or one of its schemas"
    grantee = after.get("principal")
    if isinstance(grantee, str) and _group_violation(grantee, domains) is None:
        return f"grant to group {grantee!r}: groups get grants in the UI, not in Terraform"
    return None


def _acl_violation(after: dict, domains: Sequence[str]) -> str | None:
    """The warehouse list names domain groups and service principals, never a user."""
    for entry in after.get("access_control") or []:
        if entry.get("user_name"):
            return f"user {entry['user_name']!r} in an access list; use a domain group"
        if entry.get("group_name") and (problem := _group_violation(entry["group_name"], domains)):
            return problem
    return None


def _delete_violation(rc: dict, allow_delete: frozenset[str], allow_replace: frozenset[str]) -> str:
    """What is wrong with a plan that deletes or replaces this resource; '' when it is allowed."""
    address, change = rc["address"], rc["change"]
    if address in allow_delete:
        return ""
    kind = "replace" if "create" in change["actions"] else "delete"
    if address in allow_replace and kind == "replace":
        before, after = change.get("before") or {}, change.get("after") or {}
        if before.get("name") != after.get("name"):
            return ""
        return (
            f"replace keeps the name {after.get('name')!r}; --allow-replace only permits a rename"
        )
    return f"{kind} is not allowed (pass --allow-delete {address} to permit it)"


@dataclass(frozen=True)
class _Context:
    stack: str
    platform_name: str
    domains: tuple[str, ...]
    rules: dict[str, Rule]
    allow_delete: frozenset[str]
    allow_replace: frozenset[str]


def _check_change(rc: dict, ctx: _Context) -> list[str]:
    address, rtype, change = rc["address"], rc["type"], rc["change"]
    problems = []
    if "delete" in change["actions"] and (
        problem := _delete_violation(rc, ctx.allow_delete, ctx.allow_replace)
    ):
        problems.append(problem)
    rule = ctx.rules.get(rtype)
    if rule is None:
        problems.append(f"type {rtype} is not managed by the {ctx.stack} stack; add a rule first")
        return [f"{address}: {problem}" for problem in problems]
    after = change.get("after") or {}
    checks = (
        _name_violation(rule, rtype, change),
        _grant_violation(after, ctx.domains) if rtype == "databricks_grant" and after else None,
        _acl_violation(after, ctx.domains) if rtype == "databricks_permissions" else None,
    )
    problems += [problem for problem in checks if problem is not None]
    tags = after.get("tags_all")
    if tags is not None:
        required = {"Project": ctx.platform_name.replace("_", "-"), "ManagedBy": "terraform"}
        problems += [
            f"tag {key} must be {want!r}, found {tags.get(key)!r}"
            for key, want in required.items()
            if tags.get(key) != want
        ]
    return [f"{address}: {problem}" for problem in problems]


def check_plan(
    plan: dict,
    *,
    stack: str,
    platform_name: str = "",
    jobs_roots: Sequence[Path] = (),
    allow_delete: frozenset[str] = frozenset(),
    allow_replace: frozenset[str] = frozenset(),
) -> list[str]:
    """Return one message per violation, each starting with the resource address.

    `ValueError` when the stack is unknown or its settings are missing: an AWS stack needs the
    platform name, the domain stack exactly one jobs root."""
    if stack not in STACKS:
        raise ValueError(f"stack must be one of {', '.join(STACKS)}, not {stack!r}")
    if stack in AWS_STACKS and not platform_name:
        raise ValueError(f"the {stack} stack needs the platform name ({PLATFORM_VARIABLE})")
    if stack == "domain" and len(jobs_roots) != 1:
        raise ValueError("the domain stack needs one jobs root (--jobs-root)")
    settings = [read_settings(Path(root)) for root in jobs_roots]
    domains = tuple(s.domain for s in settings)
    rules = name_rules(stack, platform_name, domains, [s.project for s in settings])
    ctx = _Context(stack, platform_name, domains, rules, allow_delete, allow_replace)
    violations = []
    for rc in plan.get("resource_changes", []):
        if rc.get("mode") == "data" or rc["change"]["actions"] in (["no-op"], ["read"], ["forget"]):
            continue
        violations += _check_change(rc, ctx)
    return violations


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plan_json", type=Path, help="output of `terraform show -json plan.out`")
    parser.add_argument("--stack", required=True, choices=STACKS)
    parser.add_argument(
        "--platform-name",
        default=os.environ.get(PLATFORM_VARIABLE, ""),
        help="platform name in snake_case, for the AWS stacks (default: TF_VAR_platform_name)",
    )
    parser.add_argument(
        "--jobs-root",
        action="append",
        default=[],
        type=Path,
        help="a jobs repo whose platform.yml gives a domain and project (repeat for shared)",
    )
    parser.add_argument("--allow-delete", action="append", default=[], metavar="ADDRESS")
    parser.add_argument(
        "--allow-replace",
        action="append",
        default=[],
        metavar="ADDRESS",
        help="permit a replace of this address, only when its name changed (a rename)",
    )
    args = parser.parse_args(argv)
    try:
        plan = json.loads(args.plan_json.read_text())
    except (OSError, ValueError) as error:
        parser.error(f"cannot read plan JSON {args.plan_json}: {error}")
    try:
        violations = check_plan(
            plan,
            stack=args.stack,
            platform_name=args.platform_name,
            jobs_roots=args.jobs_root,
            allow_delete=frozenset(args.allow_delete),
            allow_replace=frozenset(args.allow_replace),
        )
    except ValueError as error:
        parser.error(str(error))
    for violation in violations:
        print(violation)
    if violations:
        return 1
    print(f"plan guard: OK ({len(plan.get('resource_changes', []))} resources checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
