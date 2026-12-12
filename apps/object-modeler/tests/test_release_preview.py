import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from modeler.assessment import digest, fingerprint
from modeler.github_source import SourceBaseline
from modeler.release_preview import ReleasePreview
from modeler.traceability import SPECIFICATIONS_REPOSITORY, pack_change_record, record_path


EDITION = "2027A"
SOURCE = "object-model/OTA2.0/source"
MODEL = f"{SOURCE}/Hospitality_1_0_0.otm"
OTHER = f"{SOURCE}/Offers_1_0_0.otm"
REPOSITORY = SPECIFICATIONS_REPOSITORY
ROOT = f"repos/{REPOSITORY}"


def issue_url(number):
    return f"https://github.com/{REPOSITORY}/issues/{number}"


def issue(number, edition=EDITION):
    return {"number": number, "title": f"Issue {number}", "html_url": issue_url(number),
            "milestone": {"title": edition}}


def library(name, members):
    nodes = "".join(f'<Simple name="{member}"/>' for member in members)
    return f'<Library xmlns="http://www.OpenTravel.org/ns/OTA2/LibraryModel_v01_06"><Name>{name}</Name>{nodes}</Library>'


class ReleasePreviewTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.checkout = self.root / "source-repo"
        self.checkout.mkdir()
        self.git("init", "-q", "-b", "integration")
        self.git("config", "user.name", "Modeler test")
        self.git("config", "user.email", "modeler@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("remote", "add", "origin", f"https://github.com/{REPOSITORY}.git")
        self.write(MODEL, library("Hospitality", ["Room"]))
        self.write(OTHER, library("Offers", ["Offer"]))
        self.baseline_sha = self.commit("Published source")
        self.git("tag", "ota2-2026B")
        self.git("checkout", "-qb", "topic", self.baseline_sha)
        self.write(OTHER, library("Offers", ["Offer", "BookingWindow"]))
        self.record(10, OTHER, "Age constraints.")
        self.pr_head = self.commit("Offer change under review")
        self.git("checkout", "-q", "integration")
        self.write(MODEL, library("Hospitality", ["Room", "Policy"]))
        self.record(9, MODEL, "Expose the policy.")
        self.integrated = self.commit("Integrate hospitality change")
        source = SourceBaseline(1, REPOSITORY, SOURCE, "ota2-2026B", self.baseline_sha, "OTA 2.0 2026B", "full")
        self.github = SimpleNamespace(checkout=self.checkout, remote="origin", edition=EDITION,
                                     branch=f"next/{EDITION}", baseline=source, lock=RLock(),
                                     git_remote=Mock(side_effect=AssertionError("Expected local Git commits")))
        merged = self.pull(4, 9, self.integrated, state="closed", merged=True)
        self.selected = self.pull(5, 10, self.pr_head)
        self.api = {
            f"{ROOT}/git/ref/heads/{self.github.branch}": {"object": {"sha": self.integrated}},
            f"{ROOT}/pulls": [[merged, self.selected]],
            f"{ROOT}/pulls/5": self.selected,
            f"{ROOT}/milestones": [[{"number": 27, "title": EDITION}]],
            f"{ROOT}/issues": [[issue(9), issue(10), issue(11)]],
            f"{ROOT}/issues/10": issue(10),
        }
        mocking = patch("modeler.release_preview.gh", side_effect=self.gh)
        mocking.start()
        self.addCleanup(mocking.stop)

    def gh(self, *args):
        self.assertEqual(("api", "--method", "GET"), args[:3])
        endpoint = next(value for value in args if value.startswith("repos/"))
        return self.api.get(endpoint, [{"check_runs": []}])

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.checkout), *args],
                              text=True, capture_output=True, check=True).stdout.strip()

    def write(self, relative, content):
        target = self.checkout / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def record(self, number, path, summary, reason=None):
        data = pack_change_record(issue_url(number), [{"path": path, "objects": []}],
                                  summary, "Additional optional information.", deferred_reason=reason)
        self.write(record_path(number), data)

    def pull(self, number, issue_number, head, state="open", merged=False):
        return {
            "number": number, "title": f"Change {number}", "state": state,
            "body": f"Model change issue: <{issue_url(issue_number)}>",
            "base": {"ref": f"next/{EDITION}"}, "head": {"sha": head},
            "merged_at": "2026-12-23T10:00:00Z" if merged else None,
            "merge_commit_sha": head if merged else None,
        }

    def test_integrated_preview_is_pinned_and_read_only(self):
        self.write(MODEL, library("Hospitality", ["DirtyLocalEdit"]))
        self.api[f"{ROOT}/commits/{self.integrated}/check-runs"] = [{"check_runs": [
            {"name": "Traceability", "head_sha": self.integrated, "status": "completed", "conclusion": "failure",
             "html_url": f"https://github.com/{REPOSITORY}/runs/7"},
            {"name": "Older evidence", "head_sha": self.baseline_sha, "status": "completed", "conclusion": "success"},
        ]}]
        calls = []
        preview = ReleasePreview(self.github, draft_notes=lambda old, new, report: calls.append((old, new)) or "Notes")
        data = preview.read()
        self.assertEqual(self.baseline_sha, data["comparison"]["sha"])
        self.assertEqual(self.integrated, data["candidate"]["sha"])
        self.assertEqual([(self.baseline_sha, self.integrated)], calls)
        self.assertEqual("Notes", data["draftNotes"])
        self.assertEqual({9: "integrated", 10: "under review", 11: "planned"},
                         {entry["number"]: entry["state"] for entry in data["plan"]})
        self.assertEqual("failure", data["checks"]["items"][0]["conclusion"])
        self.assertTrue(data["checks"]["items"][1]["stale"])
        self.assertEqual([5], [pull["number"] for pull in data["pullRequests"]])
        self.assertIn("Policy", json.dumps(data["changes"]))
        self.assertNotIn("DirtyLocalEdit", json.dumps(data["changes"]))
        self.assertIn("DirtyLocalEdit", (self.checkout / MODEL).read_text())
        self.github.git_remote.assert_not_called()

    def test_read_only_fetch_loads_missing_candidate_without_changing_refs_or_fetch_head(self):
        branch = self.github.branch
        self.git("branch", branch, self.integrated)
        review = self.root / "reviewer"
        review.mkdir()

        def reviewer_git(*args):
            return subprocess.run(["git", "-C", str(review), *args], text=True, capture_output=True,
                                  check=True).stdout.strip()

        reviewer_git("init", "-q", "-b", "review")
        reviewer_git("remote", "add", "origin", f"https://github.com/{REPOSITORY}.git")
        reviewer_git("fetch", "--quiet", "--no-write-fetch-head", str(self.checkout),
                     "refs/tags/ota2-2026B:refs/tags/ota2-2026B")
        reviewer_git("checkout", "--quiet", "--detach", self.baseline_sha)
        before = reviewer_git("for-each-ref", "--format=%(refname) %(objectname)")

        def read_remote(*arguments):
            self.assertEqual(("fetch", "--no-tags", "--no-write-fetch-head", "--refmap=", "--", "origin"),
                             arguments[:-1])
            return reviewer_git(*arguments[:-2], str(self.checkout), arguments[-1])

        self.github.checkout = review
        self.github.git_remote = read_remote
        data = ReleasePreview(self.github).read()
        self.assertEqual(self.integrated, data["candidate"]["sha"])
        self.assertEqual(self.baseline_sha, reviewer_git("rev-parse", "HEAD"))
        self.assertEqual(before, reviewer_git("for-each-ref", "--format=%(refname) %(objectname)"))
        self.assertFalse((review / ".git/FETCH_HEAD").exists())

    def test_pr_preview_uses_actual_merge_base_and_pr_head(self):
        report = ReleasePreview(self.github).read(5)
        self.assertEqual(self.baseline_sha, report["comparison"]["sha"])
        self.assertEqual(self.pr_head, report["candidate"]["sha"])
        self.assertEqual(self.integrated, report["integrationSha"])
        self.assertEqual(5, report["candidate"]["pull"]["number"])
        self.assertEqual([10], [item["number"] for item in report["plan"]])
        self.assertIn("BookingWindow", json.dumps(report["changes"]))
        self.assertNotIn("Policy", json.dumps(report["changes"]))

    def test_manifest_tracks_published_and_deferred_issues_outside_current_milestone(self):
        self.api[f"{ROOT}/issues/12"] = issue(12, "2027B")
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({
            "edition": EDITION, "candidate_sha": self.integrated, "source_sha": self.integrated,
            "tag": "ota2-2027A", "included_issues": [{"issue": issue_url(9)}],
            "deferred_issues": [{"url": issue_url(12), "reason": "Wait for an acceptance fixture."}],
        }))
        data = ReleasePreview(self.github, published_manifest=manifest).read()
        plan = {entry["number"]: entry for entry in data["plan"]}
        self.assertEqual("published", plan[9]["state"])
        self.assertTrue(plan[9]["releaseUrl"].endswith("/ota2-2027A"))
        self.assertEqual("deferred", plan[12]["state"])
        self.assertEqual("Wait for an acceptance fixture.", plan[12]["reason"])

    def test_artifacts_are_bound_to_candidate_and_profile(self):
        contract = "JSON/hospitality.openapi"
        publication = self.root / "publication"
        target = publication / contract
        target.parent.mkdir(parents=True)
        target.write_text('{"openapi":"3.2.1"}')
        profile_path = self.root / "profile.json"
        profile_path.write_text('{"id":"2027A","libraries":["Hospitality_1_0_0.otm"]}')
        assessment = self.root / "assessment.json"
        assessment.write_text(json.dumps({
            "version": 1, "baseline_sha": self.baseline_sha, "candidate_sha": self.integrated,
            "technical": {"compatibility": {"new_contracts": [contract], "missing_contracts": ["old.xsd"]}},
            "inputs": {"publication_sha256": fingerprint(publication), "release_profile_sha256": digest(profile_path)},
            "reasons": [], "release_gate": "HOLD",
        }))
        preview = ReleasePreview(self.github, assessment=assessment, release_profile=profile_path)
        report = preview.read()
        self.assertEqual("available", report["assessment"]["state"])
        items = report["assessment"]["contracts"]
        self.assertIn(self.integrated, items[0]["url"])
        self.assertIsNone(items[1]["url"])
        self.assertIn("3.2.1", preview.artifact(self.integrated, self.baseline_sha, contract)["content"])
        with self.assertRaisesRegex(ValueError, "full candidate and comparison SHAs"):
            preview.artifact("latest", self.baseline_sha, contract)
        target.write_text("changed after review")
        with self.assertRaisesRegex(ValueError, "not available"):
            preview.artifact(self.integrated, self.baseline_sha, contract)
        profile_path.write_text('{"id":"2027A","libraries":["Offers_1_0_0.otm"]}')
        self.assertEqual("stale", preview.read()["assessment"]["state"])

    def test_branch_advance_marks_old_evidence_stale(self):
        assessment = self.root / "assessment.json"
        assessment.write_text(json.dumps({"baseline_sha": self.baseline_sha, "candidate_sha": self.integrated}))
        preview = ReleasePreview(self.github, assessment=assessment)
        self.assertEqual("available", preview.read()["assessment"]["state"])
        self.write(MODEL, library("Hospitality", ["Room", "Policy", "Deposit"]))
        advance = self.commit("Advance integration")
        self.api[f"{ROOT}/git/ref/heads/{self.github.branch}"]["object"]["sha"] = advance
        report = preview.read()
        self.assertEqual(advance, report["candidate"]["sha"])
        self.assertEqual("stale", report["assessment"]["state"])
        self.assertEqual(self.integrated, report["assessment"]["sha"])
        self.assertIn("Deposit", json.dumps(report["changes"]))

    def test_bad_records_and_model_documents_leave_plan_and_checks_visible(self):
        self.write(record_path(9), "invalid JSON")
        self.write(MODEL, "<unclosed")
        advance = self.commit("Incomplete model draft")
        self.api[f"{ROOT}/git/ref/heads/{self.github.branch}"]["object"]["sha"] = advance
        data = ReleasePreview(self.github).read()
        self.assertIn("semantic diff", data["diffWarning"])
        self.assertIn("9.json", data["recordWarnings"][0])
        self.assertTrue(data["plan"])
        self.assertIn("state", data["checks"])
