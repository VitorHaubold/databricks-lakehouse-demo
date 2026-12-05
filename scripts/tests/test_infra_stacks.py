"""Greps over the Terraform stacks: rules a plan can't show."""

import re
from pathlib import Path

INFRA = Path(__file__).resolve().parents[2] / "infra"


def _stack_files(root: Path = INFRA) -> list[Path]:
    return [path for path in root.rglob("*.tf") if ".terraform" not in path.parts]


def test_no_grants_plural_resource():
    plural = re.compile(r'resource\s+"databricks_grants"')
    offenders = [p for p in _stack_files(INFRA / "databricks") if plural.search(p.read_text())]
    assert offenders == [], "identity grants are databricks_grant, never databricks_grants"


def test_stacks_have_no_sample_names():
    assert _stack_files(), "no stacks found"
    offenders = [
        f"{path.relative_to(INFRA)}: {word}"
        for path in _stack_files()
        for word in ("sample_", "stockout")
        if word in path.read_text()
    ]
    assert offenders == [], "the stacks take every domain and project from platform.yml"
