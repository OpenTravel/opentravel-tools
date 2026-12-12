"""Exercise local Modeler sync using real Git and a simulated GitHub API."""
from copy import deepcopy
from pathlib import Path
import os
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fixtures import ENTITY, LIBRARY, fixture
from modeler.github_source import SourceBaseline, git
from modeler.github_workspace import GitHubWorkspace
from modeler.traceability import SPECIFICATIONS_REPOSITORY, parse_change_record, record_path


class LocalTransport(GitHubWorkspace):
    def git_remote(self, *arguments):
        return git(self.checkout, *("transport" if argument == self.remote else argument for argument in arguments))


class GitHubWorkspaceTests(unittest.TestCase):
    def setUp(self):
        if not (schemas := os.environ.get("MODELER_TEST_SCHEMAS")):
            self.skipTest("MODELER_TEST_SCHEMAS is required for Modeler editing")
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        inputs = self.root / "input"
        inputs.mkdir()
        workspace = fixture(inputs, schemas)
        self.checkout = self.root / "checkout"
        self.remote = self.root / "remote.git"
        self.checkout.mkdir()
        git(self.root, "init", "--bare", "-q", self.remote)
        git(self.checkout, "init", "-q", "-b", "main")
        git(self.checkout, "config", "user.name", "Pilot editor")
        git(self.checkout, "config", "user.email", "editor@example.org")
        git(self.checkout, "remote", "add", "transport", self.remote)
        git(self.checkout, "remote", "add", "origin", "https://github.com/OpenTravel/example-model.git")
        shutil.copytree(workspace.source, self.checkout / "source")
        git(self.checkout, "add", "--", "source")
        git(self.checkout, "commit", "-qm", "Published synthetic models")
        sha = git(self.checkout, "rev-parse", "--verify", "HEAD").strip()
        git(self.checkout, "tag", "ota2-pilot-1")
        git(self.checkout, "push", "transport", "HEAD:refs/heads/next/pilot-2")
        self.baseline = SourceBaseline(1, "OpenTravel/example-model", "source", "ota2-pilot-1",
                                       sha, "pilot-1", "full")
        self.schemas = schemas
        self.first_work = self.root / "editor-first"
        self.project = self.make_project(self.first_work)
        self.user = {"login": "pilot", "id": 42}
        self.issue = {
            "state": "open", "title": "Clarify the sample object",
            "html_url": f"https://github.com/{SPECIFICATIONS_REPOSITORY}/issues/42",
            "assignees": [self.user], "milestone": {"title": "pilot-2"},
        }
        self.prs = []
        self.comments = []
        self.fail_pr_once = False
        self.gh = patch("modeler.github_workspace.gh", self.mock_gh).start()
        self.addCleanup(patch.stopall)

    def make_project(self, work):
        return LocalTransport(self.checkout, self.baseline, "pilot-2", work, self.schemas)

    def mock_gh(self, *arguments, payload=None):
        command = " ".join(arguments)
        if command == "api user":
            return self.user
        if command.endswith("/issues/42"):
            return self.issue
        if "/pulls" in command:
            if "--method POST" in command:
                if self.fail_pr_once:
                    self.fail_pr_once = False
                    raise ValueError("GitHub request interrupted")
                pr = {"html_url": "https://github.com/OpenTravel/example-model/pull/7", **payload}
                self.prs.append(pr)
                return pr
            return self.prs
        if command.endswith("/comments"):
            return [self.comments]
        if "/comments" in command and "--method POST" in command:
            comment = {**payload, "user": deepcopy(self.user)}
            self.comments.append(comment)
            return comment
        self.fail(command)

    def annotate(self, message):
        workspace = self.project.workspace
        workspace.annotate(LIBRARY, f"CoreObject:{ENTITY}", [], message, [],
                           workspace.digest(LIBRARY))

    def topic_head(self):
        return git(self.remote, "rev-parse", "--verify", "refs/heads/modeler/pilot-2/issue-42").strip()

    def test_push_retry_followup_and_handoff(self):
        opened = self.project.open(42)
        self.assertEqual(opened["base"], self.baseline.commit)
        self.annotate("Clarify the identifier")
        self.fail_pr_once = True
        with self.assertRaisesRegex(ValueError, "interrupted"):
            self.project.sync("Clarify identifiers", "Documentation only", [])
        first = self.topic_head()
        self.project = self.make_project(self.first_work)
        self.project.open(42)

        status = self.project.sync("Clarify identifiers", "Documentation only", [])
        self.assertEqual(status["head"], first)
        self.assertTrue(self.prs[0]["draft"])
        self.assertEqual(self.prs[0]["base"], "next/pilot-2")
        self.assertEqual(len(self.comments), 1)
        self.assertEqual(self.project.workspace.edited(), [])
        record = parse_change_record(git(self.remote, "show", f"{first}:{record_path(42)}"))
        self.assertEqual(record["libraries"], [{"path": f"source/{LIBRARY}", "objects": [f"CoreObject:{ENTITY}"]}])

        self.annotate("Clarify the identifier twice")
        self.project.sync("Clarify identifiers", "Documentation only", [])
        second = self.topic_head()
        self.assertNotEqual(first, second)
        self.assertEqual(len(self.prs), 1)
        self.assertEqual(len(self.comments), 1)
        self.assertEqual(git(self.checkout, "rev-parse", "--verify", "HEAD").strip(), self.baseline.commit)

        self.user = {"login": "successor", "id": 99}
        self.issue["assignees"] = [self.user]
        self.project = self.make_project(self.root / "editor-successor")
        resumed = self.project.open(42)
        self.assertEqual(resumed["head"], second)
        self.assertIn(b"Clarify the identifier twice", self.project.workspace.data(LIBRARY))

    def test_rejects_stale_future_branch_without_losing_draft(self):
        self.project.open(42)
        self.annotate("Keep this local change")
        git(self.checkout, "commit", "--allow-empty", "-qm", "Bump future release branch")
        git(self.checkout, "push", "transport", "HEAD:refs/heads/next/pilot-2")
        with self.assertRaisesRegex(ValueError, "Local edits are saved"):
            self.project.sync("Clarify identifiers", "Documentation only", [])
        self.assertIn(b"Keep this local change", self.project.workspace.data(LIBRARY))
        self.assertEqual(self.prs, [])

    def test_retry_keeps_draft_edits_made_after_pending_push(self):
        self.project.open(42)
        self.annotate("First submitted draft")
        self.fail_pr_once = True
        with self.assertRaisesRegex(ValueError, "interrupted"):
            self.project.sync("First note", "Documentation only", [])
        self.annotate("Unsubmitted follow-up")
        self.project.sync("First note", "Documentation only", [])
        self.assertIn(b"First submitted draft", self.project.workspace.data(LIBRARY, baseline=True))
        self.assertIn(b"Unsubmitted follow-up", self.project.workspace.data(LIBRARY))
        self.assertEqual(self.project.workspace.edited(), [LIBRARY])
        self.project.sync("Follow-up note", "Documentation only", [])
        self.assertIn(b"Unsubmitted follow-up", self.project.workspace.data(LIBRARY, baseline=True))
        self.assertEqual(self.project.workspace.edited(), [])
