"""Verify and publish reviewed OTA 2.0 artifacts from a frozen Git candidate."""
import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from shutil import copyfile
from subprocess import PIPE, run
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

from .assessment import candidate_change_records, digest, human_decision
from .git_snapshot import repo_path, require_ancestor, run_git
from .model import json_bytes
from .publication import stage_output
from .quality import load_json
from .scope import profile

SPECIFICATIONS = "OpenTravel/opentravel-specifications"
BOARD_DECISION = f"https://github.com/{SPECIFICATIONS}/issues/4"
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
EDITION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")
NOTES = "RELEASE-NOTES.md"
EVIDENCE = "release-evidence.zip"
MANIFEST = "release-manifest.json"
CHECKSUMS = "SHA256SUMS"


def versioned(path, name):
    data = load_json(path)
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError(f"Expected a version 1 {name}")
    return data


def token_for(assessment, approval, notes, notes_provenance):
    hashes = {name: digest(path) for name, path in {
        "assessment": assessment, "approval": approval, "notes": notes, "notes_provenance": notes_provenance,
    }.items()}
    return "OpenTravel-Release-Evidence: sha256:" + sha256(json_bytes(hashes)).hexdigest()


def contract_tree(repository, commit, root):
    suffix = f":{root}" if root != "." else "^{tree}"
    revision = commit + suffix
    if run_git(repository, "cat-file", "-t", revision).strip() != b"tree":
        raise ValueError(f"The authored source is not a tree at {commit}: {root}")
    return run_git(repository, "rev-parse", "--verify", revision).decode().strip()


def repository_number(url, repository, kind):
    if not isinstance(url, str):
        raise ValueError(f"Expected a GitHub {kind} URL")
    match = re.fullmatch(r"https://github\.com/([^/]+/[^/]+)/" + kind + r"/([1-9][0-9]*)", url)
    if not match or match[1].casefold() != repository.casefold():
        raise ValueError(f"{url} is not a {kind} entry in {repository}")
    return int(match[2])


def release_issues(assessment, provenance, changes, repository):
    shipped, deferred = [], []
    for key in ("issues", "deferred_issues"):
        if not isinstance(provenance.get(key), list) or any(
                not isinstance(row, dict) for row in provenance[key]):
            raise ValueError(f"Expected {key} in the reviewed notes provenance")
    for row in provenance["issues"]:
        url = row.get("url")
        number = repository_number(url, repository, "issues")
        if url not in changes or changes[url].get("deferred_reason"):
            raise ValueError(f"Reviewed notes include a missing or deferred issue: {url}")
        prs, paths = row.get("prs"), row.get("paths")
        if not isinstance(prs, list) or not prs or not isinstance(paths, list) or not paths:
            raise ValueError(f"Reviewed notes need PR links and affected library paths for {url}")
        for pr in prs:
            repository_number(pr, repository, "pull")
        for path in paths:
            if repo_path(path).suffix != ".otm":
                raise ValueError(f"Expected a repository-relative library path for {url}: {path}")
        shipped.append({"url": url, "number": number, "prs": sorted(set(prs)), "paths": sorted(set(paths))})
    for row in provenance["deferred_issues"]:
        url, reason = row.get("url"), row.get("reason")
        number = repository_number(url, repository, "issues")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"Deferred issue needs a reason: {url}")
        if changes.get(url, {}).get("deferred_reason") != reason:
            raise ValueError(f"Deferred issue does not match the committed change record: {url}")
        deferred.append({"url": url, "number": number, "reason": reason})
    assessed = {item["issue"] for item in assessment["issues"]}
    included = {item["url"] for item in shipped}
    deferred_urls = {item["url"] for item in deferred}
    if (len(included) != len(shipped) or len(deferred_urls) != len(deferred)
            or included & deferred_urls or included != assessed or included | deferred_urls != set(changes)):
        raise ValueError("Reviewed notes, change records and assessed issues do not cover the same candidate")
    return sorted(shipped, key=lambda row: row["number"]), sorted(deferred, key=lambda row: row["number"])


def write_zip(destination, files):
    hashes = {}
    with ZipFile(destination, "w") as package:
        for name, path in sorted(files.items()):
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Expected a regular bundle input: {path}")
            info = ZipInfo(name)
            info.external_attr = 0o100644 << 16
            checksum = sha256()
            with package.open(info, "w", force_zip64=True) as target, path.open("rb") as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    target.write(block)
                    checksum.update(block)
            hashes[name] = checksum.hexdigest()
    return hashes


