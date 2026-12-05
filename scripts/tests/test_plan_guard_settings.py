"""The plan guard's Databricks stacks: names from each jobs root's `platform.yml`."""

import json
from functools import partial
from pathlib import Path

import plan_guard
import pytest

FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
check_domain = partial(plan_guard.check_plan, stack="domain", jobs_roots=[FIXTURE_ROOT])
check_shared = partial(plan_guard.check_plan, stack="shared", jobs_roots=[FIXTURE_ROOT])


def rc(type_, actions, after=None, before=None):
    """One `resource_changes` entry, shaped like `terraform show -json`."""
    return {
        "address": f"{type_}.this",
        "mode": "managed",
        "type": type_,
        "name": "this",
        "change": {"actions": actions, "before": before, "after": after, "after_unknown": {}},
    }


def plan(*changes):
    return {"resource_changes": list(changes)}


def principal(name):
    return rc("databricks_service_principal", ["create"], after={"display_name": name})


def test_guard_domain_names():
    assert check_domain(plan(principal("sp_sample_stockout_prod"))) == []
    assert len(check_domain(plan(principal("sp_other_prod")))) == 1
    good = [
        principal("sp_sample_stockout_app"),
        rc("databricks_secret_scope", ["create"], after={"name": "sample_retail_dev"}),
        rc("databricks_secret_acl", ["create"], after={"scope": "sample_retail_prod"}),
        rc("databricks_grant", ["create"], after={"catalog": "staging_silver", "principal": "1"}),
        rc("databricks_grant", ["create"], after={"schema": "prod_gold.risk", "principal": "1"}),
    ]
    assert check_domain(plan(*good)) == []
    bad = [
        rc("databricks_secret_scope", ["create"], after={"name": "other_dev"}),
        rc("databricks_secret_scope", ["create"], after={"name": "sample_retail_qa"}),
        # No ACL on the dev scope in code: engineers get WRITE by a CLI step.
        rc("databricks_secret_acl", ["create"], after={"scope": "sample_retail_dev"}),
        rc("databricks_grant", ["create"], after={"catalog": "dev_supply_chain", "principal": "1"}),
        rc("databricks_grant", ["create"], after={"schema": "main.default", "principal": "1"}),
        rc(
            "databricks_grant",
            ["create"],
            after={"catalog": "prod_gold", "principal": "sample_retail_analysts"},
        ),
        rc("databricks_grants", ["create"], after={"catalog": "prod_gold"}),
        rc("databricks_catalog", ["create"], after={"name": "dev_bronze"}),
    ]
    for change in bad:
        assert len(check_domain(plan(change))) == 1, change


def test_the_domain_stack_takes_exactly_one_jobs_root():
    with pytest.raises(ValueError, match="one jobs root"):
        plan_guard.check_plan(plan(), stack="domain", jobs_roots=[])


def test_shared_catalogs_are_the_twelve_layer_catalogs():
    for name in ("dev_bronze", "staging_silver", "prod_gold", "prod_ops"):
        assert check_shared(plan(rc("databricks_catalog", ["create"], after={"name": name}))) == []
    for name in ("dev_sample_retail", "qa_gold", "prod_landing"):
        catalog = rc("databricks_catalog", ["create"], after={"name": name})
        assert len(check_shared(plan(catalog))) == 1, name


def warehouse_acl(*entries):
    return rc("databricks_permissions", ["create"], after={"access_control": list(entries)})


def test_shared_warehouse_list_names_only_domain_groups_and_principals():
    good = warehouse_acl(
        {"group_name": "sample_retail_engineers", "permission_level": "CAN_USE"},
        {"service_principal_name": "abc-123", "permission_level": "CAN_USE"},
    )
    assert check_shared(plan(good)) == []
    for entry in (
        {"group_name": "other_engineers", "permission_level": "CAN_USE"},
        {"group_name": "sample_retail_admins", "permission_level": "CAN_USE"},
        {"user_name": "someone@example.com", "permission_level": "CAN_USE"},
    ):
        assert len(check_shared(plan(warehouse_acl(entry)))) == 1, entry


def test_main_reads_the_jobs_roots(tmp_path):
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan(principal("sp_sample_stockout_staging"))))
    args = [str(path), "--stack", "domain", "--jobs-root", str(FIXTURE_ROOT)]
    assert plan_guard.main(args) == 0
    path.write_text(json.dumps(plan(principal("sp_other_staging"))))
    assert plan_guard.main(args) == 1
