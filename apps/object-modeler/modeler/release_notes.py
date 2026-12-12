"""Render draft Markdown release notes from a pinned authored candidate."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
from tempfile import TemporaryDirectory

from .git_snapshot import materialize_tree, require_ancestor, run_git, tracked_blob
from .github_source import SourceBaseline, integration_branch
from .model import Workspace, json_bytes
from .publication import stage_output
from .scope import dependency_closure
from .traceability import RECORD_DIRECTORY, SPECIFICATIONS_REPOSITORY, parse_change_record


def _changes(repository, baseline, candidate):
    names = run_git(repository, "diff", "--name-status", "-z", "--no-renames", baseline, candidate, "--")
    parts = names.split(b"\0")
    return {PurePosixPath(os.fsdecode(path)): status.decode("ascii")
            for status, path in zip(parts[0::2], parts[1::2])}


def _path(value):
    if not isinstance(value, str) or "\\" in value or any(ord(character) < 32 for character in value):
        raise ValueError("Profile library paths must be repository-relative POSIX paths")
    path = PurePosixPath(value)
    if not path.parts or path.is_absolute() or ".." in path.parts or path.as_posix() != value:
        raise ValueError("Profile library paths must be repository-relative POSIX paths")
    return path


def _inline(value):
    return re.sub(r"([\\`*_[\]<>])", r"\\\1", " ".join(value.split()))


def _pr_links(url, index):
    links = index.get(url, [])
    if not isinstance(links, list) or any(
            not isinstance(link, str)
            or not re.fullmatch(r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+/pull/[1-9][0-9]*", link)
            for link in links):
        raise ValueError(f"Invalid GitHub PR link for {url}")
    return sorted(set(links), key=lambda link: (link.rsplit("/", 1)[0], int(link.rsplit("/", 1)[1])))


def _publication_paths(repository, candidate, baseline, profile):
    if not isinstance(profile, dict) or not isinstance(profile.get("libraries"), list) or not profile["libraries"]:
        raise ValueError("A release profile needs a nonempty libraries list")
    primary = sorted({_path(path).as_posix() for path in profile["libraries"]})
    with TemporaryDirectory(prefix="modeler-notes-") as folder:
        directory = Path(folder)
        source = materialize_tree(repository, candidate, directory / "tree", root=baseline.path)
        workspace = Workspace(source, directory / "work")
        return dependency_closure(workspace, primary)


def draft_notes(repository, baseline, candidate, edition, profile_data, *, scope="full",
                pr_index=None, issue_repository=SPECIFICATIONS_REPOSITORY, reviewed=None, draft_metadata=None):
    """Return Markdown and provenance using the same release profile as publication."""
    integration_branch(edition)
    if scope not in {"full", "incremental"}:
        raise ValueError("Release scope must be full or incremental")
    if pr_index is None:
        pr_index = {}
    if not isinstance(pr_index, dict):
        raise ValueError("The PR index must map canonical issue URLs to PR URL lists")
    require_ancestor(repository, baseline.commit, candidate)
    changed = _changes(repository, baseline.commit, candidate)
    root = PurePosixPath(baseline.path)
    profile = json.loads(profile_data)
    if not isinstance(profile, dict) or profile.get("id") != edition:
        raise ValueError("The release profile id must match the requested edition")
    selected, unresolved = _publication_paths(repository, candidate, baseline, profile)
    selected = {root / key for key in selected}
    authored = {key for key in changed if key.is_relative_to(root) and key.suffix == ".otm"}
    scoped = {key for key in authored if key in selected or scope == "full" and changed[key] == "D"}
    warnings = [f"Unresolved dependency {reference} in {library}" for library, reference in unresolved]
    warnings.extend(
        f"Edited library {path.as_posix()} is outside the publication profile. "
        "Include it in the profile or review a deferral and revert the source change before promotion."
        for path in sorted(authored - scoped)
    )
    records = [key for key, status in changed.items()
               if key.parent == RECORD_DIRECTORY and key.suffix == ".json" and status != "D"]
    notes, issues, deferred, covered = [], [], [], set()

    for key in sorted(records):
        try:
            record = parse_change_record(tracked_blob(repository, candidate, key.as_posix()), issue_repository)
            url = record["issue"]
            number = int(url.rsplit("/", 1)[1])
            if key.stem != str(number):
                raise ValueError("record filename does not match its issue")
        except ValueError as exc:
            warnings.append(f"{key}: {exc}")
            continue
        if reason := record.get("deferred_reason"):
            deferred.append({"url": url, "reason": reason})
            continue

        libraries = [entry for entry in record["libraries"] if PurePosixPath(entry["path"]) in scoped]
        if not libraries:
            continue
        links = _pr_links(url, pr_index)
        if not links:
            warnings.append(f"No reviewed pull request links supplied for #{number}")
        paths = sorted(entry["path"] for entry in libraries)
        covered.update(map(PurePosixPath, paths))
        issues.append({"url": url, "prs": links, "paths": paths})
        bullets = [f"### [Issue #{number}]({url})", "", _inline(record["summary"]), "",
                   f"**Compatibility and migration** — {_inline(record['compatibility'])}", ""]
        for entry in sorted(libraries, key=lambda item: item["path"]):
            objects = ", ".join(_inline(identity) for identity in sorted(entry["objects"]))
            library = _inline(entry["path"])
            bullets.append(f"- {library}" + (f" · {objects}" if objects else ""))
        if links:
            bullets.extend(["", "Pull requests " + ", ".join(
                f"[#{link.rsplit('/', 1)[1]}]({link})" for link in links)])
        notes.append((number, "\n".join(bullets)))

    for path in sorted(scoped - covered):
        warnings.append(f"No included issue record covers {path.as_posix()}")
    profile_digest = sha256(profile_data).hexdigest()
    marker = f"<!-- OTA2 candidate {candidate} profile {profile_digest} -->"
    lines = [f"# OTA 2.0 {edition} release notes", "", marker, "",
             f"**Scope** — {scope.capitalize()}",
             f"**Baseline** — {_inline(baseline.publication)} (`{baseline.commit}`)",
             f"**Candidate** — `{candidate}`", ""]
    if notes:
        lines.append("\n\n".join(note for _, note in sorted(notes)))
    else:
        lines.append("No issue-recorded authored changes in the selected scope.")
    markdown = ("\n".join(lines).rstrip() + "\n").encode("utf-8") if reviewed is None else reviewed
    if not markdown.decode("utf-8").strip():
        raise ValueError("Reviewed release notes are empty")
    metadata = {
        "version": 1,
        "edition": edition,
        "baseline_sha": baseline.commit,
        "candidate_sha": candidate,
        "profile_sha256": profile_digest,
        "notes_sha256": sha256(markdown).hexdigest(),
        "scope": scope,
        "issues": sorted(issues, key=lambda item: int(item["url"].rsplit("/", 1)[1])),
        "deferred_issues": sorted(deferred, key=lambda item: int(item["url"].rsplit("/", 1)[1])),
        "warnings": warnings,
    }
    if reviewed is not None:
        if not isinstance(draft_metadata, dict) or any(
                draft_metadata.get(key) != value for key, value in metadata.items() if key != "notes_sha256"):
            raise ValueError("Reviewed release notes were produced from a stale draft. Regenerate the draft.")
        if marker not in markdown.decode("utf-8").splitlines():
            raise ValueError("Reviewed release notes must carry the original candidate and profile marker")
    elif draft_metadata is not None:
        raise ValueError("Supply reviewed Markdown with its original draft provenance")
    return markdown.decode("utf-8"), metadata


def notes_preview(github, profile_path, scope, issue_repository):
    """Adapt the edition's integrated preview to the notes renderer."""
    def render(_previous, candidate, report):
        if report["candidate"]["pull"] is not None:
            return None
        if profile_path is None:
            return {"error": "Configure a release profile to preview draft release notes."}
        index = {}
        for issue in report["plan"]:
            links = []
            for pull in issue["pulls"]:
                if not pull.get("mergeSha"):
                    continue
                try:
                    require_ancestor(github.checkout, pull["mergeSha"], candidate)
                except ValueError:
                    continue
                links.append(pull["url"])
            index[issue["url"]] = links
        try:
            markdown, metadata = draft_notes(
                github.checkout, github.baseline, candidate, github.edition, profile_path.read_bytes(),
                scope=scope, pr_index=index, issue_repository=issue_repository,
            )
        except (OSError, TypeError, ValueError) as exc:
            return {"error": str(exc)}
        return {"markdown": markdown, "metadata": metadata}

    return render


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True, help="Local authored-source Git clone")
    parser.add_argument("--baseline", type=Path, required=True, help="Published source baseline descriptor")
    parser.add_argument("--candidate", required=True, help="Full candidate commit SHA")
    parser.add_argument("--edition", required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--scope", choices=("full", "incremental"), required=True)
    parser.add_argument("--pr-index", type=Path, help="JSON mapping issue URLs to reviewed PR links")
    parser.add_argument("--issue-repository", default=SPECIFICATIONS_REPOSITORY)
    parser.add_argument("--reviewed", type=Path, help="Reviewed Markdown to bind to the candidate")
    parser.add_argument("--reviewed-from", type=Path, help="Original draft release-notes.json")
    parser.add_argument("--output", type=Path, required=True, help="New directory for Markdown and provenance")
    args = parser.parse_args(argv)
    try:
        notes, metadata = draft_notes(
            args.repository, SourceBaseline.read(args.baseline), args.candidate, args.edition,
            args.profile.read_bytes(), scope=args.scope,
            pr_index=json.loads(args.pr_index.read_bytes()) if args.pr_index else None,
            issue_repository=args.issue_repository,
            reviewed=args.reviewed.read_bytes() if args.reviewed else None,
            draft_metadata=json.loads(args.reviewed_from.read_bytes()) if args.reviewed_from else None,
        )
        with stage_output(args.output) as directory:
            (directory / "RELEASE-NOTES.md").write_bytes(notes.encode("utf-8"))
            (directory / "release-notes.json").write_bytes(json_bytes(metadata))
        for warning in metadata["warnings"]:
            print(f"Release notes: {warning}", file=sys.stderr)
        return int(bool(args.reviewed and metadata["warnings"]))
    except (OSError, TypeError, ValueError) as exc:
        print(f"Release notes: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
