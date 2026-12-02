"""The CODEOWNERS lines (GOVERNANCE.md): explicit ones for the platform, and no job lines."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWNER = re.compile(r"^@[\w.-]+(/[\w.-]+)?$")


def _rules() -> list[tuple[str, list[str]]]:
    rules = []
    for raw in (ROOT / ".github" / "CODEOWNERS").read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            pattern, *owners = line.split()
            rules.append((pattern, owners))
    return rules


def _last_match(path: str, rules: list[tuple[str, list[str]]]) -> str | None:
    """GitHub uses the last matching line. Only `*` and anchored folder patterns are used here."""
    match = None
    for pattern, _ in rules:
        if pattern == "*" or path.startswith(pattern.lstrip("/")):
            match = pattern
    return match


def test_platform_paths_are_owned_explicitly():
    rules = _rules()
    for path in ("infra/", ".github/", "lakehouse/", "scripts/", "frontend/", "Makefile"):
        assert _last_match(path + ("x" if path.endswith("/") else ""), rules) == f"/{path}", path


def test_no_line_names_the_jobs_the_bundle_or_the_generated_resources():
    patterns = {pattern for pattern, _ in _rules()}
    assert not patterns & {"/jobs/", "/databricks.yml", "/resources/"}


def test_every_line_has_an_owner_handle():
    for pattern, owners in _rules():
        assert owners, pattern
        assert all(OWNER.match(owner) for owner in owners), (pattern, owners)
