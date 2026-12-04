import json
from functools import partial

import plan_guard
import pytest

check_plan = partial(plan_guard.check_plan, domain="supply_chain", project="stockout_radar")
TAGS = {"Project": "stockout-radar", "ManagedBy": "terraform", "Repo": "x/y"}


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


def bucket(name="stockout-radar-tfstate-1", actions=("create",), **kwargs):
    return rc("aws_s3_bucket", list(actions), after={"bucket": name, "tags_all": TAGS}, **kwargs)


def test_clean_create_passes():
    changes = [
        bucket(),
        rc("aws_s3_bucket_versioning", ["create"], after={}, unknown={"bucket": True}),
        rc("aws_iam_role", ["create"], after={"name": "stockout-radar-gh", "tags_all": TAGS}),
        rc("aws_sns_topic", ["create"], after={"name": "stockout-radar-alerts", "tags_all": TAGS}),
        rc("aws_budgets_budget", ["create"], after={"name": "stockout-radar-monthly"}),
        rc("databricks_catalog", ["create"], after={"name": "dev_supply_chain"}),
        rc("databricks_schema", ["create"], after={"name": "bronze"}),
        rc(
            "databricks_service_principal",
            ["create"],
            after={"display_name": "sp_stockout_radar_app"},
        ),
    ]
    assert check_plan(plan(*changes)) == []


def test_unprefixed_bucket_fails():
    violations = check_plan(plan(bucket(name="other-project-data")))
    assert len(violations) == 1
    assert violations[0].startswith("aws_s3_bucket.this")


def test_delete_fails_unless_allowed():
    delete = bucket(actions=["delete"], before={"bucket": "stockout-radar-x"})
    delete["change"]["after"] = None
    assert len(check_plan(plan(delete))) == 1
    assert check_plan(plan(delete), allow_delete=frozenset({"aws_s3_bucket.this"})) == []


def test_replace_counts_as_delete():
    for actions in (["delete", "create"], ["create", "delete"]):
        violations = check_plan(plan(bucket(actions=actions)))
        assert len(violations) == 1 and "replace" in violations[0]


def test_unknown_resource_type_fails():
    violations = check_plan(plan(rc("aws_vpc", ["create"], after={"tags_all": TAGS})))
    assert len(violations) == 1
    assert violations[0].startswith("aws_vpc.this")
    assert "name_rules" in violations[0]


def test_unknown_type_replace_reports_both_problems():
    violations = check_plan(plan(rc("aws_vpc", ["delete", "create"], after={"tags_all": TAGS})))
    assert len(violations) == 2
    assert any("replace is not allowed" in v for v in violations)
    assert any("name_rules" in v for v in violations)


def test_missing_project_tag_fails():
    untagged = rc(
        "aws_s3_bucket",
        ["create"],
        after={"bucket": "stockout-radar-x", "tags_all": {"ManagedBy": "terraform"}},
    )
    violations = check_plan(plan(untagged))
    assert len(violations) == 1 and "Project" in violations[0]
    wrong_manager = rc(
        "aws_s3_bucket",
        ["create"],
        after={"bucket": "stockout-radar-x", "tags_all": {**TAGS, "ManagedBy": "hand"}},
    )
    assert len(check_plan(plan(wrong_manager))) == 1


def test_oidc_provider_update_fails():
    url = "https://token.actions.githubusercontent.com"
    after = {"url": url, "tags_all": TAGS}
    assert check_plan(plan(rc("aws_iam_openid_connect_provider", ["create"], after=after))) == []
    before = {**after, "client_id_list": ["old"]}
    update = rc("aws_iam_openid_connect_provider", ["update"], after=after, before=before)
    assert len(check_plan(plan(update))) == 1
    other = {"url": "https://evil.example.com", "tags_all": TAGS}
    assert (
        len(check_plan(plan(rc("aws_iam_openid_connect_provider", ["create"], after=other)))) == 1
    )


