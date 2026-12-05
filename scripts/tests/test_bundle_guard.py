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