@dataclass(frozen=True)
class Promotion:
    repository: Path
    baseline: Path
    candidate: str
    target: str
    profile: Path
    assessment_dir: Path
    criteria: Path
    approval: Path
    notes: Path
    notes_provenance: Path
    promotion_pr: int
    mode: str = "synthetic"
    next_milestone: int | None = None


def prepare(settings, output):
    """Prepare the exact assessed bytes and audit evidence for GitHub."""
    baseline = versioned(settings.baseline, "baseline descriptor")
    assessment_path = settings.assessment_dir / "assessment.json"
    assessment = versioned(assessment_path, "assessment")
    approval = versioned(settings.approval, "human approval")
    notes = versioned(settings.notes_provenance, "release notes provenance")
    warnings = notes.get("warnings", [])
    if not isinstance(warnings, list) or any(not isinstance(message, str) for message in warnings):
        raise ValueError("Expected a list of warnings in the reviewed notes provenance")
    if warnings:
        raise ValueError("Reviewed release notes have unresolved warnings: " + "; ".join(warnings))
    criteria = versioned(settings.criteria, "acceptance snapshot")
    publication = settings.assessment_dir / "publication"
    repository = baseline["repository"]
    edition = profile(settings.profile)["id"]
    if not REPOSITORY.fullmatch(repository) or not EDITION.fullmatch(edition):
        raise ValueError("Expected a GitHub owner/repository and a file-safe edition identifier")
    canonical = repository.casefold() == SPECIFICATIONS.casefold()
    if (settings.mode not in {"synthetic", "production"}
            or canonical != (settings.mode == "production")):
        raise ValueError("Production targets the canonical specifications repository; use a separate synthetic repository")
    if type(settings.promotion_pr) is not int or settings.promotion_pr < 1:
        raise ValueError("The promotion pull request number must be positive")
    if settings.next_milestone is not None and (type(settings.next_milestone) is not int or settings.next_milestone < 1):
        raise ValueError("The next milestone number must be positive")
    if not isinstance(baseline.get("tag"), str) or not baseline["tag"]:
        raise ValueError("Expected the published baseline tag")
    baseline_ref = "refs/tags/" + baseline["tag"]
    run_git(settings.repository, "check-ref-format", baseline_ref)
    baseline_sha = baseline["commit"]
    try:
        tag_object = run_git(settings.repository, "show-ref", "--verify", "--hash", baseline_ref).decode().strip()
        resolved = run_git(settings.repository, "rev-parse", "--verify", tag_object + "^{commit}").decode().strip()
    except ValueError as exc:
        raise ValueError("The exact published baseline tag is missing or invalid") from exc
    if resolved != baseline_sha:
        raise ValueError("The baseline tag does not match its pinned commit")
    require_ancestor(settings.repository, baseline_sha, settings.candidate)
    require_ancestor(settings.repository, baseline_sha, settings.target)
    root = repo_path(baseline["path"]).as_posix()
    candidate_tree = contract_tree(settings.repository, settings.candidate, root)
    target_tree = contract_tree(settings.repository, settings.target, root)
    if candidate_tree != target_tree or run_git(settings.repository, "diff", "--name-only", settings.candidate,
                                               settings.target, "--", ".github/model-changes/"):
        raise ValueError("The promotion commit changes the approved source tree or issue records")

    inputs = assessment["inputs"]
    if (assessment["baseline_sha"] != baseline_sha or assessment["candidate_sha"] != settings.candidate
            or repo_path(inputs["model_path"]).as_posix() != root or inputs["edition"] != edition):
        raise ValueError("The assessment does not identify the selected baseline, candidate and edition")
    profile_hash = digest(settings.profile)
    if profile_hash != inputs["release_profile_sha256"] or profile_hash != notes["profile_sha256"]:
        raise ValueError("The release profile differs from the assessed or reviewed profile")
    if (notes["edition"] != edition or notes["candidate_sha"] != settings.candidate
            or notes["baseline_sha"] != baseline_sha or notes["scope"] not in {"full", "incremental"}
            or notes["notes_sha256"] != digest(settings.notes)):
        raise ValueError("The reviewed Markdown does not match the candidate or notes provenance")
    if (criteria["baseline_sha"] != baseline_sha or criteria["candidate_sha"] != settings.candidate
            or digest(settings.criteria) != inputs["acceptance_sha256"]):
        raise ValueError("The acceptance snapshot differs from the assessed inputs")
    reviewer = approval.get("reviewer")
    if not isinstance(reviewer, str) or not LOGIN.fullmatch(reviewer):
        raise ValueError("The approval must name the authorized GitHub reviewer")
    decision = human_decision(assessment_path, approval, publication, settings.candidate)
    if decision["release_gate"] != "PASS":
        raise ValueError("Release quality held: " + "; ".join(decision["reasons"]))
    diff = settings.assessment_dir / "model-diff.json"
    if digest(diff) != inputs["model_diff_sha256"]:
        raise ValueError("The model diff differs from the assessed evidence")
    changes = candidate_change_records(settings.repository, baseline_sha, settings.candidate)
    evidence_paths = {check["artifact"] for issue in assessment["issues"] for scenario in issue.get("scenarios", ())
                      for check in scenario.get("checks", ()) if check.get("source") == "candidate"}
    evidence_paths.update(path for record in changes.values() for path in record.get("evidence", ()))
    if evidence_paths:
        evidence = sorted({repo_path(value).as_posix() for value in evidence_paths})
        if "." in evidence or run_git(settings.repository, "diff", "--name-only", settings.candidate,
                                     settings.target, "--", *evidence):
            raise ValueError("The promotion commit changes the candidate's reviewed acceptance evidence")
    shipped, deferred = release_issues(assessment, notes, changes, repository)
    if deferred and not settings.next_milestone:
        raise ValueError("Choose the next GitHub milestone for deferred issues")

    tag = "OTA2.0-" + edition
    run_git(settings.repository, "check-ref-format", "refs/tags/" + tag)
    url = f"https://github.com/{repository}/releases/tag/{tag}"
    token = token_for(assessment_path, settings.approval, settings.notes, settings.notes_provenance)
    bundle = f"OpenTravel-OTA2.0-{edition}.zip"
    evidence_files = {"assessment.json": assessment_path, "model-diff.json": diff,
                      "acceptance.json": settings.criteria, "approval.json": settings.approval,
                      "baseline.json": settings.baseline, "profile.json": settings.profile,
                      "notes-provenance.json": settings.notes_provenance}
    evidence_hashes = {name: digest(path) for name, path in sorted(evidence_files.items())}
    with stage_output(output) as stage:
        copyfile(settings.notes, stage / NOTES)
        publication_files = {path.relative_to(publication).as_posix(): path for path in publication.rglob("*")
                             if path.is_file()}
        files = write_zip(stage / bundle, publication_files)
        if sha256(json_bytes(files)).hexdigest() != inputs["publication_sha256"]:
            raise ValueError("The archived publication differs from the assessed bytes")
        if (write_zip(stage / EVIDENCE, evidence_files) != evidence_hashes
                or digest(stage / NOTES) != notes["notes_sha256"]):
            raise ValueError("Reviewed evidence changed while preparing the release bundle")
        assets = {name: digest(stage / name) for name in (bundle, EVIDENCE, NOTES)}
        manifest = {"version": 1, "edition": edition, "scope": notes["scope"], "tag": tag,
                    "url": url, "repository": repository, "mode": settings.mode,
                    "board_approval": BOARD_DECISION if canonical else None,
                    "baseline": baseline, "candidate_sha": settings.candidate, "source_sha": settings.target,
                    "source_tree": candidate_tree, "source_path": root, "assessment_inputs": inputs,
                    "promotion_pr": settings.promotion_pr, "reviewer": reviewer, "approval_token": token,
                    "included_issues": shipped, "deferred_issues": deferred,
                    "next_milestone": settings.next_milestone,
                    "evidence": evidence_hashes, "files": assets}
        (stage / MANIFEST).write_bytes(json_bytes(manifest))
        sums = {**assets, MANIFEST: digest(stage / MANIFEST)}
        (stage / CHECKSUMS).write_bytes(checksum_bytes(sums))
    return manifest


