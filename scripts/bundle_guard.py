"""Static allow-list over a jobs repo's `databricks.yml` and its includes, read as YAML.

Runs with no credentials, before any `bundle validate`. One line per violation, naming the file
and the key path. `resources/` content itself is covered by "generate with no diff".
"""

import argparse
import glob
import sys
from pathlib import Path

import yaml

TOP_KEYS = {"bundle", "include", "sync", "variables", "targets", "resources", "permissions"}
TARGET_KEYS = {"mode", "default", "variables", "run_as", "permissions", "resources", "workspace"}
RESOURCE_TYPES = {"jobs", "schemas", "volumes"}
RUN_AS = {"service_principal_name": "${var.run_as_application_id}"}
USER = "${workspace.current_user.userName}"
APP_SP = "${var.app_application_id}"
TARGETS = ("dev", "staging", "prod")
APP_IDS = ("run_as_application_id", "app_application_id")
ROLES = ("engineers", "analysts", "viewers")


def allowed(value, keys, where, out):
    """Report every key of the mapping `value` that is not in `keys`."""
    if not isinstance(value, dict):
        out.append(f"{where}: must be a mapping")
        return {}
    out.extend(f"{where}.{key}: not allowed" for key in value if key not in keys)
    return value


def check_permissions(entries, where, domain, out, extra=()):
    """Allowed entries: the domain groups at CAN_VIEW, plus `extra` (kind, value, level) triples."""
    ok = {("group_name", f"{domain}_{role}", "CAN_VIEW") for role in ROLES} | set(extra)
    if not isinstance(entries, list):
        out.append(f"{where}: must be a list")
        return
    for index, entry in enumerate(entries):
        who = {k: v for k, v in entry.items() if k != "level"} if isinstance(entry, dict) else {}
        triple = (*next(iter(who.items()), (None, None)), entry.get("level") if who else None)
        if len(who) != 1 or triple not in ok:
            out.append(f"{where}[{index}]: {entry} is not an allowed permission")


def check_resources(resources, where, out, *, top, domain):
    for rtype, items in allowed(resources, RESOURCE_TYPES, where, out).items():
        if rtype not in RESOURCE_TYPES or not isinstance(items, dict):
            continue
        for name, body in items.items():
            at = f"{where}.{rtype}.{name}"
            if rtype != "jobs":
                if isinstance(body, dict) and "grants" in body:
                    out.append(f"{at}.grants: not allowed")
            elif not top:
                override = allowed(body, {"permissions"}, at, out)
                if "permissions" in override:
                    extra = [("service_principal_name", APP_SP, "CAN_MANAGE_RUN")]
                    perms = override["permissions"]
                    check_permissions(perms, f"{at}.permissions", domain, out, extra)


def check_required(name, target, where, out):
    """What the main file's targets must set: `variables.env`, and `run_as` in staging and prod."""
    if name in TARGETS and "env" not in (target.get("variables") or {}):
        out.append(f"{where}.variables.env: required, {name}")
    if name in ("staging", "prod") and "run_as" not in target:
        out.append(f"{where}.run_as: required, {RUN_AS}")


def check_target(name, target, where, out, domain, *, main):
    target = allowed(target, TARGET_KEYS, where, out)
    if name not in TARGETS:
        out.append(f"{where}: target name must be one of {', '.join(TARGETS)}")
    for var, value in (target.get("variables") or {}).items():
        if var in APP_IDS or (var == "domain" and value != domain):
            out.append(f"{where}.variables.{var}: not allowed")
        if var == "env" and value != name:
            out.append(f"{where}.variables.env: must be {name}")
    allowed(target.get("workspace", {}), {"root_path"}, f"{where}.workspace", out)
    if "run_as" in target and target["run_as"] != RUN_AS:
        out.append(f"{where}.run_as: must be {RUN_AS}")
    if main:
        check_required(name, target, where, out)
    extra = []
    if name == "dev":
        extra = [
            ("user_name", USER, "CAN_MANAGE"),
            ("group_name", f"{domain}_engineers", "CAN_MANAGE"),
        ]
    if "permissions" in target:
        check_permissions(target["permissions"], f"{where}.permissions", domain, out, extra)
    if "resources" in target:
        check_resources(target["resources"], f"{where}.resources", out, top=False, domain=domain)


def check_variables(variables, out, domain):
    pinned = {"domain": domain, **dict.fromkeys(APP_IDS, "")}
    for var, want in pinned.items():
        entry = (variables or {}).get(var) or {}
        extra = set(entry) - {"description", "default"}
        if extra or entry.get("default", want) != want:
            out.append(f"variables.{var}: only a description and a default of {want!r}")


def check_file(path, doc, domain, out, *, main):
    name = path.as_posix()
    msgs = []
    doc = allowed(doc, TOP_KEYS, "", msgs)
    check_variables(doc.get("variables"), msgs, domain)
    if "include" in doc and not main:
        msgs.append("include: only allowed in databricks.yml")
    if "bundle" in doc:
        allowed(doc["bundle"], {"name"}, "bundle", msgs)
    if "sync" in doc:
        sync = allowed(doc["sync"], {"paths", "exclude"}, "sync", msgs)
        for item in sync.get("paths", []):
            if not str(item).startswith("jobs") or ".." in str(item):
                msgs.append(f"sync.paths: {item} is not under jobs")
    if "permissions" in doc:
        check_permissions(doc["permissions"], "permissions", domain, msgs)
    if "resources" in doc:
        check_resources(doc["resources"], "resources", msgs, top=True, domain=domain)
    for tname, target in (doc.get("targets") or {}).items():
        check_target(tname, target, f"targets.{tname}", msgs, domain, main=main)
    out.extend(f"{name}: {msg.lstrip('.')}" for msg in msgs)


def included(root, patterns, out):
    """Files the CLI would include: recursive, hidden files too; bad patterns are violations."""
    found = []
    for pattern in patterns if isinstance(patterns, list) else [patterns]:
        parts = Path(str(pattern)).parts
        if not isinstance(pattern, str) or Path(pattern).is_absolute() or ".." in parts:
            out.append(
                f"databricks.yml: include {pattern!r} must be a relative path inside the bundle"
            )
            continue
        if not pattern.startswith("resources/"):
            out.append(f"databricks.yml: include {pattern!r} must start with resources/")
            continue
        matches = sorted(glob.glob(str(root / pattern), recursive=True, include_hidden=True))
        if not matches:
            out.append(f"databricks.yml: include {pattern!r} matches no file")
        found += [Path(m) for m in matches if Path(m).is_file()]
    return found


def check_files(root, domain):
    """Violations over `databricks.yml`, its includes and YAML under resources/ they miss."""
    root = Path(root)
    main = root / "databricks.yml"
    out = []
    docs = {main: yaml.safe_load(main.read_text()) or {}}
    for path in included(root, docs[main].get("include", []), out):
        docs[path] = yaml.safe_load(path.read_text()) or {}
    for path in sorted((root / "resources").rglob("*")):
        if path.suffix in (".yml", ".yaml") and path not in docs:
            out.append(f"{path.relative_to(root).as_posix()}: YAML outside the checked includes")
    for path, doc in docs.items():
        check_file(path.relative_to(root), doc, domain, out, main=path == main)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["files"])
    parser.add_argument("root", type=Path)
    parser.add_argument("--domain", required=True)
    args = parser.parse_args(argv)
    violations = check_files(args.root, args.domain)
    for violation in violations:
        print(violation)
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