def test_databricks_names():
    bad = [
        rc("databricks_catalog", ["create"], after={"name": "qa_supply_chain"}),
        rc("databricks_schema", ["create"], after={"name": "other_bronze"}),
        rc("databricks_schema", ["create"], after={"name": "gold_extra"}),
        rc("databricks_schema", ["create"], after={"name": "stockout_radar_gold"}),
        rc("databricks_secret_scope", ["create"], after={"name": "stockout_radar_prod"}),
        rc("databricks_secret_acl", ["create"], after={"scope": "supply_chain_qa"}),
        rc("databricks_volume", ["create"], after={"schema_name": "silver", "name": "m5"}),
        rc("databricks_service_principal", ["create"], after={"display_name": "sp_other"}),
        rc("databricks_app", ["create"], after={"name": "mcp-probe"}),
        rc("databricks_job", ["create"], after={"name": "stockout_radar_pipeline"}),
    ]
    for change in bad:
        assert len(check_plan(plan(change))) == 1, change["change"]["after"]


def test_the_context_app_its_restart_job_and_their_grants_pass():
    changes = [
        rc("databricks_app", ["create"], after={"name": "mcp-stockout-radar-context"}),
        rc("databricks_app", ["update"], after={"name": "mcp-stockout-radar-context"}),
        rc("databricks_job", ["create"], after={"name": "stockout_radar_context_app_restart"}),
        rc("databricks_grant", ["create"], after={"catalog": "staging_supply_chain"}),
        rc("databricks_permissions", ["create"], after={"app_name": "mcp-stockout-radar-context"}),
    ]
    assert check_plan(plan(*changes)) == []


def test_replacing_the_context_app_is_refused():
    app = rc("databricks_app", ["delete", "create"], after={"name": "mcp-stockout-radar-context"})
    assert len(check_plan(plan(app))) == 1


def test_secret_scopes_and_acls_pass():
    changes = [
        rc("databricks_secret_scope", ["create"], after={"name": "supply_chain_prod"}),
        rc("databricks_secret_acl", ["create"], after={"scope": "supply_chain_dev"}),
    ]
    assert check_plan(plan(*changes)) == []


def test_a_secret_value_is_never_planned():
    secret = rc("databricks_secret", ["create"], after={"key": "fred_api_key"})
    assert len(check_plan(plan(secret))) == 1


def volume(schema, name):
    return rc("databricks_volume", ["create"], after={"schema_name": schema, "name": name})


def test_current_schemas_and_volumes_pass(tmp_path):
    (tmp_path / "platform.yml").write_text("marts: [stockout_risk]\n")
    for name in ("m5", "open_meteo"):
        _job(tmp_path, name, 'description: "x"\nlanding_volume: true\n')
    changes = [
        *(
            rc("databricks_schema", ["create"], after={"name": name})
            for name in ("landing", "bronze", "silver", "conformed", "stockout_risk", "ops")
        ),
        volume("landing", "m5"),
        volume("landing", "open_meteo"),
        volume("ops", "checkpoints"),
    ]
    assert check_plan(plan(*changes), repo_root=tmp_path) == []


def test_a_schema_that_is_not_the_projects_or_a_volume_without_a_folder_fails(tmp_path):
    (tmp_path / "jobs" / "no_job").mkdir(parents=True)
    (tmp_path / "jobs" / "no_job" / "settings.yml").write_text('description: "x"\n')
    bad = [
        rc("databricks_schema", ["create"], after={"name": "gold_extra"}),
        rc("databricks_schema", ["create"], after={"name": "stockout_radar_gold"}),
        rc("databricks_schema", ["create"], after={"name": "_draft"}),
        volume("landing", "unknown_source"),
        volume("landing", "no_job"),
        volume("ops", "scratch"),
        volume("silver", "m5"),
    ]
    for change in bad:
        assert len(check_plan(plan(change), repo_root=tmp_path)) == 1, change["change"]["after"]


def _job(root, name, settings):
    (root / "jobs" / name).mkdir(parents=True)
    (root / "jobs" / name / "settings.yml").write_text(settings)