class GitHubError(RuntimeError):
    pass


class GitHub:
    """Invoke authenticated GitHub CLI for repository and release operations."""

    def command(self, *args, payload=None):
        result = run(["gh", *args], input=json.dumps(payload) if payload is not None else None,
                     capture_output=True, text=True)
        if result.returncode:
            raise GitHubError(result.stderr.strip() or "GitHub CLI operation failed")
        return result.stdout

    def api(self, path, *, method="GET", payload=None, paginate=False, missing=False):
        flags = ["--paginate", "--slurp"] if paginate else []
        if payload is not None:
            flags += ["--input", "-"]
        try:
            result = self.command("api", "--hostname", "github.com", "--method", method, *flags, path, payload=payload)
        except GitHubError as exc:
            if missing and re.search(r"\bHTTP 404\b", str(exc)):
                return None
            raise
        data = json.loads(result) if result.strip() else None
        return [row for page in data for row in page] if paginate else data

    def upload(self, repository, tag, path):
        self.command("release", "upload", tag, str(path), "--repo", f"github.com/{repository}")

    def asset_digest(self, path):
        with TemporaryDirectory(prefix="modeler-verify-asset-") as scratch:
            file = Path(scratch) / "asset"
            with file.open("wb") as output:
                result = run(["gh", "api", "--hostname", "github.com", path, "-H",
                              "Accept: application/octet-stream"], stdout=output, stderr=PIPE)
            if result.returncode:
                raise GitHubError(result.stderr.decode("utf-8", errors="replace").strip())
            return "sha256:" + digest(file)


