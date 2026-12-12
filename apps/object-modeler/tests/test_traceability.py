import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from modeler.traceability import (
    SPECIFICATIONS_REPOSITORY,
    linked_issues,
    main,
    pack_change_record,
    parse_change_record,
    record_path,
    validate_change_set,
)
from modeler.traceability_actions import check_pull_request


REPOSITORY = SPECIFICATIONS_REPOSITORY
ISSUE_URL = f"https://github.com/{REPOSITORY}/issues/9"
SOURCE = "object-model/OTA2.0/source"
EDITION = "2027A"


def library(name):
    return f"{SOURCE}/{name}.otm"


def issue(**overrides):
    return {
        "number": 9,
        "html_url": ISSUE_URL,
        "state": "open",
        "assignees": [{"login": "editor"}],
        "milestone": {"title": EDITION},
        **overrides,
    }


class TraceabilityTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name)
        self.git("init", "-q", "-b", "integration")
        self.git("config", "user.name", "Modeler test")
        self.git("config", "user.email", "modeler@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.write(library("Offer"), "<Offer/>")
        self.write(library("Withdrawn"), "<Withdrawn/>")
        self.write(library("Changed"), "<Changed/>")
        self.base = self.commit("Published source")
        self.body = f"Model change issue: <{ISSUE_URL}>"

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                              text=True, capture_output=True).stdout.strip()

    def write(self, path, content):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def record(self, *paths, number=9, url=ISSUE_URL, summary="Expose the current offer.", deferred_reason=None):
        self.write(record_path(number), pack_change_record(
            url, [{"path": path, "objects": ["CoreObject:Offer"]} for path in paths],
            summary, "Preserves previous required fields.", ["examples/offer.json"], deferred_reason=deferred_reason,
        ))

    def validate(self, head, *, base=None, body=None, metadata=None, source=SOURCE):
        return validate_change_set(
            self.repo, base or self.base, head, source, EDITION,
            self.body if body is None else body,
            [issue()] if metadata is None else metadata,
        )

    def test_covers_add_change_remove_and_both_sides_of_a_rename(self):
        self.git("mv", library("Offer"), library("Renamed"))
        self.write(library("Changed"), "<Changed><Updated/></Changed>")
        self.write(library("OfferResources"), "<OfferResources/>")
        (self.repo / library("Withdrawn")).unlink()
        paths = [library(name) for name in ("Offer", "Renamed", "Changed", "OfferResources", "Withdrawn")]
        self.record(*paths)
        candidate = self.commit("Model changes")
        report = self.validate(candidate)
        self.assertEqual(sorted(paths), report["changed_paths"])
        self.assertEqual([{"number": 9, "url": ISSUE_URL, "record": record_path(9).as_posix()}],
                         report["issues"])
        self.assertEqual((self.base, candidate), (report["base"], report["head"]))

    def test_cannot_hide_a_rename_by_covering_only_the_destination(self):
        self.git("mv", library("Offer"), library("Renamed"))
        self.record(library("Renamed"))
        candidate = self.commit("Rename")
        with self.assertRaisesRegex(ValueError, r"missing from the linked issue records.*Offer\.otm"):
            self.validate(candidate)

    def test_follow_up_can_use_an_existing_issue_record(self):
        self.record(library("Offer"))
        integration = self.commit("Track issue")
        self.write(library("Offer"), "<Offer><Terms/></Offer>")
        candidate = self.commit("Improve offer")
        self.assertEqual([library("Offer")], self.validate(candidate, base=integration)["changed_paths"])

    def test_rejects_missing_record_and_foreign_link(self):
        self.write(library("Added"), "<Added/>")
        candidate = self.commit("Add without record")
        with self.assertRaisesRegex(ValueError, r"\.github/model-changes/9\.json"):
            self.validate(candidate)
        with self.assertRaisesRegex(ValueError, "must link a model-change issue"):
            self.validate(candidate, body="https://github.com/another-org/opentravel-specifications/issues/9")

    def test_rejects_ineligible_github_issue(self):
        self.write(library("Offer"), "<Offer><Terms/></Offer>")
        self.record(library("Offer"))
        candidate = self.commit("Model change")
        for metadata, error in [
            ([], "was not found"),
            ([issue(state="closed")], "must be open"),
            ([issue(assignees=[])], "must have an assigned editor"),
            ([issue(milestone={"title": "2027B"})], "must have the '2027A' milestone"),
            ([issue(pull_request={})], "was not found"),
            ([issue(html_url="https://github.com/another/repo/issues/9")], "was not found"),
        ]:
            with self.subTest(error=error):
                with self.assertRaisesRegex(ValueError, error):
                    self.validate(candidate, metadata=metadata)

    def test_multiple_open_issue_records_cover_distinct_paths(self):
        other = f"https://github.com/{REPOSITORY}/issues/10"
        self.write(library("Offer"), "<Offer><Terms/></Offer>")
        self.write(library("Added"), "<Added/>")
        self.record(library("Offer"))
        self.record(library("Added"), number=10, url=other)
        candidate = self.commit("Changes for two issues")
        report = self.validate(candidate, body=f"{self.body}\nModel change issue: {other}",
                               metadata=[issue(), issue(number=10, html_url=other)])
        self.assertEqual([9, 10], [item["number"] for item in report["issues"]])

    def test_reads_candidate_tree_even_if_worktree_is_dirty(self):
        self.write(library("Offer"), "<Offer><Terms/></Offer>")
        self.record(library("Offer"))
        candidate = self.commit("Ready")
        self.write(record_path(9), "unfinished edit")
        self.assertEqual(candidate, self.validate(candidate)["head"])

    def test_requires_current_base_ancestry(self):
        self.git("checkout", "-qb", "topic")
        self.write(library("Offer"), "<Offer><Terms/></Offer>")
        candidate = self.commit("Topic")
        self.git("checkout", "-q", "integration")
        self.write("notes.md", "New integration commit")
        integration = self.commit("Update integration")
        with self.assertRaisesRegex(ValueError, "must include the integration base"):
            self.validate(candidate, base=integration)

    def test_skips_changes_outside_source_and_rejects_unknown_source(self):
        self.write(f"{SOURCE}-archive/Unrelated.otm", "<Unrelated/>")
        candidate = self.commit("Update archives")
        self.assertEqual([], self.validate(candidate, body="", metadata=[])["changed_paths"])
        with self.assertRaisesRegex(ValueError, "source directory is missing"):
            self.validate(candidate, source="incorrect/path")

    def test_pack_parse_and_issue_path(self):
        path_objects = [{"path": library("Offer"), "objects": ["Offer"]}]
        data = pack_change_record(ISSUE_URL, path_objects, "Summary", "Compatible")
        self.assertEqual(path_objects, parse_change_record(data)["libraries"])
        self.assertEqual(".github/model-changes/9.json", record_path(9).as_posix())
        with self.assertRaisesRegex(ValueError, "repository-relative POSIX path"):
            pack_change_record(ISSUE_URL, [{"path": "../escape.otm", "objects": []}], "Summary", "Compatible")
        with self.assertRaisesRegex(ValueError, "version 1"):
            parse_change_record(data.replace(b'"version": 1', b'"version": true'))

    def test_explicit_declaration_ignores_other_issue_links(self):
        related = f"Related to {REPOSITORY}#8 and https://github.com/unrelated/repo/issues/7"
        self.assertEqual((9,), linked_issues(f"{related}\n- Model change issue: <{ISSUE_URL}>"))
        self.assertEqual((8, 9), linked_issues(f"{related}\n{ISSUE_URL}\n{REPOSITORY}#9"))
        with self.assertRaisesRegex(ValueError, "Each Model change issue line must link one issue"):
            linked_issues(f"Model change issue: {REPOSITORY}#9 {REPOSITORY}#8")
        self.assertEqual((5,), linked_issues("example/pilot#5", "example/pilot"))
        with self.assertRaisesRegex(ValueError, "Each Model change issue line must link one issue"):
            linked_issues(f"Model change issue: [external](https://example.invalid/?link=<{ISSUE_URL}>)")

    def test_record_only_addition_cannot_create_phantom_release_note(self):
        self.record(library("Offer"))
        candidate = self.commit("Add phantom note")
        with self.assertRaisesRegex(ValueError, "Newly recorded libraries must change in this PR"):
            self.validate(candidate)

    def test_record_only_changes_are_linked_and_validated(self):
        self.record(library("Offer"))
        self.write(library("Offer"), "<Offer><Terms/></Offer>")
        integration = self.commit("Integrated change")
        self.record(library("Offer"), summary="Clarify the change summary.")
        amended = self.commit("Clarify note")
        self.assertEqual([], self.validate(amended, base=integration)["changed_paths"])
        with self.assertRaisesRegex(ValueError, "must link a model-change issue"):
            self.validate(amended, base=integration, body="")
        with self.assertRaisesRegex(ValueError, "must be open"):
            self.validate(amended, base=integration, metadata=[issue(state="closed")])
        self.write(record_path(9), "not valid JSON")
        malformed = self.commit("Malformed record")
        with self.assertRaisesRegex(ValueError, r"model-changes/9\.json"):
            self.validate(malformed, base=amended)

    def test_record_deletion_requires_retaining_history(self):
        self.record(library("Offer"))
        self.write(library("Offer"), "<Offer><Terms/></Offer>")
        integration = self.commit("Integrated change")
        (self.repo / record_path(9)).unlink()
        candidate = self.commit("Delete record")
        with self.assertRaisesRegex(ValueError, "Keep .* for the audit trail"):
            self.validate(candidate, base=integration)

    def test_deferral_is_audited_alongside_authored_revert(self):
        self.record(library("Offer"))
        self.write(library("Offer"), "<Offer><Terms/></Offer>")
        integration = self.commit("Integrated change")
        reason = "The business case needs a new acceptance fixture."
        self.record(library("Offer"), deferred_reason=reason)
        phantom = self.commit("Only mark deferred")
        with self.assertRaisesRegex(ValueError, "requires an authored model change"):
            self.validate(phantom, base=integration)
        self.write(library("Offer"), "<Offer/>")
        candidate = self.commit("Revert and defer")
        report = self.validate(candidate, base=integration)
        self.assertEqual(reason, report["issues"][0]["deferred_reason"])
        self.write(library("Offer"), "<Offer><OtherTerms/></Offer>")
        candidate = self.commit("Attempt to reuse deferred record")
        with self.assertRaisesRegex(ValueError, "missing from the linked issue records"):
            self.validate(candidate, base=report["head"])

    def test_ignores_replaced_commit_tree(self):
        self.write(library("Offer"), "<Offer><Terms/></Offer>")
        candidate = self.commit("Untracked authored change")
        self.git("checkout", "-qb", "replacement", self.base)
        self.write("summary.md", "Harmless replacement")
        replacement = self.commit("Replacement")
        self.git("replace", candidate, replacement)
        with self.assertRaisesRegex(ValueError, "must link a model-change issue"):
            self.validate(candidate, body="")

    def test_ignores_grafted_parent(self):
        self.git("checkout", "-qb", "topic")
        self.write("summary.md", "Topic")
        topic = self.commit("Topic")
        self.git("checkout", "-q", "integration")
        self.write("integration.md", "Integration moved")
        integration = self.commit("Update integration")
        self.write(".git/info/grafts", f"{topic} {integration}\n")
        with self.assertRaisesRegex(ValueError, "must include the integration base"):
            self.validate(topic, base=integration)

    def test_github_check_reads_live_issue_and_validates_proposed_merge(self):
        self.git("checkout", "-qb", "topic")
        self.write(library("Offer"), "<Offer><Terms/></Offer>")
        self.record(library("Offer"))
        head = self.commit("Issue-linked model change")
        self.git("checkout", "-q", "integration")
        self.git("merge", "--no-ff", "-qm", "Candidate", "topic")
        merge = self.git("rev-parse", "HEAD")
        github_data = {
            f"repos/{REPOSITORY}/pulls/12": {
                "state": "open", "body": self.body, "base": {"ref": f"next/{EDITION}"}, "head": {"sha": head},
            },
            f"repos/{REPOSITORY}/git/ref/heads/next/{EDITION}": {"object": {"sha": self.base}},
            f"repos/{REPOSITORY}/issues/9": issue(),
        }
        with patch("modeler.traceability_actions._gh_json", side_effect=github_data.__getitem__) as gh:
            report = check_pull_request(self.repo, REPOSITORY, 12, merge, SOURCE)
            self.assertEqual(3, gh.call_count)
            self.assertEqual([library("Offer")], report["changed_paths"])
            github_data[f"repos/{REPOSITORY}/git/ref/heads/next/{EDITION}"]["object"]["sha"] = merge
            with self.assertRaisesRegex(ValueError, "proposed merge is stale"):
                check_pull_request(self.repo, REPOSITORY, 12, merge, SOURCE)

    def test_cli_reports_success_and_a_failure(self):
        self.write(library("Offer"), "<Offer><Terms/></Offer>")
        self.record(library("Offer"))
        candidate = self.commit("Candidate")
        self.write("pr.txt", self.body)
        self.write("metadata.json", json.dumps([issue()]))
        args = [
            "--repo", str(self.repo), "--base", self.base, "--head", candidate,
            "--source-root", SOURCE, "--edition", EDITION,
            "--pr-body", str(self.repo / "pr.txt"), "--issue-metadata", str(self.repo / "metadata.json"),
        ]
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(0, main(args))
        self.assertEqual([library("Offer")], json.loads(stdout.getvalue())["changed_paths"])

        self.write("metadata.json", json.dumps([issue(state="closed")]))
        with contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(1, main(args))
        self.assertIn("must be open", stderr.getvalue())
