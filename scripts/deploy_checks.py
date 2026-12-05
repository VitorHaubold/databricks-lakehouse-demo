"""The small checks the domain-deploy and domain-release workflows run, standard library only.

`domain-for REPO MAPPING` prints the domain registered for a repo (MAPPING is the `DOMAIN_REPOS`
JSON object `{"owner/repo": "<domain>"}`); `check-sha SHA` accepts a full lowercase commit sha;
`staging-passed RUNS_JSON --sha SHA --robot APP_ID` exits 0 when a staging run of the pipeline
job for that commit ended SUCCESS, started by that robot. RUNS_JSON is the output of
`databricks jobs list-runs --job-id ID --output json`. Each failure is one line on stderr, exit 1.
"""

import argparse
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path

SHA = re.compile(r"[0-9a-f]{40}")


def domain_for(repo: str, mapping_json: str) -> str:
    """The domain registered for `repo` in the `DOMAIN_REPOS` mapping."""
    try:
        mapping = json.loads(mapping_json)
    except json.JSONDecodeError as error:
        raise ValueError(f"DOMAIN_REPOS is not JSON: {error}") from error
    if not isinstance(mapping, dict):
        raise ValueError('DOMAIN_REPOS must be a JSON object {"owner/repo": "<domain>"}')
    domain = mapping.get(repo)
    if not isinstance(domain, str) or not domain:
        raise ValueError(f"{repo} is not registered in DOMAIN_REPOS")
    return domain


def check_sha(sha: str) -> str:
    """`sha` when it is 40 lowercase hex characters (a branch name or short sha is refused)."""
    if not SHA.fullmatch(sha):
        raise ValueError(f"sha must be 40 lowercase hex characters (got '{sha}')")
    return sha


def _commit(run: dict) -> str | None:
    for parameter in run.get("job_parameters") or []:
        if parameter.get("name") == "commit":
            return parameter.get("value")
    return None


def staging_passed(runs: list[dict], sha: str, robot: str) -> bool:
    """True when a run ended exactly SUCCESS (not SUCCESS_WITH_FAILURES), was started by `robot`
    (a robot's runs record its application id) and was given `commit=<sha>`."""
    return any(
        (run.get("state") or {}).get("result_state") == "SUCCESS"
        and run.get("creator_user_name") == robot
        and _commit(run) == sha
        for run in runs
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    domain = commands.add_parser("domain-for")
    domain.add_argument("repo")
    domain.add_argument("mapping")
    commands.add_parser("check-sha").add_argument("sha")
    passed = commands.add_parser("staging-passed")
    passed.add_argument("runs", type=Path)
    passed.add_argument("--sha", required=True)
    passed.add_argument("--robot", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "domain-for":
            print(domain_for(args.repo, args.mapping))
        elif args.command == "check-sha":
            print(check_sha(args.sha))
        else:
            runs = json.loads(args.runs.read_text() or "[]")
            if not staging_passed(runs, check_sha(args.sha), args.robot):
                raise ValueError(f"staging has not passed for {args.sha}")
    except (ValueError, OSError) as error:
        print(f"deploy_checks: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
