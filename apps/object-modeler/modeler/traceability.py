"""Validate the issue trail for a proposed authored model change."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

SPECIFICATIONS_REPOSITORY = "OpenTravel/opentravel-specifications"
RECORD_DIRECTORY = PurePosixPath(".github/model-changes")


def _repository_pattern(repository):
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("Issue repository must be a GitHub owner/repository")
    return re.escape(repository)


def _issue_number(url, repository):
    pattern = rf"https://github\.com/{_repository_pattern(repository)}/issues/([1-9][0-9]*)"
    match = re.fullmatch(pattern, url, re.IGNORECASE) if isinstance(url, str) else None
    if not match:
        raise ValueError(f"Expected a canonical GitHub issue URL in {repository}")
    return int(match[1])


def linked_issues(pr_body, issue_repository=SPECIFICATIONS_REPOSITORY):
    """Return issue numbers linked from a PR body, independent of GitHub transport."""
    repository = _repository_pattern(issue_repository)
    mention = re.compile(
        rf"(?<![\w@./:-])(?:https://github\.com/{repository}/issues/|{repository}#)"
        r"([1-9][0-9]*)(?![\w/%-])",
        re.IGNORECASE,
    )
    declarations = re.findall(r"^[ \t]*(?:[-*][ \t]+)?Model change issue:[ \t]*(.*)$",
                              pr_body, re.IGNORECASE | re.MULTILINE)
    if declarations:
        numbers = set()
        for line in declarations:
            value = line.strip()
            if value.startswith("<") and value.endswith(">"):
                value = value[1:-1] if value.startswith("<https://") else value
            match = mention.fullmatch(value)
            if match is None:
                raise ValueError(f"Each Model change issue line must link one issue in {issue_repository}")
            numbers.add(int(match[1]))
        return tuple(sorted(numbers))
    return tuple(sorted({int(number) for number in mention.findall(pr_body)}))


def record_path(issue_number):
    if type(issue_number) is not int or issue_number <= 0:
        raise ValueError("Issue number must be a positive integer")
    return RECORD_DIRECTORY / f"{issue_number}.json"


def _repository_path(value):
    if not isinstance(value, str) or "\\" in value or any(ord(char) < 32 for char in value):
        raise ValueError(f"Expected a repository-relative POSIX path, got {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or ".." in path.parts or path.as_posix() != value:
        raise ValueError(f"Expected a repository-relative POSIX path, got {value!r}")
    return path


def _is_library(path):
    return path.suffix == ".otm"


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must contain text")


def _list(value, field):
    if not isinstance(value, list):
        raise ValueError(f"{field} must be an array")
    return value


def _validate_record(record, issue_repository):
    if not isinstance(record, dict) or type(record.get("version")) is not int or record["version"] != 1:
        raise ValueError("Model change record must be an object with version 1")
    _issue_number(record.get("issue"), issue_repository)
    _text(record.get("summary"), "summary")
    _text(record.get("compatibility"), "compatibility")
    if "deferred_reason" in record:
        _text(record["deferred_reason"], "deferred_reason")
    libraries = _list(record.get("libraries"), "libraries")
    if not libraries:
        raise ValueError("libraries must contain at least one authored library path")
    seen = set()
    for library in libraries:
        if not isinstance(library, dict):
            raise ValueError("Each library entry must contain a path and an objects array")
        path = _repository_path(library.get("path"))
        if not _is_library(path):
            raise ValueError(f"Library path must name an .otm file: {path}")
        if path in seen:
            raise ValueError(f"Duplicate library path: {path}")
        seen.add(path)
        for identity in _list(library.get("objects"), f"objects for {path}"):
            _text(identity, f"Object identity for {path}")
    for evidence in _list(record.get("evidence"), "evidence"):
        _repository_path(evidence)
    return record


def parse_change_record(data, issue_repository=SPECIFICATIONS_REPOSITORY):
    """Read JSON bytes or text and validate the common per-issue record."""
    return _validate_record(json.loads(data), issue_repository)


def pack_change_record(issue, libraries, summary, compatibility, evidence=(),
                       *, issue_repository=SPECIFICATIONS_REPOSITORY, deferred_reason=None):
    """Return validated, stable JSON bytes for a per-issue Git file."""
    record = {
        "version": 1,
        "issue": issue,
        "libraries": list(libraries),
        "summary": summary,
        "compatibility": compatibility,
        "evidence": list(evidence),
    }
    if deferred_reason is not None:
        record["deferred_reason"] = deferred_reason
    _validate_record(record, issue_repository)
    return (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode()


def _git(repo, *args):
    result = subprocess.run(
        ["git", "--no-replace-objects", "-C", os.fspath(repo), *args],
        stdin=subprocess.DEVNULL, capture_output=True, env={**os.environ, "GIT_GRAFT_FILE": os.devnull},
    )
    if result.returncode:
        detail = result.stderr.decode(errors="replace").strip()
        raise ValueError(detail or f"git {args[0]} exited with status {result.returncode}")
    return result.stdout


def _commit(repo, ref):
    return _git(repo, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode().strip()


def _read_record(repo, head, number, issue_repository):
    path = record_path(number)
    try:
        entry = _git(repo, "ls-tree", "-z", "--full-tree", head, "--", f":(literal){path}")
        if not entry or not entry.startswith((b"100644 blob ", b"100755 blob ")):
            raise ValueError("Expected a regular record file in the candidate tree")
        record = parse_change_record(_git(repo, "cat-file", "blob", f"{head}:{path}"), issue_repository)
        if _issue_number(record["issue"], issue_repository) != number:
            raise ValueError(f"Record must identify issue #{number}")
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc
    return record


def _validate_issue(number, issue, repository, edition):
    try:
        matches = issue and "pull_request" not in issue and _issue_number(issue.get("html_url"), repository) == number
    except ValueError:
        matches = False
    if not matches:
        raise ValueError(f"{repository}#{number} was not found as an issue in the specifications repository")
    if issue.get("state") != "open":
        raise ValueError(f"{repository}#{number} must be open")
    assignees = issue.get("assignees")
    if not isinstance(assignees, list) or not any(
            isinstance(assignee, dict) and isinstance(assignee.get("login"), str) and assignee["login"].strip()
            for assignee in assignees):
        raise ValueError(f"{repository}#{number} must have an assigned editor")
    milestone = issue.get("milestone")
    if not isinstance(milestone, dict) or milestone.get("title") != edition:
        raise ValueError(f"{repository}#{number} must have the {edition!r} milestone")


def _changed_files(repo, base, head, root):
    if root.parts:
        trees = _git(repo, "ls-tree", "-z", "--full-tree", base, "--", f":(literal){root}")
        trees += _git(repo, "ls-tree", "-z", "--full-tree", head, "--", f":(literal){root}")
        if not any(row.startswith(b"040000 tree ") for row in trees.split(b"\0")):
            raise ValueError(f"Authored source directory is missing from both revisions: {root}")
    fields = _git(repo, "diff", "--name-status", "-z", "--no-renames", "--ignore-submodules=none",
                  base, head, "--").split(b"\0")[:-1]
    authored = set()
    records = {}
    for status, name in zip(fields[::2], fields[1::2], strict=True):
        path = PurePosixPath(os.fsdecode(name))
        if path.is_relative_to(RECORD_DIRECTORY):
            match = re.fullmatch(r"([1-9][0-9]*)\.json", path.relative_to(RECORD_DIRECTORY).as_posix())
            if not match:
                raise ValueError(f"Expected a versioned issue record at .github/model-changes/<issue>.json, got {str(path)!r}")
            records[int(match[1])] = status
        if path.is_relative_to(root) and _is_library(path):
            authored.add(path)
    return authored, records


def _record_paths(record):
    return {PurePosixPath(library["path"]) for library in record["libraries"]}


def _transition(repo, base, number, status, record, paths, changed, issue_repository):
    """Validate coverage changes and return whether the record covers authored paths."""
    current_reason = record.get("deferred_reason")
    if status == b"A":
        if current_reason:
            raise ValueError("A new issue record cannot start as deferred")
        previous = {}
    elif status is not None:
        previous = _read_record(repo, base, number, issue_repository)
    else:
        return not current_reason
    previous_paths = _record_paths(previous) if previous else set()
    if previous_paths - paths:
        raise ValueError("Keep the recorded library paths to retain the audit history")
    if unaccounted := paths - previous_paths - changed:
        listing = ", ".join(repr(path.as_posix()) for path in sorted(unaccounted))
        raise ValueError(f"Newly recorded libraries must change in this PR: {listing}")
    if bool(current_reason) != bool(previous.get("deferred_reason")):
        if not paths & changed:
            raise ValueError("Deferring or resuming a recorded change requires an authored model change")
        return True
    return not current_reason


def validate_change_set(repo, base, head, source_root, edition, pr_body, issue_metadata,
                        *, issue_repository=SPECIFICATIONS_REPOSITORY):
    """Check a Git candidate using issue snapshots or a callback that accepts issue numbers."""
    _text(edition, "Edition")
    root = PurePosixPath(".") if source_root == "." else _repository_path(source_root)
    base, head = _commit(repo, base), _commit(repo, head)
    try:
        _git(repo, "merge-base", "--is-ancestor", base, head)
    except ValueError as exc:
        raise ValueError("Candidate must include the integration base. Use the proposed merge commit "
                         "or refresh the topic branch.") from exc
    changed, touched = _changed_files(repo, base, head, root)
    report = {"base": base, "head": head, "edition": edition,
              "changed_paths": sorted(path.as_posix() for path in changed), "issues": []}
    if not changed and not touched:
        return report

    for number, status in touched.items():
        if status == b"D":
            raise ValueError(f"Keep {record_path(number)} for the audit trail. Link the open issue, "
                             "revert the authored change, and add a deferred_reason to its record.")
    numbers = linked_issues(pr_body, issue_repository)
    if not numbers:
        raise ValueError(f"The PR must link a model-change issue in {issue_repository}")
    if unlinked := sorted(touched.keys() - set(numbers)):
        listing = ", ".join(f"#{number}" for number in unlinked)
        raise ValueError(f"The PR must link the issue for every changed record. Missing links: {listing}")
    if callable(issue_metadata):
        issue_metadata = issue_metadata(numbers)
    metadata = {issue.get("number"): issue for issue in _list(issue_metadata, "Issue metadata")
                if isinstance(issue, dict) and type(issue.get("number")) is int}
    covered = set()
    for number in numbers:
        _validate_issue(number, metadata.get(number), issue_repository, edition)
        record = _read_record(repo, head, number, issue_repository)
        paths = _record_paths(record)
        outside = sorted(path for path in paths if not path.is_relative_to(root))
        if outside:
            raise ValueError(f"{record_path(number)} lists a library outside {root}: {outside[0].as_posix()!r}")
        try:
            if _transition(repo, base, number, touched.get(number), record, paths, changed, issue_repository):
                covered.update(paths)
        except ValueError as exc:
            raise ValueError(f"{record_path(number)}: {exc}") from exc
        entry = {"number": number, "url": record["issue"], "record": record_path(number).as_posix()}
        if "deferred_reason" in record:
            entry["deferred_reason"] = record["deferred_reason"]
        report["issues"].append(entry)
    if missing := changed - covered:
        paths = ", ".join(repr(path.as_posix()) for path in sorted(missing))
        raise ValueError(f"Authored paths missing from the linked issue records: {paths}")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--base", required=True, help="Current integration commit")
    parser.add_argument("--head", required=True, help="Proposed merge commit or current topic commit")
    parser.add_argument("--source-root", required=True, help="Repository-relative authored source directory")
    parser.add_argument("--edition", required=True, help="Target issue milestone title")
    parser.add_argument("--pr-body", type=Path, required=True, help="File containing the PR body")
    parser.add_argument("--issue-metadata", type=Path, required=True, help="JSON array of GitHub REST issue objects")
    parser.add_argument("--issue-repository", default=SPECIFICATIONS_REPOSITORY)
    args = parser.parse_args(argv)
    try:
        report = validate_change_set(
            args.repo, args.base, args.head, args.source_root, args.edition,
            args.pr_body.read_text(encoding="utf-8"), json.loads(args.issue_metadata.read_bytes()),
            issue_repository=args.issue_repository,
        )
    except (OSError, ValueError) as exc:
        print(f"Model change traceability: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