def verified_promotion(github, manifest, manager):
    repository = manifest["repository"]
    endpoint = f"repos/{repository}"
    actor = github.api("user")["login"]
    if not LOGIN.fullmatch(manager) or actor.casefold() != manager.casefold():
        raise ValueError("Sign in as the named release manager before publishing")
    if github.api(endpoint).get("permissions", {}).get("push") is not True:
        raise ValueError("The signed-in release manager needs write access to the release repository")
    if manifest["mode"] == "production":
        decision = github.api(f"repos/{SPECIFICATIONS}/issues/4")
        if decision.get("state") != "closed" or decision.get("state_reason") != "completed":
            raise ValueError("The canonical source publication and license decision is awaiting Board completion")
    pr_path = f"{endpoint}/pulls/{manifest['promotion_pr']}"
    pr = github.api(pr_path)
    if (pr["merged"] is not True or pr["base"]["ref"] != "main"
            or pr["head"]["ref"] != f"next/{manifest['edition']}"
            or pr["head"]["sha"] != manifest["candidate_sha"] or pr["merge_commit_sha"] != manifest["source_sha"]
            or pr["base"]["repo"]["full_name"].casefold() != repository.casefold()
            or not pr["head"].get("repo")
            or pr["head"]["repo"]["full_name"].casefold() != repository.casefold()):
        raise ValueError("The merged promotion PR does not match the frozen candidate and tagged source")
    expected = manifest["reviewer"].casefold()
    if expected == pr["user"]["login"].casefold():
        raise ValueError("The promotion requires independent review")
    reviews = github.api(pr_path + "/reviews?per_page=100", paginate=True)
    matching = [item for item in reviews if (item.get("user") or {}).get("login", "").casefold() == expected
                and item.get("state") in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}]
    latest = max(matching, key=lambda item: item["id"], default={})
    if (latest.get("state") != "APPROVED" or latest.get("commit_id") != manifest["candidate_sha"]
            or latest.get("author_association") not in {"OWNER", "MEMBER", "COLLABORATOR"}
            or manifest["approval_token"] not in (latest.get("body") or "").splitlines()):
        raise ValueError("The independent promotion approval must bind the candidate and reviewed evidence")
    main = github.api(f"{endpoint}/branches/main")
    if manifest["mode"] == "production" and main.get("protected") is not True:
        raise ValueError("Protect main with the approved review and validation rules before production publication")
    tip = main["commit"]["sha"]
    relation = github.api(f"{endpoint}/compare/{manifest['source_sha']}...{tip}")
    if relation.get("merge_base_commit", {}).get("sha") != manifest["source_sha"]:
        raise ValueError("The exact promotion commit is absent from main")
    return endpoint, actor


def tag_commit(github, endpoint, tag):
    ref = github.api(f"{endpoint}/git/ref/tags/{tag}", missing=True)
    obj = ref.get("object") if ref else None
    for _ in range(8):
        if not obj:
            return None
        if obj["type"] == "commit":
            return obj["sha"]
        if obj["type"] != "tag":
            break
        obj = github.api(f"{endpoint}/git/tags/{obj['sha']}")["object"]
    raise ValueError(f"Release tag {tag} does not resolve to a commit")


def checksum_bytes(sums):
    return "".join(f"{value}  {name}\n" for name, value in sorted(sums.items())).encode("utf-8")


