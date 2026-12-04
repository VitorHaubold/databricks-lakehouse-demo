"""The plan guard's settings (domain, project), `--allow-replace` and the OIDC provider update."""

import json
from functools import partial

import plan_guard
import pytest

TAGS = {"Project": "stockout-radar", "ManagedBy": "terraform", "Repo": "x/y"}


def rc(type_, actions, after=None, before=None, address=None):
    """One `resource_changes` entry, shaped like `terraform show -json`."""
    return {
        "address": address or f"{type_}.this",
        "mode": "managed",
        "type": type_,
        "name": "this",
        "change": {"actions": actions, "before": before, "after": after, "after_unknown": {}},
    }


def plan(*changes):
    return {"resource_changes": list(changes)}


def bucket():
    return rc("aws_s3_bucket", ["create"], after={"bucket": "stockout-radar-x", "tags_all": TAGS})


check_plan = partial(plan_guard.check_plan, domain="supply_chain", project="stockout_radar")


def renamed_app(before="mcp-stockout-context", after="mcp-stockout-radar-context"):
    return rc(
        "databricks_app",
        ["delete", "create"],
        before={"name": before},
        after={"name": after},
        address="databricks_app.context[0]",
    )


def test_allow_replace_permits_a_rename_of_exactly_that_address():
    app = renamed_app()
    assert len(check_plan(plan(app))) == 1
    assert check_plan(plan(app), allow_replace=frozenset({"databricks_app.context[0]"})) == []


def test_allow_replace_refuses_a_replace_that_keeps_the_name():
    app = renamed_app(before="mcp-stockout-radar-context")
    violations = check_plan(plan(app), allow_replace=frozenset({"databricks_app.context[0]"}))
    assert len(violations) == 1 and "rename" in violations[0]


def test_allow_replace_does_not_cover_other_addresses_or_plain_deletes():
    allowed = frozenset({"databricks_app.context[0]"})
    other = rc(
        "databricks_job",
        ["delete", "create"],
        before={"name": "old_context_app_restart"},
        after={"name": "stockout_radar_context_app_restart"},
        address="databricks_job.context_app_restart[0]",
    )
    assert len(check_plan(plan(other), allow_replace=allowed)) == 1
    delete = rc(
        "databricks_app",
        ["delete"],
        before={"name": "mcp-stockout-radar-context"},
        address="databricks_app.context[0]",
    )
    assert len(check_plan(plan(delete), allow_replace=allowed)) == 1


def test_names_follow_the_settings():
    retail = partial(plan_guard.check_plan, domain="retail", project="shop_floor")
    good = [
        rc("databricks_catalog", ["create"], after={"name": "dev_retail"}),
        rc("databricks_service_principal", ["create"], after={"display_name": "sp_shop_floor_app"}),
        rc("databricks_app", ["create"], after={"name": "mcp-shop-floor-context"}),
        rc(
            "aws_sns_topic",
            ["create"],
            after={
                "name": "shop-floor-alerts",
                "tags_all": {"Project": "shop-floor", "ManagedBy": "terraform"},
            },
        ),
    ]
    assert retail(plan(*good)) == []
    for change in (
        rc("databricks_catalog", ["create"], after={"name": "dev_supply_chain"}),
        rc("databricks_group", ["create"], after={"display_name": "supply_chain_engineers"}),
        rc(
            "databricks_service_principal",
            ["create"],
            after={"display_name": "sp_stockout_radar_app"},
        ),
        rc("aws_sns_topic", ["create"], after={"name": "stockout-radar-alerts", "tags_all": TAGS}),
    ):
        assert len(retail(plan(change))) >= 1, change["change"]["after"]


def test_oidc_provider_update_of_only_tags_passes():
    base = {"url": "token.actions.githubusercontent.com", "client_id_list": ["sts.amazonaws.com"]}
    before = {**base, "tags": {"Repo": "a/b"}, "tags_all": {**TAGS, "Repo": "a/b"}}
    after = {**base, "tags": {"Repo": "a/c"}, "tags_all": {**TAGS, "Repo": "a/c"}}
    tags_only = rc("aws_iam_openid_connect_provider", ["update"], before=before, after=after)
    assert check_plan(plan(tags_only)) == []
    other_attribute = {**after, "client_id_list": ["sts.amazonaws.com", "x"]}
    changed = rc(
        "aws_iam_openid_connect_provider", ["update"], before=before, after=other_attribute
    )
    assert len(check_plan(plan(changed))) == 1
    thumbprints = {**after, "thumbprint_list": ["abc"]}
    changed = rc("aws_iam_openid_connect_provider", ["update"], before=before, after=thumbprints)
    assert len(check_plan(plan(changed))) == 1
    replace = rc(
        "aws_iam_openid_connect_provider", ["delete", "create"], before=before, after=after
    )
    assert len(check_plan(plan(replace))) >= 1


def test_main_takes_the_settings_from_the_environment_or_fails(tmp_path, monkeypatch):
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan(bucket())))
    monkeypatch.delenv("TF_VAR_domain", raising=False)
    monkeypatch.delenv("TF_VAR_project", raising=False)
    with pytest.raises(SystemExit) as exit_:
        plan_guard.main([str(path)])
    assert exit_.value.code == 2
    monkeypatch.setenv("TF_VAR_domain", "supply_chain")
    monkeypatch.setenv("TF_VAR_project", "stockout_radar")
    assert plan_guard.main([str(path)]) == 0
