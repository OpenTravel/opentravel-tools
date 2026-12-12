"""Generate and bind notes for a real synthetic Git candidate."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from fixtures import LIBRARY, fixture
from modeler.github_source import SourceBaseline, git
from modeler.release_notes import draft_notes, notes_preview
from modeler.traceability import SPECIFICATIONS_REPOSITORY, pack_change_record, record_path


class ReleaseNotesTests(unittest.TestCase):
    def setUp(self):
        if not (schemas := os.environ.get("MODELER_TEST_SCHEMAS")):
            self.skipTest("MODELER_TEST_SCHEMAS is required for the source fixture")
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        fixture(self.repo, schemas)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.name", "Pilot editor")
        git(self.repo, "config", "user.email", "example@example.org")
        git(self.repo, "add", "--", "source")
        git(self.repo, "commit", "-qm", "Published model")
        commit = git(self.repo, "rev-parse", "--verify", "HEAD").strip()
        self.baseline = SourceBaseline(1, "OpenTravel/example-model", "source", "ota2-pilot-1",
                                       commit, "pilot-1", "full")
        self.profile = json.dumps({"id": "pilot-2", "libraries": [LIBRARY]}).encode()
        self.issue = self.make_record(42, LIBRARY, "Expose change policy.")
        self.deferred = self.make_record(43, LIBRARY, "Hold a separate change.", "Deferred after review")
        self.other = "OTM/example/OtherLibrary_1_0_0.otm"
        shutil.copyfile(self.repo / "source" / LIBRARY, self.repo / "source" / self.other)
        self.unscoped = self.make_record(44, self.other, "Exclude this library.")
        source = self.repo / "source" / LIBRARY
        source.write_bytes(source.read_bytes() + b"\n")
        git(self.repo, "add", "--", "source", ".github")
        git(self.repo, "commit", "-qm", "Next edition source")
        self.candidate = git(self.repo, "rev-parse", "--verify", "HEAD").strip()
        self.prs = [
            "https://github.com/OpenTravel/example-model/pull/8",
            "https://github.com/OpenTravel/example-model/pull/9",
        ]

    def make_record(self, number, library, text, deferred_reason=None):
        issue = f"https://github.com/{SPECIFICATIONS_REPOSITORY}/issues/{number}"
        path = self.repo / record_path(number)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pack_change_record(
            issue, [{"path": f"source/{library}", "objects": ["CoreObject:SampleObject"]}],
            text, "Existing payloads remain valid.", deferred_reason=deferred_reason,
        ))
        return issue

    def draft(self, **options):
        return draft_notes(self.repo, self.baseline, self.candidate, "pilot-2", self.profile,
                           scope="incremental", **options)

    def test_scope_followups_and_deterministic_markdown(self):
        markdown, metadata = self.draft(pr_index={self.issue: [self.prs[1], self.prs[0], self.prs[0]]})
        self.assertEqual((markdown, metadata), self.draft(pr_index={self.issue: self.prs}))
        self.assertIn("Expose change policy.", markdown)
        self.assertNotIn("Hold a separate change.", markdown)
        self.assertNotIn("Exclude this library.", markdown)
        self.assertEqual(metadata["issues"], [{"url": self.issue, "prs": self.prs,
                                               "paths": [f"source/{LIBRARY}"]}])
        self.assertEqual(metadata["deferred_issues"], [{"url": self.deferred, "reason": "Deferred after review"}])
        self.assertEqual(metadata["candidate_sha"], self.candidate)
        self.assertEqual(metadata["notes_sha256"], sha256(markdown.encode()).hexdigest())
        self.assertEqual(len(metadata["warnings"]), 1)
        self.assertIn("outside the publication profile", metadata["warnings"][0])

    def test_reviewed_markdown_hash_and_missing_pr_feedback(self):
        original, provenance = self.draft()
        reviewed = original.replace("Expose change policy.", "New change policy.").encode()
        markdown, metadata = self.draft(reviewed=reviewed, draft_metadata=provenance)
        self.assertEqual(markdown.encode(), reviewed)
        self.assertEqual(metadata["notes_sha256"], sha256(reviewed).hexdigest())
        self.assertEqual(metadata["profile_sha256"], sha256(self.profile).hexdigest())
        self.assertIn("No reviewed pull request links supplied for #42", metadata["warnings"])

        with self.assertRaisesRegex(ValueError, "stale draft"):
            self.draft(reviewed=reviewed, draft_metadata={**provenance, "candidate_sha": self.baseline.commit})
        with self.assertRaisesRegex(ValueError, "original candidate and profile marker"):
            self.draft(reviewed=b"# Stale notes", draft_metadata=provenance)

    def test_preview_uses_only_pull_requests_in_its_integrated_commit(self):
        configured = self.repo / "edition-profile.json"
        configured.write_bytes(self.profile)
        github = SimpleNamespace(checkout=self.repo, baseline=self.baseline, edition="pilot-2")
        render = notes_preview(github, configured, "incremental", SPECIFICATIONS_REPOSITORY)
        report = {"candidate": {"pull": None}, "plan": [{"url": self.issue, "pulls": [
            {"url": self.prs[0], "mergeSha": self.candidate},
            {"url": self.prs[1], "mergeSha": "0" * 40},
        ]}]}
        notes = render(self.baseline.commit, self.candidate, report)
        self.assertEqual(notes["metadata"]["issues"][0]["prs"], [self.prs[0]])
        report["candidate"]["pull"] = {"number": 9}
        self.assertIsNone(render(self.baseline.commit, self.candidate, report))