def verified_bundle_files(bundle, manifest):
    """Freeze the expected SHA-256 and size of each approved release attachment."""
    assets = manifest["files"]
    if set(assets) != {f"OpenTravel-OTA2.0-{manifest['edition']}.zip", EVIDENCE, NOTES}:
        raise ValueError("The approved manifest does not name the expected release files")
    sums = {**assets, MANIFEST: sha256(json_bytes(manifest)).hexdigest()}
    expected = {**sums, CHECKSUMS: sha256(checksum_bytes(sums)).hexdigest()}
    if {path.name for path in bundle.iterdir()} != expected.keys():
        raise ValueError("The staged release has missing or unexpected local files")
    verified = {}
    for name, checksum in expected.items():
        path = bundle / name
        if path.is_symlink() or not path.is_file() or digest(path) != checksum:
            raise ValueError(f"The staged file differs from the approved release manifest: {name}")
        verified[name] = (checksum, path.stat().st_size)
    return verified


def release_assets(github, endpoint, release, expected):
    assets_path = f"{endpoint}/releases/{release['id']}/assets?per_page=100"
    remote = github.api(assets_path, paginate=True)
    names = {item["name"] for item in remote}
    if len(names) != len(remote) or names - expected.keys():
        raise ValueError("The draft has duplicate or unexpected assets")
    for asset in remote:
        checksum, size = expected[asset["name"]]
        if asset.get("state") == "starter" and release["draft"] and asset.get("size") == 0:
            github.api(f"{endpoint}/releases/assets/{asset['id']}", method="DELETE")
            names.remove(asset["name"])
            continue
        if asset.get("state") != "uploaded" or asset.get("size") != size:
            raise ValueError(f"The remote asset has different or unverifiable bytes: {asset['name']}")
        remote_digest = asset.get("digest") or github.asset_digest(f"{endpoint}/releases/assets/{asset['id']}")
        if remote_digest != "sha256:" + checksum:
            raise ValueError(f"The remote asset has different or unverifiable bytes: {asset['name']}")
    return sorted(expected.keys() - names)


def validate_issue_targets(github, endpoint, manifest, published):
    for item in manifest["included_issues"] + manifest["deferred_issues"]:
        current = github.api(f"{endpoint}/issues/{item['number']}")
        if "pull_request" in current or (not published and current.get("state") != "open"):
            raise ValueError(f"Expected an open specifications issue: {item['url']}")
    if manifest["deferred_issues"]:
        milestone = github.api(f"{endpoint}/milestones/{manifest['next_milestone']}")
        if milestone.get("state") != "open":
            raise ValueError("The new milestone for deferred issues must be open")


def update_issue(github, endpoint, actor, issue, manifest, shipped):
    number = issue["number"]
    issue_path = f"{endpoint}/issues/{number}"
    current = github.api(issue_path)
    marker = f"<!-- ota-edition:{manifest['tag']}:{manifest['source_sha']} -->"
    notes_url = (f"https://github.com/{manifest['repository']}/releases/download/"
                 f"{manifest['tag']}/{NOTES}")
    if shipped:
        message = f"Published in [{manifest['edition']}]({manifest['url']}). [Release notes]({notes_url})"
        status = {"state": "closed", "state_reason": "completed"}
        needs_change = current.get("state") != "closed" or current.get("state_reason") != "completed"
    else:
        message = (f"Deferred from [{manifest['edition']}]({manifest['url']}) and retargeted to milestone "
                   f"{manifest['next_milestone']}.\n\n{issue['reason']}")
        status = {"state": "open", "milestone": manifest["next_milestone"]}
        needs_change = (current.get("state") != "open"
                        or (current.get("milestone") or {}).get("number") != manifest["next_milestone"])
    comments = github.api(issue_path + "/comments?per_page=100", paginate=True)
    if not any((comment.get("user") or {}).get("login", "").casefold() == actor.casefold()
               and marker in (comment.get("body") or "").splitlines() for comment in comments):
        github.api(issue_path + "/comments", method="POST", payload={"body": f"{message}\n\n{marker}"})
    if needs_change:
        github.api(issue_path, method="PATCH", payload=status)


