"""The plan guard's mechanics: deletes, replaces, unknown types, tags and the command line."""

import json
from functools import partial

import plan_guard
import pytest

TAGS = {"Project": "lakehouse-platform", "ManagedBy": "terraform", "Repo": "x/y"}
check_bootstrap = partial(
    plan_guard.check_plan, stack="bootstrap", platform_name="lakehouse_platform"
)
check_aws = partial(plan_guard.check_plan, stack="aws", platform_name="lakehouse_platform")


def rc(type_, actions, after=None, before=None, address=None, unknown=None):
    """One `resource_changes` entry, shaped like `terraform show -json`."""
    return {
        "address": address or f"{type_}.this",
        "mode": "managed",
        "type": type_,
        "name": "this",
        "change": {
            "actions": actions,
            "before": before,
            "after": after,
            "after_unknown": unknown or {},
        },
    }


def plan(*changes):
    return {"resource_changes": list(changes)}


def bucket(name="lakehouse-platform-tfstate-1", actions=("create",), **kwargs):
    return rc("aws_s3_bucket", list(actions), after={"bucket": name, "tags_all": TAGS}, **kwargs)


def test_clean_bootstrap_and_aws_plans_pass():
    assert (
        check_bootstrap(
            plan(
                bucket(),
                rc("aws_s3_bucket_versioning", ["create"], after={}, unknown={"bucket": True}),
            )
        )
        == []
    )
    aws = [
        rc(
            "aws_sns_topic",
            ["create"],
            after={"name": "lakehouse-platform-budget-alerts", "tags_all": TAGS},
        ),
        rc("aws_budgets_budget", ["create"], after={"name": "lakehouse-platform-monthly"}),
    ]
    assert check_aws(plan(*aws)) == []


def test_unprefixed_bucket_fails():
    violations = check_bootstrap(plan(bucket(name="stockout-radar-tfstate-1")))
    assert len(violations) == 1
    assert violations[0].startswith("aws_s3_bucket.this")


def test_a_type_outside_its_stack_fails():
    for type_ in (
        "aws_vpc",
        "aws_iam_role",
        "aws_iam_openid_connect_provider",
        "databricks_catalog",
    ):
        violations = check_aws(plan(rc(type_, ["create"], after={"tags_all": TAGS})))
        assert len(violations) == 1 and "not managed by the aws stack" in violations[0], type_
    sns = rc("aws_sns_topic", ["create"], after={"name": "lakehouse-platform-x", "tags_all": TAGS})
    assert len(check_bootstrap(plan(sns))) == 1


def test_delete_fails_unless_allowed():
    delete = bucket(actions=["delete"], before={"bucket": "lakehouse-platform-x"})
    delete["change"]["after"] = None
    assert len(check_bootstrap(plan(delete))) == 1
    assert check_bootstrap(plan(delete), allow_delete=frozenset({"aws_s3_bucket.this"})) == []


def test_replace_counts_as_delete():
    for actions in (["delete", "create"], ["create", "delete"]):
        violations = check_bootstrap(plan(bucket(actions=actions)))
        assert len(violations) == 1 and "replace" in violations[0]


def test_allow_replace_permits_only_a_rename():
    renamed = rc(
        "aws_sns_topic",
        ["delete", "create"],
        before={"name": "lakehouse-platform-old"},
        after={"name": "lakehouse-platform-new", "tags_all": TAGS},
    )
    allowed = frozenset({"aws_sns_topic.this"})
    assert len(check_aws(plan(renamed))) == 1
    assert check_aws(plan(renamed), allow_replace=allowed) == []
    same = rc(
        "aws_sns_topic",
        ["delete", "create"],
        before={"name": "lakehouse-platform-new"},
        after={"name": "lakehouse-platform-new", "tags_all": TAGS},
    )
    violations = check_aws(plan(same), allow_replace=allowed)
    assert len(violations) == 1 and "rename" in violations[0]


def test_missing_project_tag_fails():
    untagged = bucket()
    untagged["change"]["after"]["tags_all"] = {"ManagedBy": "terraform"}
    violations = check_bootstrap(plan(untagged))
    assert len(violations) == 1 and "Project" in violations[0]
    wrong = bucket()
    wrong["change"]["after"]["tags_all"] = {**TAGS, "Project": "stockout-radar"}
    assert len(check_bootstrap(plan(wrong))) == 1


def test_unknown_child_attribute_passes_but_unknown_parent_fails():
    child = rc("aws_s3_bucket_policy", ["create"], after={}, unknown={"bucket": True})
    assert check_bootstrap(plan(child)) == []
    parent = rc("aws_s3_bucket", ["create"], after={"tags_all": TAGS}, unknown={"bucket": True})
    violations = check_bootstrap(plan(parent))
    assert len(violations) == 1 and "unknown" in violations[0]


def test_sns_arn_rules_search_for_the_prefix():
    arn = "arn:aws:sns:eu-west-1:123:lakehouse-platform-alerts"
    good = rc("aws_sns_topic_subscription", ["create"], after={"topic_arn": arn})
    bad = rc("aws_sns_topic_subscription", ["create"], after={"topic_arn": "arn:aws:sns:x:1:other"})
    assert check_aws(plan(good)) == []
    assert len(check_aws(plan(bad))) == 1


def test_data_sources_and_noops_skipped():
    skipped = [
        {**rc("aws_vpc", ["read"]), "mode": "data"},
        rc("aws_s3_bucket", ["no-op"], after={"bucket": "other"}),
        rc("aws_s3_bucket", ["read"], after={"bucket": "other"}),
        rc("aws_iam_role", ["forget"], before={"name": "other"}),
    ]
    assert check_bootstrap(plan(*skipped)) == []


def test_main_exit_codes(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("TF_VAR_platform_name", raising=False)
    clean = tmp_path / "clean.json"
    clean.write_text(json.dumps(plan(bucket())))
    args = ["--stack", "bootstrap", "--platform-name", "lakehouse_platform"]
    assert plan_guard.main([str(clean), *args]) == 0
    assert "plan guard: OK (1 resources checked)" in capsys.readouterr().out

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(plan(bucket(name="other-project-data"))))
    assert plan_guard.main([str(bad), *args]) == 1
    assert "aws_s3_bucket.this" in capsys.readouterr().out

    deletion = tmp_path / "delete.json"
    gone = bucket(actions=["delete"], before={"bucket": "lakehouse-platform-x"})
    deletion.write_text(json.dumps(plan(gone)))
    assert plan_guard.main([str(deletion), *args, "--allow-delete", "aws_s3_bucket.this"]) == 0

    for broken in (["--stack", "bootstrap"], ["--stack", "nope", "--platform-name", "x"]):
        with pytest.raises(SystemExit) as exit_:
            plan_guard.main([str(clean), *broken])
        assert exit_.value.code == 2
    monkeypatch.setenv("TF_VAR_platform_name", "lakehouse_platform")
    assert plan_guard.main([str(clean), "--stack", "bootstrap"]) == 0
