"""Exercise release planning and retries without accessing GitHub."""
from dataclasses import replace
import json
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from modeler.assessment import digest, fingerprint
from modeler.model import json_bytes
from modeler.promotion import (
    CHECKSUMS, EVIDENCE, MANIFEST, NOTES, GitHubError, Promotion, prepare, publish_bundle,
)

REPOSITORY = "example/synthetic-specifications"
ISSUE = f"https://github.com/{REPOSITORY}/issues/1"
DEFERRED = f"https://github.com/{REPOSITORY}/issues/2"


class FakeGitHub:
    def __init__(self, manifest):
        self.manifest = manifest
        self.release = None
        self.tag = None
        self.assets = {}
        self.comments = {1: [], 2: []}
        self.issues = {1: {"state": "open"}, 2: {"state": "open", "milestone": {"number": 19}}}
        self.mutations = []
        self.upload_error = False
        self.reviewer = manifest["reviewer"]
        self.review_token = manifest["approval_token"]
        self.repo_path = f"repos/{manifest['repository']}/"

    def api(self, path, *, method="GET", payload=None, paginate=False, missing=False):
        if method != "GET":
            self.mutations.append((method, path))
        if path == "user":
            return {"login": "release-manager"}
        if path == self.repo_path.removesuffix("/"):
            return {"permissions": {"push": True}}
        self.require_repository(path)
        relative = path.removeprefix(self.repo_path)
        if relative == "pulls/5":
            return {"merged": True, "base": {"ref": "main", "repo": {"full_name": REPOSITORY}},
                    "head": {"ref": "next/TEST", "sha": self.manifest["candidate_sha"],
                             "repo": {"full_name": REPOSITORY}},
                    "merge_commit_sha": self.manifest["source_sha"], "user": {"login": "model-editor"}}
        if relative == "pulls/5/reviews?per_page=100":
            return [{"id": 1, "state": "APPROVED", "commit_id": self.manifest["candidate_sha"],
                     "user": {"login": self.reviewer}, "author_association": "MEMBER", "body": self.review_token}]
        if relative == "branches/main":
            return {"commit": {"sha": self.manifest["source_sha"]}}
        if relative.startswith("compare/"):
            return {"merge_base_commit": {"sha": self.manifest["source_sha"]}}
        if relative.startswith("git/ref/tags/"):
            return {"object": {"type": "commit", "sha": self.tag}} if self.tag else None
        if relative == "git/refs" and method == "POST":
            self.tag = payload["sha"]
            return {"object": {"type": "commit", "sha": self.tag}}
        if relative == "milestones/20":
            return {"state": "open"}
        if relative == "releases?per_page=100":
            return [self.release] if self.release else []
        if relative == "releases" and method == "POST":
            self.release = {**payload, "id": 17, "html_url": self.manifest["url"]}
            return self.release
        if relative == "releases/17/assets?per_page=100":
            return list(self.assets.values())
        if relative == "releases/17" and method == "PATCH":
            self.release.update(payload)
            return self.release
        if relative.startswith("issues/"):
            number = int(relative.split("/")[1])
            if "/comments" in relative:
                if method == "POST":
                    comment = {"user": {"login": "release-manager"}, "body": payload["body"]}
                    self.comments[number].append(comment)
                    return comment
                return list(self.comments[number])
            if method == "PATCH":
                self.issues[number].update(payload)
                if "milestone" in payload:
                    self.issues[number]["milestone"] = {"number": payload["milestone"]}
            return self.issues[number].copy()
        raise AssertionError(f"Unexpected GitHub request {method} {path}")

    def require_repository(self, path):
        if not path.startswith(self.repo_path):
            raise AssertionError(f"Unexpected repository in {path}")

    def upload(self, repository, tag, path):
        assert repository == REPOSITORY and tag == self.manifest["tag"]
        assert path.name not in self.assets
        self.mutations.append(("upload", path.name))
        self.assets[path.name] = {"name": path.name, "state": "uploaded", "size": path.stat().st_size,
                                  "digest": "sha256:" + digest(path)}
        if self.upload_error:
            self.upload_error = False
            raise GitHubError("Synthetic interruption after asset upload")


