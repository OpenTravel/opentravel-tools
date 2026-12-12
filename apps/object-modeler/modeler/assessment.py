"""Build and review candidate-bound OpenTravel release evidence."""
import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import sys
from tempfile import TemporaryDirectory

from lxml import etree as ET

from .editorial import overview_source
from .git_snapshot import COMMIT, materialize_tree, require_ancestor, run_git, tracked_blob
from .model import SCHEMAS, TOOL, Workspace, json_bytes, validate
from .publication import stage_output
from .quality import inspect, load_json
from .release import DEFAULT_COMPILER, build_release, compare_publications, compiler_jars
from .review import compare_inputs
from .scope import dependency_closure, profile

ISSUE = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/issues/[1-9][0-9]*")


def digest(path):
    with path.open("rb") as stream:
        value = sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
        return value.hexdigest()


def fingerprint(root, suffixes=()):
    if not root.is_dir():
        raise ValueError(f"Missing evidence directory: {root}")
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Evidence directories must not contain symlinks: {path.relative_to(root)}")
        if path.is_file() and (not suffixes or path.suffix in suffixes):
            files[path.relative_to(root).as_posix()] = digest(path)
    return sha256(json_bytes(files)).hexdigest()


def candidate_change_records(repository, baseline, candidate):
    changed = run_git(repository, "diff", "--name-only", "--no-renames", "--diff-filter=AM",
                  "-z", baseline, candidate, "--", ".github/model-changes/")
    issues = {}
    for entry in changed.rstrip(b"\0").split(b"\0") if changed else ():
        path = entry.decode("utf-8")
        if not re.fullmatch(r"\.github/model-changes/[1-9][0-9]*\.json", path):
            continue
        record = json.loads(tracked_blob(repository, candidate, path))
        issue = record.get("issue") if isinstance(record, dict) else None
        if not isinstance(issue, str) or not ISSUE.fullmatch(issue):
            raise ValueError(f"Invalid source issue in {path}")
        if issue in issues:
            raise ValueError(f"Multiple candidate records refer to {issue}")
        issues[issue] = record
    return issues


def candidate_issues(repository, baseline, candidate):
    records = candidate_change_records(repository, baseline, candidate)
    return {issue for issue, record in records.items() if not record.get("deferred_reason")}


def scenario_check(publication, check, candidate_fixture=None):
    if not isinstance(check, dict) or not {"artifact", "pointer", "equals"} <= check.keys():
        raise ValueError("A scenario check needs an artifact, JSON pointer and expected value")
    location = check["pointer"]
    if (not isinstance(location, str) or location and not location.startswith("/")
            or re.search(r"~(?![01])", location)):
        raise ValueError("A scenario check needs a valid JSON pointer")
    name = PurePosixPath(check["artifact"])
    if name.is_absolute() or ".." in name.parts or name.suffix != ".json":
        raise ValueError("A scenario check must refer to a publication-relative JSON artifact")
    expected = check["equals"]
    source = check.get("source", "publication")
    if source not in {"candidate", "publication"}:
        raise ValueError("A scenario fixture source must be candidate or publication")
    output = {"source": source, "artifact": name.as_posix(), "pointer": location, "expected": expected}
    if source == "candidate":
        try:
            if candidate_fixture is None:
                raise ValueError("Candidate fixture lookup was unavailable")
            document = candidate_fixture(name.as_posix())
        except (OSError, ValueError) as exc:
            return {**output, "status": "unverified", "finding": str(exc)}
        return check_value(document, output)
    if publication is None:
        return {**output, "status": "unverified", "finding": "Publication generation was unavailable"}
    path = (publication / name).resolve()
    if not path.is_relative_to(publication.resolve()):
        raise ValueError("Scenario artifact leaves the publication")
    try:
        document = load_json(path)
    except (OSError, ValueError) as exc:
        return {**output, "status": "unverified", "finding": str(exc).replace(str(publication) + "/", "")}
    return check_value(document, output)


