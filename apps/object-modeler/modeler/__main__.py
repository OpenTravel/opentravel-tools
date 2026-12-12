"""OpenTravel Object Modeler command line."""
import argparse
from pathlib import Path
import sys

from lxml import etree as ET

from .compile import compile_preview
from .editorial import overview_source
from .github_source import SourceBaseline, verify_baseline
from .model import SCHEMAS, SOURCE, TOOL, Workspace, json_bytes, validate
from .publication import compatibility_export
from .quality import inspect, load_json
from .review import compare_inputs, patch, stage_project, prepare_pr
from .server import serve
from .release import DEFAULT_COMPILER, build_release, compare_publications
from .scope import profile


def emit(data, output=None):
    content = json_bytes(data)
    if output:
        Path(output).write_bytes(content)
    else:
        sys.stdout.buffer.write(content)


def main():
    parser = argparse.ArgumentParser(prog="python -m modeler", description=__doc__)
    parser.add_argument("--source", default=SOURCE, type=Path)
    parser.add_argument("--work", default=TOOL / "work" / "default", type=Path)
    parser.add_argument("--model-schemas", default=SCHEMAS, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    web = commands.add_parser("serve", help="Open the editor on localhost")
    web.add_argument("--port", default=8765, type=int)
    web.add_argument("--reference", type=Path, help="Use an existing publication for compatibility export")
    web.add_argument("--profile", type=Path, help="Offer a named publication profile in the editor")
    web.add_argument("--compiler-lib", type=Path, default=DEFAULT_COMPILER)
    web.add_argument("--exports", type=Path, default=TOOL / "exports")
    web.add_argument("--github-checkout", type=Path, help="Local clone of the canonical GitHub source")
    web.add_argument("--github-baseline", type=Path, help="Published source baseline descriptor")
    web.add_argument("--github-edition", help="Edition under preparation on GitHub")
    web.add_argument("--github-remote", default="origin", help="Canonical GitHub remote in that clone")
    web.add_argument("--github-assessment", type=Path, help="Candidate assessment.json for release preview")
    web.add_argument("--github-release-manifest", type=Path, help="Published edition manifest for release preview")
    web.add_argument("--github-preview-issue-repo", help="Alternative issue repository for a synthetic preview")
    web.add_argument("--github-publication-scope", choices=("full", "incremental"), default="full",
                     help="Scope for the GitHub edition's draft release notes")
    baseline = commands.add_parser("verify-baseline", help="Verify an edition-tagged authored source")
    baseline.add_argument("descriptor", type=Path)
    baseline.add_argument("--checkout", type=Path, required=True)
    baseline.add_argument("--remote", default="origin", help="Remote for the canonical repository")
    baseline.add_argument("--edition", help="Also verify the fetched integration branch for this edition")
    check = commands.add_parser("validate-library", help="Validate the current editable OTM file")
    check.add_argument("library")

    diff = commands.add_parser("diff", help="Compare two libraries, projects or model directories")
    diff.add_argument("previous", type=Path)
    diff.add_argument("current", type=Path)
    diff.add_argument("--entity")
    diff.add_argument("--ignore-docs", action="store_true")
    diff.add_argument("--ignore-metadata", action="store_true")
    diff.add_argument("--ignore-versions", action="store_true")
    diff.add_argument("--output", type=Path)

    review = commands.add_parser("patch", help="Produce a Git patch for a review branch")
    review.add_argument("--output", type=Path)
    preview = commands.add_parser("compile", help="Compile selected objects using the Python preview profile")
    preview.add_argument("output", type=Path)
    preview.add_argument("--select", nargs=2, action="append", metavar=("LIBRARY", "ENTITY"),
                         required=True)
    compat = commands.add_parser("export", help="Build a compatibility candidate from a prior publication")
    compat.add_argument("output", type=Path)
    compat.add_argument("--reference", required=True, type=Path)

    release = commands.add_parser("publish", help="Compile a release profile or repository branch from source")
    release.add_argument("output", type=Path)
    scope = release.add_mutually_exclusive_group(required=True)
    scope.add_argument("--profile", type=Path)
    scope.add_argument("--branch", action="append", help="Folder or library path relative to the model source")
    release.add_argument("--include-history", action="store_true")
    release.add_argument("--label", help="Release identifier for output folder names")
    release.add_argument("--compiler-lib", type=Path, default=DEFAULT_COMPILER)
    release.add_argument("--reference", type=Path, help="Compare contracts to this prior output")
    comparison = commands.add_parser("compare-exports", help="Compare two compiled distributions")
    comparison.add_argument("reference", type=Path)
    comparison.add_argument("publication", type=Path)
    comparison.add_argument("--output", type=Path)
    preparation = commands.add_parser("prepare-pr", help="Write a Git patch and linked PR description")
    preparation.add_argument("output", type=Path)

    doctor = commands.add_parser("check", help="Audit a compiled distribution")
    doctor.add_argument("publication", type=Path)
    doctor.add_argument("--review", type=Path, help="Reviewed evidence ratings in JSON")
    doctor.add_argument("--output", type=Path)
    doctor.add_argument("--independent-xml", action="store_true", help="Also validate XML using Java JAXP")
    doctor.add_argument("--require-release", action="store_true", help="Require a 90-point release pass")
    project = commands.add_parser("stage-project", help="Stage chosen OTM files and a local compiler project")
    project.add_argument("output", type=Path)
    project.add_argument("libraries", nargs="+")
    args = parser.parse_args()
    try:
        if args.command == "verify-baseline":
            emit(verify_baseline(args.checkout, SourceBaseline.read(args.descriptor),
                                 args.remote, args.edition))
            return 0
        if args.command == "check":
            reviewed = load_json(args.review) if args.review else None
            result = inspect(args.publication, reviewed, args.independent_xml or args.require_release)
            emit(result, args.output)
            return int(bool(result["errors"]) or args.require_release and result["release_gate"] != "PASS")
        if args.command == "compare-exports":
            emit(compare_publications(args.reference, args.publication), args.output)
            return 0
        if args.command == "diff":
            keys = ("ignore_docs", "ignore_metadata", "ignore_versions")
            options = {key: getattr(args, key) for key in keys}
            emit(compare_inputs(args.previous, args.current, options, args.entity), args.output)
            return 0
        if args.command == "serve":
            github = None
            release_preview = None
            options = (args.github_checkout, args.github_baseline, args.github_edition)
            if any(options):
                if not all(options):
                    raise ValueError("Supply GitHub checkout, baseline descriptor and edition together")
                from .github_workspace import GitHubWorkspace
                from .release_preview import ReleasePreview
                from .release_notes import notes_preview
                from .traceability import SPECIFICATIONS_REPOSITORY

                github = GitHubWorkspace(args.github_checkout, SourceBaseline.read(args.github_baseline),
                                          args.github_edition, args.work, args.model_schemas, args.github_remote)
                issue_repository = args.github_preview_issue_repo or SPECIFICATIONS_REPOSITORY
                release_preview = ReleasePreview(
                    github, assessment=args.github_assessment, published_manifest=args.github_release_manifest,
                    release_profile=args.profile, issue_repository=issue_repository,
                    draft_notes=notes_preview(github, args.profile, args.github_publication_scope, issue_repository),
                )
            workspace = None if github else Workspace(args.source, args.work, args.model_schemas)
            serve(workspace, args.port, reference=args.reference, release_profile=args.profile,
                  compiler=args.compiler_lib, exports=args.exports, github=github, release_preview=release_preview)
            return 0
        workspace = Workspace(args.source, args.work, args.model_schemas)
        if args.command == "validate-library":
            validate(workspace.read(args.library), workspace.schemas)
            print(f"{args.library} passes its OTM LibraryModel schema.")
        elif args.command == "compile":
            result = compile_preview(workspace, args.select, args.output)
            emit({"output": str(args.output.resolve()), "checks": result["checks"],
                  "release_gate": result["release_gate"]})
        elif args.command == "export":
            details, result = compatibility_export(workspace, args.reference, args.output)
            emit({"output": str(args.output.resolve()), "comparison": details,
                  "checks": result["checks"], "release_gate": result["release_gate"]})
            return int(bool(result["errors"]))
        elif args.command == "publish":
            options = {}
            overview = None
            limits = ()
            if args.branch:
                primary = ()
                label = args.label or "branch"
            else:
                requested = profile(args.profile)
                primary = requested["libraries"]
                label = args.label or requested["id"]
                options = requested.get("compiler_options", {})
                limits = requested.get("explicit_occurrence_limits", ())
                if label == requested["id"]:
                    overview = overview_source(args.profile, requested)
            result, comparison, excluded = build_release(
                workspace, args.output, label, primary, None, args.compiler_lib, args.reference,
                options, overview, limits, branches=args.branch, include_history=args.include_history,
            )
            emit({"output": str(args.output.resolve()), "checks": result["checks"],
                  "release_gate": result["release_gate"], "comparison": comparison,
                  "excluded_local_edits": excluded})
            return int(bool(result["errors"]))
        elif args.command == "prepare-pr":
            prepare_pr(workspace, args.output)
            print(args.output.resolve())
        elif args.command == "patch":
            content = patch(workspace)
            if args.output:
                args.output.write_bytes(content)
            else:
                sys.stdout.buffer.write(content)
        elif args.command == "stage-project":
            stage_project(workspace, args.output, args.libraries)
            print(args.output.resolve() / "model.otp")
        return 0
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, TypeError, ET.Error) as exc:
        print(f"Modeler: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
