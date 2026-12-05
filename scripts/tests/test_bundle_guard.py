import shutil
from pathlib import Path

import bundle_guard
import pytest
import yaml

FIXTURE = Path(__file__).parent / "fixtures" / "bundle"


def check(root):
    return bundle_guard.check_files(root, domain="sample_retail")


@pytest.fixture
def root(tmp_path):
    shutil.copytree(FIXTURE, tmp_path / "bundle")
    return tmp_path / "bundle"


def edit(root, mutate, name="databricks.yml"):
    path = root / name
    data = yaml.safe_load(path.read_text())
    mutate(data)
    path.write_text(yaml.safe_dump(data))


def set_key(*keys, value):
    def mutate(data):
        for key in keys[:-1]:
            data = data.setdefault(key, {})
        data[keys[-1]] = value

    return mutate


def test_files_accepts_the_sample_bundle(root):
    assert check(root) == []


@pytest.mark.parametrize(
    "mutate",
    [
        set_key("workspace", value={"host": "https://x.cloud.databricks.com"}),
        set_key("python", value={"venv_path": ".venv"}),
        set_key("scripts", value={"build": {"content": "echo hi"}}),
        set_key("artifacts", value={"wheel": {"type": "whl"}}),
        set_key("presets", value={"name_prefix": "x"}),
        set_key("targets", "dev", "presets", value={"name_prefix": "x"}),
        set_key("targets", "dev", "workspace", value={"host": "https://x"}),
        set_key("bundle", "git", value={"branch": "main"}),
        set_key("sync", "paths", value=["../outside"]),
        set_key("resources", value={"pipelines": {"p": {}}}),
    ],
    ids=[
        "workspace_host",
        "python",
        "scripts",
        "artifacts",
        "presets",
        "target_presets",
        "target_host",
        "bundle_extra",
        "sync_outside",
        "resource_type",
    ],
)
def test_files_rejects_keys_outside_the_allow_list(root, mutate):
    edit(root, mutate)
    violations = check(root)
    assert violations
    assert all("databricks.yml" in line for line in violations)


def test_files_rejects_grants(root):
    edit(
        root,
        set_key("targets", "prod", "resources", "schemas", "s", "grants", value=[{"x": 1}]),
        "resources/house.yml",
    )
    violations = check(root)
    assert any("grants" in line and "house.yml" in line for line in violations)


def test_files_rejects_foreign_run_as(root):
    edit(root, set_key("targets", "prod", "run_as", value={"service_principal_name": "abc"}))
    assert any("run_as" in line for line in check(root))


def test_files_rejects_missing_run_as_in_staging(root):
    edit(root, lambda data: data["targets"]["staging"].pop("run_as"))
    assert any("run_as" in line for line in check(root))


def test_files_rejects_group_above_view(root):
    edit(
        root,
        set_key(
            "targets",
            "prod",
            "permissions",
            value=[{"group_name": "sample_retail_engineers", "level": "CAN_MANAGE"}],
        ),
    )
    assert any("permissions" in line for line in check(root))


def test_files_rejects_foreign_group(root):
    edit(
        root,
        set_key("permissions", value=[{"group_name": "admins", "level": "CAN_VIEW"}]),
    )
    assert any("permissions" in line for line in check(root))


def test_files_rejects_user_principal(root):
    edit(
        root,
        set_key(
            "targets", "staging", "permissions", value=[{"user_name": "a@b.c", "level": "CAN_VIEW"}]
        ),
    )
    assert any("permissions" in line for line in check(root))


def test_files_rejects_resource_override_other_than_permissions(root):
    edit(
        root,
        set_key("targets", "staging", "resources", "jobs", "x", "tasks", value=[]),
        "resources/jobs/x.job.yml",
    )
    violations = check(root)
    assert any("x.job.yml" in line and "tasks" in line for line in violations)


def test_files_rejects_job_permission_above_view(root):
    edit(
        root,
        set_key(
            "targets",
            "staging",
            "resources",
            "jobs",
            "x",
            "permissions",
            value=[{"group_name": "sample_retail_analysts", "level": "CAN_MANAGE"}],
        ),
        "resources/jobs/x.job.yml",
    )
    assert any("x.job.yml" in line for line in check(root))


def write(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


BAD = "workspace:\n  host: https://x\n"


@pytest.mark.parametrize(
    "name", ["resources/.hidden.yml", "resources/a/b/deep.yml"], ids=["hidden", "deep"]
)
def test_files_follows_hidden_and_recursive_includes(root, name):
    edit(root, lambda data: data["include"].append("resources/**/*.yml"))
    write(root, name, BAD)
    assert any(name in line for line in check(root))


def test_files_rejects_nested_include(root):
    edit(root, set_key("include", value=["resources/*.yml", "resources/jobs/*.yml"]))
    edit(root, set_key("include", value=["other.yml"]), "resources/house.yml")
    assert any("house.yml: include" in line for line in check(root))


@pytest.mark.parametrize("pattern", ["/etc/*.yml", "../x/*.yml", 5, "nothing/*.yml"])
def test_files_rejects_bad_include_patterns(root, pattern):
    edit(root, lambda data: data["include"].append(pattern))
    assert any("include" in line for line in check(root))


def test_files_rejects_yaml_under_resources_outside_the_includes(root):
    write(root, "resources/extra/z.yaml", BAD)
    write(root, "platform.yml", BAD)
    write(root, "tests/fixtures/x.yml", BAD)
    write(root, "jobs/x/settings.yml", "kind: source\n")
    violations = check(root)
    assert any("resources/extra/z.yaml" in line for line in violations)
    assert len(violations) == 1


def test_files_ignores_yaml_outside_resources(root):
    write(root, "platform.yml", BAD)
    write(root, "tests/fixtures/x.yml", BAD)
    assert check(root) == []


@pytest.mark.parametrize(
    "mutate",
    [
        set_key("variables", "run_as_application_id", "default", value="foreign"),
        set_key("variables", "app_application_id", "lookup", value={"x": "y"}),
        set_key("variables", "domain", "default", value="other"),
        set_key("targets", "prod", "variables", "run_as_application_id", value="foreign"),
        set_key("targets", "dev", "variables", "app_application_id", value="foreign"),
        set_key("targets", "dev", "variables", "domain", value="other"),
        set_key("targets", "prod", "variables", "env", value="staging"),
        set_key("targets", "qa", value={"mode": "development"}),
    ],
    ids=[
        "run_as_default",
        "app_lookup",
        "domain_default",
        "target_run_as",
        "target_app",
        "target_domain",
        "target_env",
        "target_name",
    ],
)
def test_files_rejects_variable_and_target_bypasses(root, mutate):
    edit(root, mutate)
    assert check(root)


def test_files_accepts_pinned_variable_values(root):
    edit(root, set_key("variables", "run_as_application_id", "default", value=""))
    edit(root, set_key("targets", "dev", "variables", "domain", value="sample_retail"))
    assert check(root) == []


def test_files_requires_env_on_every_target(root):
    edit(root, lambda data: data["targets"]["staging"]["variables"].pop("env"))
    assert any("targets.staging.variables.env: required" in line for line in check(root))


def test_files_requires_includes_under_resources(root):
    edit(root, lambda data: data["include"].append("other/*.yml"))
    assert any("must start with resources/" in line for line in check(root))