def test_a_mart_schema_must_be_listed_in_platform_yml(tmp_path):
    mart = rc("databricks_schema", ["create"], after={"name": "stockout_risk"})
    assert len(check_plan(plan(mart), repo_root=tmp_path)) == 1
    (tmp_path / "platform.yml").write_text("marts: [stockout_risk, other_mart]\n")
    assert check_plan(plan(mart), repo_root=tmp_path) == []
    other = rc("databricks_schema", ["create"], after={"name": "other_mart"})
    assert check_plan(plan(other), repo_root=tmp_path) == []


def test_gold_schema_passes():
    change = rc("databricks_schema", ["create"], after={"name": "gold"})
    assert check_plan(plan(change)) == []


def test_job_landing_volume_passes(tmp_path):
    _job(tmp_path, "zz", 'description: "x"\nschedule: "0 0 6 * * ?"\nlanding_volume: true\n')
    assert check_plan(plan(volume("landing", "zz")), repo_root=tmp_path) == []


def test_job_without_landing_volume_flag_fails(tmp_path):
    _job(tmp_path, "zz", 'description: "x"\nschedule: "0 0 6 * * ?"\n')
    _job(tmp_path, "_draft", 'description: "x"\nlanding_volume: true\n')
    for name in ("zz", "_draft", "missing"):
        assert len(check_plan(plan(volume("landing", name)), repo_root=tmp_path)) == 1, name


def test_unknown_child_attribute_passes_but_unknown_parent_fails():
    child = rc("aws_iam_role_policy", ["create"], after={}, unknown={"role": True})
    assert check_plan(plan(child)) == []
    parent = rc("aws_s3_bucket", ["create"], after={"tags_all": TAGS}, unknown={"bucket": True})
    violations = check_plan(plan(parent))
    assert len(violations) == 1 and "unknown" in violations[0]


def test_bucket_policy_follows_the_bucket_name():
    policy = rc("aws_s3_bucket_policy", ["create"], after={}, unknown={"bucket": True})
    assert check_plan(plan(policy)) == []
    other = rc("aws_s3_bucket_policy", ["create"], after={"bucket": "other-project-data"})
    assert len(check_plan(plan(other))) == 1


def test_sns_arn_rules_search_for_the_prefix():
    arn = "arn:aws:sns:eu-west-1:123:stockout-radar-alerts"
    good = rc("aws_sns_topic_subscription", ["create"], after={"topic_arn": arn})
    bad = rc("aws_sns_topic_subscription", ["create"], after={"topic_arn": "arn:aws:sns:x:1:other"})
    assert check_plan(plan(good)) == []
    assert len(check_plan(plan(bad))) == 1


def test_data_sources_and_noops_skipped():
    skipped = [
        {**rc("aws_vpc", ["read"]), "mode": "data"},
        rc("aws_s3_bucket", ["no-op"], after={"bucket": "other"}),
        rc("aws_s3_bucket", ["read"], after={"bucket": "other"}),
        # `removed { lifecycle { destroy = false } }`: dropped from state, no API call.
        rc("databricks_group", ["forget"], before={"display_name": "supply_chain_engineers"}),
    ]
    assert check_plan(plan(*skipped)) == []


def test_main_exit_codes(tmp_path, capsys):
    clean = tmp_path / "clean.json"
    clean.write_text(json.dumps(plan(bucket())))
    settings = ["--domain", "supply_chain", "--project", "stockout_radar"]
    assert plan_guard.main([str(clean), *settings]) == 0
    assert "plan guard: OK (1 resources checked)" in capsys.readouterr().out

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(plan(bucket(name="other-project-data"))))
    assert plan_guard.main([str(bad), *settings]) == 1
    assert "aws_s3_bucket.this" in capsys.readouterr().out

    allowed = tmp_path / "delete.json"
    deletion = bucket(actions=["delete"], before={"bucket": "stockout-radar-x"})
    allowed.write_text(json.dumps(plan(deletion)))
    assert plan_guard.main([str(allowed), *settings, "--allow-delete", "aws_s3_bucket.this"]) == 0

    malformed = tmp_path / "malformed.json"
    malformed.write_text("{not json")
    with pytest.raises(SystemExit) as exit_:
        plan_guard.main([str(malformed), *settings])
    assert exit_.value.code == 2
