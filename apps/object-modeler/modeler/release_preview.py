"""Read-only previews of pinned OpenTravel integration branches and pull requests."""
from collections import defaultdict
from dataclasses import asdict
import json
from pathlib import Path, PurePosixPath
import re
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlencode

from lxml import etree as ET

from .assessment import digest, fingerprint
from .github_source import verify_baseline
from .github_workspace import gh
from .git_snapshot import COMMIT, materialize_tree, require_ancestor, require_commit, run_git, tracked_blob
from .review import compare_inputs
from .scope import profile
from .traceability import RECORD_DIRECTORY, SPECIFICATIONS_REPOSITORY, linked_issues, parse_change_record


def _commit_link(repository, sha):
    return f"https://github.com/{repository}/commit/{sha}"


def _https(url):
    return url if isinstance(url, str) and url.startswith("https://") else None


def _record_number(path):
    name = PurePosixPath(path)
    return int(name.stem) if name.parent == RECORD_DIRECTORY and re.fullmatch(r"[1-9][0-9]*\.json", name.name) else None


class ReleasePreview:
    """Preview a configured edition without mutating GitHub or the working tree."""

    def __init__(self, github, *, assessment=None, published_manifest=None, release_profile=None, draft_notes=None,
                 issue_repository=SPECIFICATIONS_REPOSITORY):
        self.github = github
        self.checkout = github.checkout
        self.baseline = github.baseline
        self.repository = self.baseline.repository
        self.issue_repository = issue_repository
        self.assessment = Path(assessment) if assessment else None
        self.published_manifest = Path(published_manifest) if published_manifest else None
        self.release_profile = Path(release_profile) if release_profile else None
        self.draft_notes = draft_notes

    def _read(self, endpoint, *, pages=False, **query):
        flags = ("--paginate", "--slurp") if pages else ()
        fields = [value for key, argument in query.items() for value in ("-f", f"{key}={argument}")]
        return gh("api", "--method", "GET", *flags, endpoint, *fields)

    def _list(self, endpoint, *, items=None, **query):
        pages = self._read(endpoint, pages=True, per_page=100, **query)
        return [item for page in pages for item in (page.get(items, []) if items else page)]

    def _checkout_commit(self, sha, ref):
        if not isinstance(sha, str) or not COMMIT.fullmatch(sha):
            raise ValueError("GitHub did not return a full commit SHA for the preview")
        try:
            return require_commit(self.checkout, sha)
        except ValueError:
            with self.github.lock:
                self.github.git_remote("fetch", "--no-tags", "--no-write-fetch-head", "--refmap=",
                                       "--", self.github.remote, ref)
            return require_commit(self.checkout, sha)

    def _records(self, previous, candidate):
        changes = run_git(self.checkout, "diff", "--name-only", "--no-renames", "-z",
                          previous, candidate, "--", RECORD_DIRECTORY.as_posix())
        records = {}
        warnings = []
        for entry in changes.decode().split("\0"):
            number = _record_number(entry)
            if number is None:
                continue
            try:
                record = parse_change_record(tracked_blob(self.checkout, candidate, entry), self.issue_repository)
                if int(record["issue"].rsplit("/", 1)[1]) != number:
                    raise ValueError(f"The record must identify issue #{number}")
            except ValueError as exc:
                warnings.append(f"{entry}: {exc}")
            else:
                records[number] = record
        return records, warnings

    def _links(self, pull):
        try:
            return linked_issues(pull.get("body") or "", self.issue_repository)
        except ValueError:
            # An incomplete draft can still be inspected. The PR check reports an invalid declaration.
            return ()

    def _published(self):
        if self.published_manifest is None or not self.published_manifest.is_file():
            return {}, {}, None
        data = json.loads(self.published_manifest.read_text(encoding="utf-8"))
        if data.get("edition") != self.github.edition:
            return {}, {}, None

        def linked_entries(entries):
            issues = {}
            for entry in entries:
                url = (entry.get("issue") or entry.get("url")) if isinstance(entry, dict) else entry
                if isinstance(url, str):
                    for number in linked_issues(url, self.issue_repository):
                        issues[number] = entry
            return issues

        tag = data.get("tag")
        release_url = _https(data.get("release_url"))
        if release_url is None and isinstance(tag, str) and tag:
            release_url = f"https://github.com/{self.repository}/releases/tag/{quote(tag, safe='')}"
        return (linked_entries(data.get("included_issues", [])),
                linked_entries(data.get("deferred_issues", [])), release_url)

    def _milestone(self):
        base = f"repos/{self.issue_repository}"
        milestones = self._list(f"{base}/milestones", state="all")
        milestone = next((item for item in milestones if item["title"] == self.github.edition), None)
        if milestone is None:
            return {}
        issues = self._list(f"{base}/issues", state="all", milestone=milestone["number"])
        return {item["number"]: item for item in issues if "pull_request" not in item}

    def _present(self, commit, candidate):
        if not isinstance(commit, str) or not COMMIT.fullmatch(commit):
            return False
        try:
            require_ancestor(self.checkout, commit, candidate)
        except ValueError:
            return False
        return True

    def _plan(self, records, pulls, candidate, selected):
        known = self._milestone() if selected is None else {}
        published, deferred, release_url = self._published()
        by_issue = defaultdict(list)
        relevant_pulls = pulls if selected is None else [selected]
        for pull in relevant_pulls:
            for number in self._links(pull):
                by_issue[number].append(pull)
        numbers = set(known) | set(records) | set(by_issue)
        if selected is None:
            numbers.update(published.keys() | deferred.keys())
        result = []
        for number in sorted(numbers):
            issue = known.get(number)
            fallback = f"https://github.com/{self.issue_repository}/issues/{number}"
            if issue is None:
                try:
                    issue = self._read(f"repos/{self.issue_repository}/issues/{number}")
                except ValueError:
                    issue = {}
            record = records.get(number, {})
            issue_pulls = by_issue.get(number, [])
            evidence = deferred.get(number)
            reason = record.get("deferred_reason") or (evidence.get("reason") if isinstance(evidence, dict) else None)
            milestone = (issue.get("milestone") or {}).get("title")
            retargeted = bool(milestone and milestone != self.github.edition)
            if number in published:
                status = "published"
            elif number in deferred or reason or retargeted:
                status = "deferred"
            elif selected is not None:
                status = "under review"
            elif record or any(pull.get("merged_at") and self._present(pull.get("merge_commit_sha"), candidate)
                               for pull in issue_pulls):
                status = "integrated"
            elif any(pull.get("state") == "open" for pull in issue_pulls):
                status = "under review"
            else:
                status = "planned"
            result.append({
                "number": number, "title": issue.get("title") or f"Issue #{number}",
                "url": _https(issue.get("html_url")) or fallback, "state": status,
                "milestone": milestone, "summary": record.get("summary"),
                "reason": reason, "releaseUrl": release_url if status == "published" else None,
                "pulls": [self._pull_info(pull) for pull in issue_pulls],
            })
        return result

    def _pull_info(self, pull):
        return {"number": pull["number"], "title": pull["title"],
                "url": f"https://github.com/{self.repository}/pull/{pull['number']}",
                "reviewUrl": f"https://github.com/{self.repository}/pull/{pull['number']}/files",
                "state": "merged" if pull.get("merged_at") else pull["state"],
                "mergeSha": pull.get("merge_commit_sha") if pull.get("merged_at") else None}

    def _checks(self, candidate):
        try:
            checks = self._list(f"repos/{self.repository}/commits/{candidate}/check-runs", items="check_runs")
        except ValueError:
            return {"state": "unavailable", "items": []}
        result = [{"name": item["name"], "sha": item.get("head_sha"), "state": item["status"],
                   "url": _https(item.get("details_url")) or _https(item.get("html_url")),
                   "conclusion": item.get("conclusion"), "stale": item.get("head_sha") != candidate}
                  for item in checks]
        return {"state": "available" if result else "unavailable", "items": result}

    def _assessment(self, candidate, previous):
        if self.assessment is None or not self.assessment.is_file():
            return {"state": "unavailable", "message": "No assessment is configured for this revision."}, None
        data = json.loads(self.assessment.read_text(encoding="utf-8"))
        evidence_sha = data.get("candidate_sha")
        if evidence_sha != candidate or data.get("baseline_sha") != previous:
            return {"state": "stale", "sha": evidence_sha,
                    "message": "The assessment belongs to a different comparison or candidate."}, None
        if self.release_profile is not None and (
                digest(self.release_profile) != data.get("inputs", {}).get("release_profile_sha256")):
            return {"state": "stale", "sha": evidence_sha,
                    "message": "The assessment belongs to a different release profile."}, None
        result = {"state": "available", "sha": candidate, "gate": data.get("release_gate"),
                  "reasons": data.get("reasons", []), "contracts": []}
        comparison = data.get("technical", {}).get("compatibility")
        root = self.assessment.parent / "publication"
        if not comparison or not root.is_dir() or root.is_symlink():
            result["message"] = "No generated contract comparison is available."
            return result, None
        if fingerprint(root) != data.get("inputs", {}).get("publication_sha256"):
            result["message"] = "Generated files differ from the assessed publication."
            return result, None
        for key, status in (("new_contracts", "added"), ("changed_contracts", "changed"),
                            ("missing_contracts", "removed")):
            for path in comparison.get(key, []):
                target = root / path
                url = None
                if (status != "removed" and target.is_file()
                        and target.resolve().is_relative_to(root.resolve())):
                    params = urlencode({"sha": candidate, "base": previous, "path": path})
                    url = f"/api/release-preview/artifact?{params}"
                result["contracts"].append({"path": path, "state": status, "url": url})
        return result, root

    def artifact(self, sha, base, path):
        if not all(isinstance(value, str) and COMMIT.fullmatch(value) for value in (sha, base)):
            raise ValueError("Choose the full candidate and comparison SHAs")
        evidence, root = self._assessment(sha, base)
        if root is None or not any(item["path"] == path and item["url"] for item in evidence["contracts"]):
            raise ValueError("This contract is not available for the selected revision")
        file = (root / path).resolve()
        if not file.is_relative_to(root.resolve()) or not file.is_file():
            raise ValueError("The contract is unavailable")
        return {"sha": sha, "path": path, "content": file.read_text(encoding="utf-8")}

    def read(self, pr=None):
        verify_baseline(self.checkout, self.baseline, self.github.remote)
        branch = self.github.branch
        root = f"repos/{self.repository}"
        live = self._read(f"{root}/git/ref/heads/{quote(branch, safe='/')}")["object"]["sha"]
        integration = self._checkout_commit(live, f"refs/heads/{branch}")
        require_ancestor(self.checkout, self.baseline.commit, integration)
        pulls = self._list(f"{root}/pulls", state="all", base=branch)
        selected = None
        candidate = integration
        previous = self.baseline.commit
        comparison_label = self.baseline.tag
        if pr is not None:
            if not re.fullmatch(r"[1-9][0-9]*", str(pr)):
                raise ValueError("Choose a pull request number")
            selected = self._read(f"{root}/pulls/{pr}")
            if selected["base"]["ref"] != branch or selected["state"] != "open":
                raise ValueError(f"Choose an open pull request targeting {branch}")
            candidate = self._checkout_commit(selected["head"]["sha"], f"refs/pull/{pr}/head")
            previous = run_git(self.checkout, "merge-base", integration, candidate).decode().strip()
            require_ancestor(self.checkout, self.baseline.commit, previous)
            comparison_label = f"Merge base with {branch}"
        changes = []
        diff_warning = None
        if previous != candidate:
            try:
                with TemporaryDirectory(prefix="modeler-preview-") as directory:
                    scratch = Path(directory)
                    before = materialize_tree(self.checkout, previous, scratch / "baseline", root=self.baseline.path)
                    after = materialize_tree(self.checkout, candidate, scratch / "candidate", root=self.baseline.path)
                    changes = compare_inputs(before, after, {})
            except (ET.Error, OSError, ValueError) as exc:
                diff_warning = f"The semantic diff could not be built: {exc}"

        records, record_warnings = self._records(previous, candidate)
        plan = self._plan(records, pulls, candidate, selected)
        try:
            evidence, _ = self._assessment(candidate, previous)
        except (ValueError, OSError) as exc:
            evidence = {"state": "unavailable", "message": f"Unable to read assessment evidence: {exc}"}
        report = {
            "edition": self.github.edition, "branch": branch, "baseline": asdict(self.baseline),
            "integrationSha": integration,
            "comparison": {"sha": previous, "label": comparison_label,
                           "url": _commit_link(self.repository, previous)},
            "candidate": {"sha": candidate, "url": _commit_link(self.repository, candidate),
                          "pull": self._pull_info(selected) if selected else None},
            "pullRequests": [self._pull_info(pull) for pull in pulls if pull["state"] == "open"],
            "changes": changes, "diffWarning": diff_warning, "recordWarnings": record_warnings,
            "plan": plan, "checks": self._checks(candidate), "assessment": evidence,
        }
        if self.release_profile is not None:
            report["releaseProfile"] = profile(self.release_profile)["id"]
        report["draftNotes"] = self.draft_notes(previous, candidate, report) if self.draft_notes else None
        return report