def check_value(document, output):
    try:
        actual = document
        for part in output["pointer"].split("/")[1:]:
            key = part.replace("~1", "/").replace("~0", "~")
            if isinstance(actual, list) and re.fullmatch(r"0|[1-9][0-9]*", key):
                actual = actual[int(key)]
            elif isinstance(actual, dict):
                actual = actual[key]
            else:
                raise KeyError(key)
    except (KeyError, IndexError):
        return {**output, "status": "unmet", "finding": "Expected location was absent"}
    same = json.dumps(actual, sort_keys=True) == json.dumps(output["expected"], sort_keys=True)
    return {**output, "status": "met" if same else "unmet", "actual": actual}


def assess_issues(publication, issues, required, candidate_fixture=None):
    if not isinstance(issues, list):
        raise ValueError("The acceptance snapshot needs an issues list")
    found = {}
    for record in issues:
        issue = record.get("issue") if isinstance(record, dict) else None
        if not isinstance(issue, str) or issue not in required or issue in found:
            raise ValueError(f"Unexpected or duplicate issue in acceptance snapshot: {issue}")
        scenarios = record.get("scenarios", [])
        if not isinstance(scenarios, list):
            raise ValueError(f"Expected acceptance scenarios for {issue}")
        found[issue] = []
        ids = set()
        for scenario in scenarios:
            identity = scenario.get("id") if isinstance(scenario, dict) else None
            if not isinstance(identity, str) or not identity.strip() or identity in ids:
                raise ValueError(f"Missing or duplicate scenario ID for {issue}")
            expectation = scenario.get("expectation")
            checks = scenario.get("checks", [])
            if not isinstance(expectation, str) or not expectation.strip() or not isinstance(checks, list):
                raise ValueError(f"Scenario {identity} needs an expectation and a list of evidence checks")
            ids.add(identity)
            results = [scenario_check(publication, check, candidate_fixture) for check in checks]
            statuses = {result["status"] for result in results}
            status = "unmet" if "unmet" in statuses else "met" if statuses == {"met"} else "unverified"
            found[issue].append({"id": identity, "expectation": expectation, "status": status, "checks": results})
    return [{"issue": issue, "scenarios": found.get(issue, [])} for issue in sorted(required)]


def technical_findings(technical):
    reasons = []
    if not technical["authored"]["checked"] or technical["authored"]["errors"]:
        reasons.append("Authored library validation is incomplete or failed")
    if technical["dependencies"]:
        reasons.append("Authored library dependencies could not be resolved")
    if technical.get("unlinked_model_changes"):
        reasons.append("Authored model changes have no linked specifications issue")
    if technical["generation_error"] or not technical["publication"] or technical["publication"]["errors"]:
        reasons.append("Publication generation or validation failed")
    if technical["compatibility"] is None:
        reasons.append("The baseline publication comparison is unavailable")
    return reasons


