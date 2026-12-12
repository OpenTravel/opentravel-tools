"""Check acceptance independently from technical conformance."""
import os
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from modeler.assessment import (
    assess_issues, build_assessment, candidate_issues, digest, fingerprint, human_decision,
)
from modeler.git_snapshot import materialize_tree, require_ancestor, tracked_blob
from modeler.model import json_bytes
from modeler.quality import inspect, load_json

from fixtures import LIBRARY, fixture

ISSUE = "https://github.com/OpenTravel/opentravel-specifications/issues/12"
CANDIDATE = "a" * 40


class AssessmentTest(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.publication = self.root / "publication"
        self.publication.mkdir()

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(json_bytes(data))
        return path

    def test_valid_contract_can_fail_original_business_scenario(self):
        self.write(self.publication / "offer.schema.json", {
            "$schema": "http://json-schema.org/draft-04/schema#",
            "type": "object",
            "properties": {"currency": {"type": "string"}},
            "required": ["currency"],
        })
        self.write(self.publication / "offer.json", {"currency": "USD"})
        self.write(self.publication / "example-manifest.json", [
            {"schema": "offer.schema.json", "example": "offer.json", "definition": ""},
        ])
        quality = inspect(self.publication)
        self.assertEqual(quality["errors"], {})
        self.assertEqual(quality["checks"]["Designated examples"]["checked"], 1)
        issues = assess_issues(self.publication, [{
            "issue": ISSUE,
            "scenarios": [
                {"id": "currency", "expectation": "The offer uses EUR", "checks": [
                    {"artifact": "offer.json", "pointer": "/currency", "equals": "EUR"},
                ]},
                {"id": "missing", "expectation": "A second offer uses EUR", "checks": [
                    {"artifact": "missing.json", "pointer": "/currency", "equals": "EUR"},
                ]},
            ],
        }], {ISSUE})
        self.assertEqual([scenario["status"] for scenario in issues[0]["scenarios"]],
                         ["unmet", "unverified"])
        self.assertEqual(issues[0]["scenarios"][0]["checks"][0]["actual"], "USD")
        self.assertEqual(assess_issues(self.publication, [], {ISSUE}), [{"issue": ISSUE, "scenarios": []}])

    def test_constituent_files_and_approval_are_pinned(self):
        asset = self.write(self.publication / "offer.json", {"currency": "EUR"})
        assessment = {
            "version": 1, "candidate_sha": CANDIDATE,
            "inputs": {"publication_sha256": fingerprint(self.publication)},
            "technical": {"authored": {"checked": 1, "errors": []}, "dependencies": [],
                          "generation_error": None, "publication": {"errors": {}}, "compatibility": {}},
            "issues": [{"issue": ISSUE, "scenarios": [{"id": "currency", "status": "unverified"}]}],
        }
        report = self.write(self.root / "assessment.json", assessment)
        approval = {"version": 1, "assessment_sha256": digest(report), "reviewer": "reviewer",
                    "approved": True, "issues": {ISSUE: {
                        "currency": {"status": "met", "evidence": "Manual check of currency evidence"},
                    }}}
        with patch("modeler.assessment.inspect", return_value={"release_gate": "PASS"}):
            self.assertEqual(human_decision(report, approval, self.publication, CANDIDATE)["release_gate"], "PASS")

        different = human_decision(report, approval, self.publication, "b" * 40)
        self.assertIn("Evidence belongs to a different candidate commit", different["reasons"])

        self.write(asset, {"currency": "USD"})
        changed = human_decision(report, approval, self.publication, CANDIDATE)
        self.assertIn("Publication bytes do not match the reviewed evidence", changed["reasons"])

        assessment["candidate_sha"] = "b" * 40
        self.write(report, assessment)
        stale = human_decision(report, approval, self.publication, CANDIDATE)
        self.assertIn("Human approval is missing or belongs to different evidence", stale["reasons"])

    def test_unmet_or_undocumented_scenarios_hold_even_with_human_signoff(self):
        self.write(self.publication / "offer.json", {"currency": "USD"})
        report = self.write(self.root / "assessment.json", {
            "version": 1, "candidate_sha": CANDIDATE,
            "inputs": {"publication_sha256": fingerprint(self.publication)},
            "technical": {"authored": {"checked": 1, "errors": []}, "dependencies": [],
                          "generation_error": None, "publication": {"errors": {}}, "compatibility": {}},
            "issues": [{"issue": ISSUE, "scenarios": [{"id": "currency", "status": "unmet"}]},
                       {"issue": ISSUE + "3", "scenarios": []}],
        })
        approval = {"version": 1, "assessment_sha256": digest(report), "reviewer": "reviewer",
                    "approved": True, "issues": {ISSUE: {
                        "currency": {"status": "met", "evidence": "Asserted approval"},
                    }}}
        decision = human_decision(report, approval, self.publication, CANDIDATE)
        self.assertEqual(decision["release_gate"], "HOLD")
        self.assertIn(f"{ISSUE} scenario currency is unresolved", decision["reasons"])
        self.assertIn(f"Missing acceptance criteria for {ISSUE}3", decision["reasons"])

    def test_assessment_inputs_come_from_pinned_commit(self):
        repo = self.root / "repo"
        repo.mkdir()

        def git(*args):
            return run(["git", "-C", str(repo), *args], capture_output=True, check=True, text=True).stdout.strip()

        git("init", "--quiet")
        original = self.write(repo / "model" / "library.otm", {"version": 1})
        args = ["-c", "user.name=OpenTravel Test", "-c", "user.email=tests@example.org"]
        git("add", "model")
        git(*args, "commit", "--quiet", "-m", "baseline")
        baseline = git("rev-parse", "HEAD")
        self.write(original, {"version": 2})
        self.write(repo / ".github" / "model-changes" / "12.json", {"version": 1, "issue": ISSUE})
        git("add", ".")
        git(*args, "commit", "--quiet", "-m", "candidate")
        candidate = git("rev-parse", "HEAD")
        self.write(original, {"version": 3})
        self.assertEqual(candidate_issues(repo, baseline, candidate), {ISSUE})
        snapshot = materialize_tree(repo, candidate, self.root / "snapshot", root="model")
        self.assertEqual((snapshot / "library.otm").read_bytes(), json_bytes({"version": 2}))
        self.assertEqual(tracked_blob(repo, candidate, "model/library.otm"), json_bytes({"version": 2}))
        require_ancestor(repo, baseline, candidate)
        with self.assertRaisesRegex(ValueError, "must descend"):
            require_ancestor(repo, candidate, baseline)

        (repo / ".gitattributes").write_text("model/library.otm export-ignore\n")
        git("add", ".gitattributes", "model/library.otm")
        git(*args, "commit", "--quiet", "-m", "attributes")
        latest = git("rev-parse", "HEAD")
        snapshot = materialize_tree(repo, latest, self.root / "attributes", root="model")
        self.assertEqual((snapshot / "library.otm").read_bytes(), json_bytes({"version": 3}))
        git("replace", baseline, latest)
        snapshot = materialize_tree(repo, baseline, self.root / "replaced", root="model")
        self.assertEqual((snapshot / "library.otm").read_bytes(), json_bytes({"version": 1}))
        self.assertEqual(tracked_blob(repo, baseline, "model/library.otm"), json_bytes({"version": 1}))


    def test_build_combines_authored_contract_and_acceptance_evidence(self):
        configured = os.environ.get("MODELER_TEST_SCHEMAS")
        if not configured:
            self.skipTest("Supply MODELER_TEST_SCHEMAS for an authored candidate build")
        schemas = Path(configured)
        repo = self.root / "repo"
        repo.mkdir()
        model = repo / "model"
        model.mkdir()
        source = fixture(model, schemas).source

        def git(*args):
            return run(["git", "-C", str(repo), *args], capture_output=True, check=True, text=True).stdout.strip()

        git("init", "--quiet")
        options = ["-c", "user.name=OpenTravel Test", "-c", "user.email=tests@example.org"]
        git("add", "model/source")
        git(*options, "commit", "--quiet", "-m", "baseline")
        baseline = git("rev-parse", "HEAD")
        library = source / LIBRARY
        library.write_bytes(library.read_bytes().replace(b"Identifier", b"Currency"))
        self.write(repo / ".github" / "model-changes" / "12.json", {"version": 1, "issue": ISSUE})
        git("add", "model/source", ".github/model-changes")
        git(*options, "commit", "--quiet", "-m", "candidate")
        candidate = git("rev-parse", "HEAD")
        criteria = self.write(self.root / "criteria.json", {
            "version": 1, "baseline_sha": baseline, "candidate_sha": candidate,
            "issues": [{"issue": ISSUE, "scenarios": [
                {"id": "currency", "expectation": "The offer uses EUR.", "checks": [
                    {"artifact": "offer.json", "pointer": "/currency", "equals": "EUR"},
                ]},
            ]}],
        })
        profile = self.write(self.root / "profile.json", {"id": "TEST", "libraries": [LIBRARY]})
        jars = self.root / "compiler"
        jars.mkdir()
        (jars / "schema-compiler-cli-test.jar").write_bytes(b"fixture compiler identity")
        baseline_schema = {"$schema": "http://json-schema.org/draft-04/schema#", "type": "object"}
        self.write(self.publication / "offer.schema.json", baseline_schema)

        def compiler(workspace, output, label, selected, libraries, compiler, **options):
            self.assertEqual(libraries, [LIBRARY])
            self.assertIn(b"Currency", workspace.data(LIBRARY))
            self.write(output / "offer.schema.json", baseline_schema)
            self.write(output / "offer.json", {"currency": "USD"})

        output = self.root / "assessment"
        with patch("modeler.assessment.build_release", side_effect=compiler), patch(
                "modeler.assessment.inspect", side_effect=lambda directory, **kwargs: inspect(directory)):
            report = build_assessment(repo, "model/source", baseline, candidate, profile, jars,
                                      schemas, self.publication, criteria, output)
        self.assertEqual(load_json(output / "assessment.json"), report)
        self.assertEqual(report["technical"]["authored"], {"checked": 1, "errors": []})
        self.assertEqual(report["technical"]["publication"]["errors"], {})
        self.assertEqual(report["technical"]["compatibility"]["normalized_contract_matches"], 1)
        self.assertEqual(report["issues"][0]["scenarios"][0]["status"], "unmet")
        self.assertEqual(report["inputs"]["model_diff_sha256"], digest(output / "model-diff.json"))
        self.assertEqual(report["release_gate"], "HOLD")