class PromotionTest(TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.repository = self.root / "repo"
        self.repository.mkdir()
        self.git("init", "--quiet")
        library = self.repository / "model" / "Library.otm"
        library.parent.mkdir()
        library.write_text("original model data", encoding="utf-8")
        self.commit("baseline model")
        baseline = self.git("rev-parse", "HEAD")
        self.git("tag", "OTA2.0-BASE")
        library.write_text("approved model data", encoding="utf-8")
        self.write(self.repository / "fixtures/evidence.json", {"currency": "EUR"})
        self.write(self.repository / ".github/model-changes/1.json", {"version": 1, "issue": ISSUE})
        self.write(self.repository / ".github/model-changes/2.json", {
            "version": 1, "issue": DEFERRED, "deferred_reason": "Needs an additional example",
        })
        self.commit("candidate work")
        candidate = self.git("rev-parse", "HEAD")
        (self.repository / "promotion-check.txt").write_text("reviewed", encoding="utf-8")
        self.commit("promotion to main")
        target = self.git("rev-parse", "HEAD")
        self.baseline = self.write(self.root / "baseline.json", {
            "version": 1, "tag": "OTA2.0-BASE", "repository": REPOSITORY, "path": "model",
            "commit": baseline, "scope": "full", "publication": "BASE",
        })
        self.profile = self.write(self.root / "profile.json", {"id": "TEST", "libraries": ["Library.otm"]})
        self.criteria = self.write(self.root / "criteria.json", {
            "version": 1, "baseline_sha": baseline, "candidate_sha": candidate,
        })
        self.evidence = self.root / "evidence"
        publication = self.evidence / "publication"
        self.write(publication / "Library.schema.json", {"approved": True})
        diff = self.write(self.evidence / "model-diff.json", [{"library": "Library.otm"}])
        assessment = self.write(self.evidence / "assessment.json", {
            "version": 1, "baseline_sha": baseline, "candidate_sha": candidate,
            "inputs": {"edition": "TEST", "model_path": "model", "acceptance_sha256": digest(self.criteria),
                       "release_profile_sha256": digest(self.profile), "model_diff_sha256": digest(diff),
                       "publication_sha256": fingerprint(publication)},
            "issues": [{"issue": ISSUE, "scenarios": [
                {"checks": [{"source": "candidate", "artifact": "fixtures/evidence.json"}]},
            ]}],
        })
        self.approval = self.write(self.root / "approval.json", {
            "version": 1, "reviewer": "committee-member", "assessment_sha256": digest(assessment),
        })
        self.notes = self.root / "reviewed.md"
        self.notes.write_text("# Approved release notes\n", encoding="utf-8")
        self.notes_provenance = self.write(self.root / "notes-provenance.json", {
            "version": 1, "edition": "TEST", "candidate_sha": candidate, "baseline_sha": baseline,
            "profile_sha256": digest(self.profile), "notes_sha256": digest(self.notes), "scope": "incremental",
            "issues": [{"url": ISSUE, "prs": [f"https://github.com/{REPOSITORY}/pull/3"],
                        "paths": ["model/Library.otm"]}],
            "deferred_issues": [{"url": DEFERRED, "reason": "Needs an additional example"}],
        })
        self.settings = Promotion(self.repository, self.baseline, candidate, target, self.profile,
                                  self.evidence, self.criteria, self.approval, self.notes, self.notes_provenance,
                                  promotion_pr=5, next_milestone=20)

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(json_bytes(content))
        return path

    def git(self, *args):
        return run(["git", "-C", str(self.repository), *args], capture_output=True, check=True,
                   text=True).stdout.strip()

    def commit(self, message):
        self.git("add", ".")
        self.git("-c", "user.name=OpenTravel Test", "-c", "user.email=test@example.org",
                 "commit", "--quiet", "-m", message)

    def prepare(self, name="stage"):
        output = self.root / name
        with patch("modeler.promotion.human_decision", return_value={"release_gate": "PASS"}):
            manifest = prepare(self.settings, output)
        return output, manifest

    def test_prepare_hashes_reproduce_and_preserve_approved_bytes(self):
        output, manifest = self.prepare()
        second, _ = self.prepare("second")
        self.assertEqual({path.name: digest(path) for path in output.iterdir()},
                         {path.name: digest(path) for path in second.iterdir()})
        self.assertEqual((output / NOTES).read_bytes(), self.notes.read_bytes())
        for line in (output / CHECKSUMS).read_text().splitlines():
            expected, file = line.split("  ")
            self.assertEqual(digest(output / file), expected)
        with ZipFile(output / EVIDENCE) as evidence:
            self.assertEqual(evidence.read("acceptance.json"), self.criteria.read_bytes())
            self.assertEqual(evidence.read("approval.json"), self.approval.read_bytes())
        self.assertEqual(manifest["deferred_issues"][0]["number"], 2)
        self.assertTrue((output / MANIFEST).is_file())

    def test_changed_profile_notes_or_source_holds_promotion(self):
        original = self.notes.read_bytes()
        self.notes.write_bytes(b"Different notes")
        with self.assertRaisesRegex(ValueError, "reviewed Markdown"):
            prepare(self.settings, self.root / "wrong-notes")
        self.notes.write_bytes(original)

        original = self.profile.read_bytes()
        self.profile.write_bytes(original + b" ")
        with self.assertRaisesRegex(ValueError, "profile differs"):
            prepare(self.settings, self.root / "wrong-profile")
        self.profile.write_bytes(original)

        (self.repository / "model/Library.otm").write_text("unreviewed source", encoding="utf-8")
        self.commit("different target data")
        different = replace(self.settings, target=self.git("rev-parse", "HEAD"))
        with self.assertRaisesRegex(ValueError, "approved source tree"):
            prepare(different, self.root / "wrong-source")

    def test_retry_resumes_verified_draft_and_transitions_each_issue_once(self):
        output, manifest = self.prepare()
        github = FakeGitHub(manifest)
        github.upload_error = True
        with self.assertRaisesRegex(GitHubError, "Synthetic interruption"):
            publish_bundle(github, output, manifest, "release-manager")
        self.assertTrue(github.release["draft"])
        self.assertEqual(github.issues[1]["state"], "open")
        self.assertEqual(github.comments[2], [])

        result = publish_bundle(github, output, manifest, "release-manager")
        self.assertEqual(result["source_sha"], self.settings.target)
        self.assertFalse(github.release["draft"])
        self.assertEqual(github.issues[1]["state"], "closed")
        self.assertEqual(github.issues[2], {"state": "open", "milestone": {"number": 20}})
        mutations = list(github.mutations)
        self.assertEqual(result, publish_bundle(github, output, manifest, "release-manager"))
        self.assertEqual(github.mutations, mutations)
        self.assertEqual([len(comments) for comments in github.comments.values()], [1, 1])

    def test_wrong_remote_tag_or_review_cannot_write(self):
        output, manifest = self.prepare()
        github = FakeGitHub(manifest)
        github.tag = "9" * 40
        with self.assertRaisesRegex(ValueError, "different commit"):
            publish_bundle(github, output, manifest, "release-manager")
        self.assertEqual(github.mutations, [])
        github.tag = None
        github.review_token = "approval for a different digest"
        with self.assertRaisesRegex(ValueError, "bind the candidate"):
            publish_bundle(github, output, manifest, "release-manager")
        self.assertEqual(github.mutations, [])


    def test_target_cannot_change_acceptance_fixture_outside_model_and_issue_records(self):
        self.write(self.repository / "fixtures/evidence.json", {"currency": "USD"})
        self.commit("different business behavior")
        different = replace(self.settings, target=self.git("rev-parse", "HEAD"))
        with patch("modeler.promotion.human_decision", return_value={"release_gate": "PASS"}):
            with self.assertRaisesRegex(ValueError, "reviewed acceptance evidence"):
                prepare(different, self.root / "wrong-evidence")

    def test_tag_lookup_cannot_resolve_a_branch_instead(self):
        baseline = self.git("rev-parse", "refs/tags/OTA2.0-BASE")
        self.git("tag", "-d", "OTA2.0-BASE")
        self.git("branch", "refs/tags/OTA2.0-BASE", baseline)
        with self.assertRaisesRegex(ValueError, "exact published baseline tag"):
            prepare(self.settings, self.root / "fake-tag")


    def test_recovery_holds_if_existing_asset_bytes_changed(self):
        output, manifest = self.prepare()
        github = FakeGitHub(manifest)
        github.upload_error = True
        with self.assertRaises(GitHubError):
            publish_bundle(github, output, manifest, "release-manager")
        existing = next(iter(github.assets.values()))
        existing["digest"] = "sha256:" + "0" * 64
        earlier = list(github.mutations)
        with self.assertRaisesRegex(ValueError, "different or unverifiable bytes"):
            publish_bundle(github, output, manifest, "release-manager")
        self.assertEqual(github.mutations, earlier)
        self.assertTrue(github.release["draft"])
        self.assertIsNone(github.tag)


    def test_notes_warnings_hold_even_when_issue_and_profile_pins_match(self):
        provenance = json.loads(self.notes_provenance.read_text())
        provenance["warnings"] = ["A candidate library is outside the release profile"]
        self.write(self.notes_provenance, provenance)
        with self.assertRaisesRegex(ValueError, "unresolved warnings"):
            prepare(self.settings, self.root / "warning")

    def test_local_asset_tampering_is_rejected_before_any_remote_write(self):
        output, manifest = self.prepare()
        github = FakeGitHub(manifest)
        (output / NOTES).write_text("# Different approved note", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "differs from the approved release manifest"):
            publish_bundle(github, output, manifest, "release-manager")
        self.assertEqual(github.mutations, [])

    def test_remote_upload_is_verified_against_frozen_digests(self):
        output, manifest = self.prepare()
        github = FakeGitHub(manifest)
        upload = github.upload

        def changes_during_upload(repository, tag, path):
            if path.name == NOTES:
                path.write_text("# Bytes changed during upload", encoding="utf-8")
            upload(repository, tag, path)

        github.upload = changes_during_upload
        with self.assertRaisesRegex(ValueError, "different or unverifiable bytes"):
            publish_bundle(github, output, manifest, "release-manager")
        self.assertTrue(github.release["draft"])
        self.assertIsNone(github.tag)
        self.assertEqual(github.issues[1]["state"], "open")
