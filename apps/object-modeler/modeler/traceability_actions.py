"""Check a GitHub pull request using the proposed merge and current issue metadata."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import quote

from .traceability import _commit, _git, validate_change_set


def _gh_json(endpoint):
    result = subprocess.run(["gh", "api", "--method", "GET", endpoint], stdin=subprocess.DEVNULL,
                            text=True, capture_output=True)
    if result.returncode:
        raise ValueError(f"Cannot read GitHub metadata at {endpoint}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def check_pull_request(checkout, repository, pr_number, merge_sha, source_root):
    pull = _gh_json(f"repos/{repository}/pulls/{pr_number}")
    base_ref = pull["base"]["ref"]
    if pull["state"] != "open" or not base_ref.startswith("next/") or base_ref == "next/":
        raise ValueError("Expected an open pull request into next/<edition>")
    live_base = _gh_json(f"repos/{repository}/git/ref/heads/{quote(base_ref, safe='/')}")["object"]["sha"]
    merge = _commit(checkout, merge_sha)
    parents = _git(checkout, "show", "-s", "--format=%P", merge).decode().split()
    if parents != [live_base, pull["head"]["sha"]]:
        raise ValueError("The proposed merge is stale. Rerun this check on the latest PR merge commit.")

    def read_issues(numbers):
        return [_gh_json(f"repos/{repository}/issues/{number}") for number in numbers]

    return validate_change_set(
        checkout, live_base, merge, source_root, base_ref.removeprefix("next/"),
        pull.get("body") or "", read_issues, issue_repository=repository,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--merge-sha", required=True)
    parser.add_argument("--source-root", required=True)
    args = parser.parse_args(argv)
    try:
        report = check_pull_request(args.checkout, args.repository, args.pr, args.merge_sha, args.source_root)
    except (KeyError, OSError, ValueError) as exc:
        print(f"Model change traceability: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