def build_assessment(repository, model_path, baseline_sha, candidate_sha, profile_path,
                     compiler_lib, schemas, reference, criteria_path, output):
    """Assess the exact Git candidate and write an evidence directory."""
    repository = Path(repository).resolve()
    require_ancestor(repository, baseline_sha, candidate_sha)
    modeler_sha = run_git(TOOL, "rev-parse", "HEAD").decode().strip()
    settings = profile(profile_path)
    criteria = load_json(Path(criteria_path))
    if (not isinstance(criteria, dict) or criteria.get("version") != 1
            or criteria.get("baseline_sha") != baseline_sha or criteria.get("candidate_sha") != candidate_sha):
        raise ValueError("Acceptance criteria must identify the same baseline and candidate commits")
    required_issues = candidate_issues(repository, baseline_sha, candidate_sha)
    modeler_files = {"modeler": fingerprint(TOOL / "modeler", {".py", ".json", ".java"}),
                     "metadata": digest(TOOL / "pyproject.toml")}
    if not Path(schemas).is_dir():
        raise ValueError("Choose the pinned LibraryModel schema directory")
    inputs = {"modeler_sha": modeler_sha, "modeler_files": modeler_files, "model_path": model_path,
              "compiler_jars": {p.name: digest(p) for p in compiler_jars(compiler_lib)},
              "library_schemas_sha256": fingerprint(Path(schemas)),
              "release_profile_sha256": digest(Path(profile_path)), "edition": settings["id"],
              "acceptance_sha256": digest(Path(criteria_path)),
              "baseline_publication_sha256": fingerprint(Path(reference)) if reference else None}
    with stage_output(output) as stage, TemporaryDirectory(prefix="modeler-assess-") as scratch:
        root = Path(scratch)
        before = materialize_tree(repository, baseline_sha, root / "baseline", root=model_path)
        after = materialize_tree(repository, candidate_sha, root / "candidate", root=model_path)
        workspace = Workspace(after, root / "work", schemas)
        authored = {"checked": 0, "errors": []}
        for path in sorted(workspace.library_paths(after)):
            authored["checked"] += 1
            try:
                validate(workspace.read(path, baseline=True), workspace.schemas)
            except (ET.Error, ValueError, OSError) as exc:
                authored["errors"].append({"library": path, "message": str(exc)})
        technical = {"authored": authored, "dependencies": [], "generation_error": None,
                     "publication": None, "compatibility": None}
        publication = None
        if authored["checked"] and not authored["errors"]:
            available = workspace.library_paths(after)
            missing = [(path, "Missing profile library") for path in settings["libraries"] if path not in available]
            libraries = []
            if not missing:
                libraries, missing = dependency_closure(workspace, settings["libraries"])
            technical["dependencies"] = [{"library": path, "reference": target} for path, target in missing]
            model_diff = stage / "model-diff.json"
            changes = compare_inputs(before, after, {})
            model_diff.write_bytes(json_bytes(changes))
            technical["unlinked_model_changes"] = not required_issues and bool(changes)
            inputs["model_diff_sha256"] = digest(model_diff)
            if not missing:
                try:
                    publication = stage / "publication"
                    build_release(workspace, publication, settings["id"], settings["libraries"], libraries,
                                  compiler_lib, compiler_options=settings.get("compiler_options", {}),
                                  overview=overview_source(profile_path, settings),
                                  explicit_occurrence_limits=settings.get("explicit_occurrence_limits", ()))
                    technical["publication"] = inspect(publication, independent_xml=True)
                    if reference:
                        comparison = compare_publications(reference, publication)
                        if comparison["reference_contracts"] and comparison["rebuilt_contracts"]:
                            technical["compatibility"] = comparison
                    inputs["publication_sha256"] = fingerprint(publication)
                except (ET.Error, OSError, ValueError) as exc:
                    technical["generation_error"] = str(exc).replace(str(root) + "/", "").replace(str(stage) + "/", "")
                    publication = None
        def candidate_fixture(path):
            return json.loads(tracked_blob(repository, candidate_sha, path))

        issues = assess_issues(publication, criteria.get("issues"), required_issues, candidate_fixture)
        scenario_reasons = []
        for item in issues:
            if not item["scenarios"]:
                scenario_reasons.append(f"Missing acceptance criteria for {item['issue']}")
            for scenario in item["scenarios"]:
                if scenario["status"] != "met":
                    scenario_reasons.append(f"{item['issue']} scenario {scenario['id']} is {scenario['status']}")
        report = {"version": 1, "baseline_sha": baseline_sha, "candidate_sha": candidate_sha,
                  "inputs": inputs, "technical": technical, "issues": issues,
                  "release_gate": "HOLD",
                  "reasons": [*technical_findings(technical), *scenario_reasons,
                              "Human release approval is pending"]}
        (stage / "assessment.json").write_bytes(json_bytes(report))
    return report