def publish_bundle(github, bundle, manifest, manager):
    """Publish a just-verified bundle, resuming only a matching draft or release."""
    expected = verified_bundle_files(bundle, manifest)
    endpoint, actor = verified_promotion(github, manifest, manager)
    tag, target = manifest["tag"], manifest["source_sha"]
    existing_tag = tag_commit(github, endpoint, tag)
    if existing_tag not in (None, target):
        raise ValueError("The release tag already points to a different commit")
    matching = [item for item in github.api(f"{endpoint}/releases?per_page=100", paginate=True)
                if item["tag_name"] == tag]
    if len(matching) > 1:
        raise ValueError("More than one release uses this edition tag")
    title = f"OpenTravel OTA 2.0 {manifest['edition']}"
    link = f"https://github.com/{manifest['repository']}/releases/download/{tag}"
    body = f"[Reviewed release notes]({link}/{NOTES}) · [Release manifest]({link}/{MANIFEST})"
    release = matching[0] if matching else None
    if release and (release["name"] != title or release["body"] != body or release.get("prerelease")
                    or (existing_tag is None and release.get("target_commitish") != target)):
        raise ValueError("The existing release does not match the approved edition")
    if release and not release["draft"] and existing_tag != target:
        raise ValueError("The published release has no verified tag")
    validate_issue_targets(github, endpoint, manifest, published=bool(release and not release["draft"]))
    if release is None:
        release = github.api(f"{endpoint}/releases", method="POST",
                             payload={"tag_name": tag, "target_commitish": target, "name": title,
                                      "body": body, "draft": True, "prerelease": False})
    missing = release_assets(github, endpoint, release, expected)
    if missing and not release["draft"]:
        raise ValueError("The published release is missing approved assets")
    for name in missing:
        path = bundle / name
        if path.is_symlink() or digest(path) != expected[name][0]:
            raise ValueError(f"The staged file changed after release verification: {name}")
        github.upload(manifest["repository"], tag, path)
    if release_assets(github, endpoint, release, expected):
        raise ValueError("The release is missing verified assets after upload")
    if release["draft"]:
        verified_promotion(github, manifest, manager)
    if existing_tag is None:
        github.api(f"{endpoint}/git/refs", method="POST", payload={"ref": f"refs/tags/{tag}", "sha": target})
    if tag_commit(github, endpoint, tag) != target:
        raise ValueError("The edition tag does not reference the approved promotion commit")
    if release["draft"]:
        release = github.api(f"{endpoint}/releases/{release['id']}", method="PATCH", payload={"draft": False})
    if release.get("draft") is not False or release["tag_name"] != tag:
        raise ValueError("GitHub has not confirmed publication of the approved release")
    for issue in manifest["included_issues"]:
        update_issue(github, endpoint, actor, issue, manifest, shipped=True)
    for issue in manifest["deferred_issues"]:
        update_issue(github, endpoint, actor, issue, manifest, shipped=False)
    return {"edition": manifest["edition"], "tag": tag, "source_sha": target,
            "release": release["html_url"], "shipped": len(manifest["included_issues"]),
            "deferred": len(manifest["deferred_issues"])}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    token = commands.add_parser("review-token", help="Print the evidence line to include in the GitHub approval")
    for name in ("--assessment", "--approval", "--notes", "--notes-provenance"):
        token.add_argument(name, required=True, type=Path)
    for command in ("prepare", "publish"):
        action = commands.add_parser(command)
        for name in ("--repository", "--baseline", "--profile", "--assessment-dir", "--criteria", "--approval",
                     "--notes", "--notes-provenance"):
            action.add_argument(name, required=True, type=Path)
        action.add_argument("--candidate", required=True)
        action.add_argument("--target", required=True)
        action.add_argument("--promotion-pr", required=True, type=int)
        action.add_argument("--mode", choices=("synthetic", "production"), default="synthetic")
        action.add_argument("--next-milestone", type=int)
        if command == "prepare":
            action.add_argument("--output", required=True, type=Path)
        else:
            action.add_argument("--confirm-edition", required=True)
            action.add_argument("--release-manager", required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "review-token":
            print(token_for(args.assessment, args.approval, args.notes, args.notes_provenance))
            return 0
        options = {key: getattr(args, key) for key in Promotion.__dataclass_fields__}
        settings = Promotion(**options)
        if args.command == "prepare":
            result = prepare(settings, args.output)
        else:
            if profile(settings.profile)["id"] != args.confirm_edition:
                raise ValueError("Confirm the exact edition before making GitHub writes")
            with TemporaryDirectory(prefix="modeler-promotion-") as scratch:
                bundle = Path(scratch) / "release"
                manifest = prepare(settings, bundle)
                result = publish_bundle(GitHub(), bundle, manifest, args.release_manager)
        sys.stdout.buffer.write(json_bytes(result))
        return 0
    except (GitHubError, KeyError, OSError, ValueError, TypeError) as exc:
        print(f"Modeler promotion: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
