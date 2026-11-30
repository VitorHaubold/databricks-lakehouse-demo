"""Every source, mart and the conformed layer has its own CODEOWNERS line (GOVERNANCE.md)."""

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


def _domain_folders() -> list[str]:
    folders = ["conformed/"]
    for parent in ("sources", "datamarts"):
        folders += [
            f"{p.relative_to(ROOT)}/"
            for p in sorted((ROOT / parent).iterdir())
            if p.is_dir() and not p.name.startswith(("_", "."))
        ]
    return folders


def test_every_domain_folder_has_its_own_line():
    rules = _rules()
    missing = [f for f in _domain_folders() if _last_match(f + "x", rules) != f"/{f}"]
    default_owner = " ".join(next(owners for pattern, owners in rules if pattern == "*"))
    lines = "\n".join(f"/{folder}  {default_owner}" for folder in missing)
    assert missing == [], (
        "A source or mart folder needs a CODEOWNERS line of its own, naming who reviews it "
        "(replace the owner if it is not the default). Add to .github/CODEOWNERS:\n" + lines
    )


def test_jobs_folder_has_one_line_and_needs_none_per_job():
    rules = _rules()
    assert _last_match("jobs/any_new_job/01_x.ipynb", rules) == "/jobs/"


def test_platform_paths_are_owned_explicitly():
    rules = _rules()
    for path in ("infra/", ".github/", "databricks.yml", "resources/", "lakehouse/"):
        assert _last_match(path + ("x" if path.endswith("/") else ""), rules) == f"/{path}", path


def test_every_line_has_an_owner_handle():
    for pattern, owners in _rules():
        assert owners, pattern
        assert all(OWNER.match(owner) for owner in owners), (pattern, owners)