def human_decision(report_path, approval, publication, expected_candidate):
    """Verify that a separately recorded decision covers the pinned evidence."""
    report_bytes = Path(report_path).read_bytes()
    report = json.loads(report_bytes)
    report_digest = sha256(report_bytes).hexdigest()
    if not isinstance(report, dict) or report.get("version") != 1:
        raise ValueError("Expected a version 1 candidate assessment")
    if not isinstance(expected_candidate, str) or not COMMIT.fullmatch(expected_candidate):
        raise ValueError("Choose the full SHA of the candidate under review")
    reasons = technical_findings(report["technical"])
    if report["candidate_sha"] != expected_candidate:
        reasons.append("Evidence belongs to a different candidate commit")
    matching_approval = (isinstance(approval, dict) and approval.get("version") == 1
                         and approval.get("assessment_sha256") == report_digest)
    if not matching_approval:
        reasons.append("Human approval is missing or belongs to different evidence")
        return {"release_gate": "HOLD", "candidate_sha": report["candidate_sha"],
                "assessment_sha256": report_digest, "reasons": reasons}
    review = approval.get("reviewer")
    if not isinstance(review, str) or not review.strip() or approval.get("approved") is not True:
        reasons.append("The overall human release sign-off is missing")
    dispositions = approval.get("issues", {})
    if not isinstance(dispositions, dict):
        raise ValueError("Human approval issues must be keyed by GitHub issue URL")
    for item in report["issues"]:
        disposition = dispositions.get(item["issue"], {})
        if not item["scenarios"]:
            reasons.append(f"Missing acceptance criteria for {item['issue']}")
        for scenario in item["scenarios"]:
            signoff = disposition.get(scenario["id"], {}) if isinstance(disposition, dict) else {}
            if (scenario["status"] == "unmet" or not isinstance(signoff, dict)
                    or signoff.get("status") != "met" or not isinstance(signoff.get("evidence"), str)
                    or not signoff["evidence"].strip()):
                reasons.append(f"{item['issue']} scenario {scenario['id']} is unresolved")
    if not Path(publication).is_dir() or report["inputs"].get("publication_sha256") != fingerprint(Path(publication)):
        reasons.append("Publication bytes do not match the reviewed evidence")
    elif not reasons:
        criteria = approval.get("publication_review", {})
        if not isinstance(criteria, dict):
            raise ValueError("Expected publication review ratings as a JSON object")
        quality = inspect(publication, review=criteria, independent_xml=True)
        if quality["release_gate"] != "PASS":
            reasons.append("Existing Modeler publication quality gate did not pass")
    return {"release_gate": "HOLD" if reasons else "PASS", "candidate_sha": report["candidate_sha"],
            "assessment_sha256": report_digest, "reasons": reasons}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="Write evidence for a pinned candidate")
    for name in ("--repository", "--profile", "--criteria", "--output"):
        build.add_argument(name, required=True, type=Path)
    build.add_argument("--baseline", required=True)
    build.add_argument("--candidate", required=True)
    build.add_argument("--model-path", default=".")
    build.add_argument("--compiler-lib", type=Path, default=DEFAULT_COMPILER)
    build.add_argument("--model-schemas", type=Path, default=SCHEMAS)
    build.add_argument("--reference-publication", type=Path)
    review = commands.add_parser("review", help="Review an assessment without editing it")
    review.add_argument("--candidate", required=True)
    for name in ("--assessment", "--approval", "--publication"):
        review.add_argument(name, required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            report = build_assessment(args.repository, args.model_path, args.baseline, args.candidate,
                                      args.profile, args.compiler_lib, args.model_schemas,
                                      args.reference_publication, args.criteria, args.output)
            failed = bool(technical_findings(report["technical"]) or any(
                scenario["status"] == "unmet" for item in report["issues"] for scenario in item["scenarios"]))
        else:
            report = human_decision(args.assessment, load_json(args.approval), args.publication, args.candidate)
            failed = report["release_gate"] != "PASS"
        sys.stdout.buffer.write(json_bytes(report))
        return int(failed)
    except (ET.Error, KeyError, OSError, ValueError, TypeError) as exc:
        print(f"Modeler assessment: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
