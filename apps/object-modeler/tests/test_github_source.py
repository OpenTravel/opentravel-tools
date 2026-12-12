"""Verify an edition-tagged synthetic source through a real Git checkout."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from modeler.github_source import SourceBaseline, git, github_repository, verify_baseline


class GitHubSourceTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.checkout = Path(work.name)
        git(self.checkout, "init", "-q", "-b", "main")
        git(self.checkout, "config", "user.name", "Synthetic model author")
        git(self.checkout, "config", "user.email", "example@example.org")
        git(self.checkout, "remote", "add", "origin", "git@github.com:OpenTravel/synthetic-model.git")
        source = self.checkout / "object-model" / "source"
        source.mkdir(parents=True)
        library = source / "Example_1_0_0.otm"
        library.write_text("<Library/>", encoding="utf-8")
        git(self.checkout, "add", "--", "object-model/source")
        git(self.checkout, "commit", "-qm", "Synthetic published source")
        commit = git(self.checkout, "rev-parse", "HEAD").strip()
        git(self.checkout, "tag", "-am", "Synthetic published edition", "ota2-pilot-1")
        git(self.checkout, "update-ref", "refs/remotes/origin/next/pilot-2", commit)
        self.filename = self.checkout / "baseline.json"
        self.descriptor = {
            "version": 1, "repository": "OpenTravel/synthetic-model",
            "path": "object-model/source", "tag": "ota2-pilot-1", "commit": commit,
            "publication": "pilot-1", "scope": "full",
        }

    def baseline(self, **changes):
        self.filename.write_text(json.dumps(self.descriptor | changes), encoding="utf-8")
        return SourceBaseline.read(self.filename)

    def test_uses_pinned_tree_and_validates_integration_ref(self):
        source = self.checkout / self.descriptor["path"]
        (source / "Example_1_0_0.otm").unlink()
        (source / "Uncommitted.otm").write_text("<Library/>", encoding="utf-8")
        result = verify_baseline(self.checkout, self.baseline(), edition="pilot-2")
        self.assertEqual(result["baseline"], self.descriptor)
        self.assertEqual(result["libraries"], ["Example_1_0_0.otm"])
        self.assertEqual(result["integration"], {
            "branch": "next/pilot-2", "commit": self.descriptor["commit"],
        })

    def test_rejects_mismatched_baseline_or_remote(self):
        with self.assertRaisesRegex(ValueError, "expected"):
            verify_baseline(self.checkout, self.baseline(commit="0" * 40))
        with self.assertRaisesRegex(ValueError, "Remote origin must point"):
            verify_baseline(self.checkout, self.baseline(repository="OpenTravel/other"))
        with self.assertRaisesRegex(ValueError, "is not a directory"):
            verify_baseline(self.checkout, self.baseline(path="object-model/missing"))

    def test_rejects_missing_or_unrelated_integration_branch(self):
        with self.assertRaisesRegex(ValueError, "Fetch next/pilot-3"):
            verify_baseline(self.checkout, self.baseline(), edition="pilot-3")
        git(self.checkout, "switch", "-q", "--orphan", "unrelated")
        git(self.checkout, "commit", "-qm", "Unrelated history", "--allow-empty")
        git(self.checkout, "update-ref", "refs/remotes/origin/next/pilot-2", "HEAD")
        with self.assertRaisesRegex(ValueError, "does not descend"):
            verify_baseline(self.checkout, self.baseline(), edition="pilot-2")

    def test_rejects_malformed_descriptors(self):
        for changes in ({"version": True}, {"path": "../source"}, {"scope": "partial"},
                        {"commit": "HEAD"}, {"publication": ""}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.baseline(**changes)

    def test_requires_exact_refs_and_a_source_directory(self):
        with self.assertRaisesRegex(ValueError, "is not a directory"):
            verify_baseline(self.checkout, self.baseline(path="object-model/source/Example_1_0_0.otm"))
        commit = self.descriptor["commit"]
        git(self.checkout, "update-ref", "-d", "refs/remotes/origin/next/pilot-2")
        git(self.checkout, "update-ref", "refs/heads/refs/remotes/origin/next/pilot-2", commit)
        with self.assertRaisesRegex(ValueError, "Fetch next/pilot-2"):
            verify_baseline(self.checkout, self.baseline(), edition="pilot-2")
        git(self.checkout, "tag", "-d", "ota2-pilot-1")
        git(self.checkout, "update-ref", "refs/heads/refs/tags/ota2-pilot-1", commit)
        with self.assertRaisesRegex(ValueError, "Tag ota2-pilot-1 is unavailable"):
            verify_baseline(self.checkout, self.baseline())

    def test_ignores_replacement_objects(self):
        source = self.checkout / self.descriptor["path"]
        (source / "Example_1_0_0.otm").rename(source / "Replacement.otm")
        git(self.checkout, "add", "--", "object-model/source")
        git(self.checkout, "commit", "-qm", "Changed snapshot")
        git(self.checkout, "replace", self.descriptor["commit"], "HEAD")
        result = verify_baseline(self.checkout, self.baseline())
        self.assertEqual(result["libraries"], ["Example_1_0_0.otm"])

    def test_rejects_noncanonical_remote_ports(self):
        self.assertIsNone(github_repository("https://github.com:invalid/OpenTravel/synthetic-model"))
        self.assertIsNone(github_repository("ssh://git@github.com:2222/OpenTravel/synthetic-model"))
        self.assertEqual(github_repository("ssh://git@github.com:22/OpenTravel/synthetic-model.git"),
                         "OpenTravel/synthetic-model")
