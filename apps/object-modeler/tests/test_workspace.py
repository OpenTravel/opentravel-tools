import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fixtures import ENTITY, LIBRARY, fixture
from modeler.compile import compile_preview
from modeler.model import SCHEMAS, compare, description, member, path_node, text
from modeler.quality import load_json
from modeler.review import patch
from modeler.scope import branch_selection, dependency_closure


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        schemas = Path(os.environ.get("MODELER_TEST_SCHEMAS", SCHEMAS))
        self.workspace = fixture(self.root, schemas)

    def test_annotation_preserves_contract_and_rejects_an_old_revision(self):
        original = self.workspace.data(LIBRARY, baseline=True)
        before, digest = self.workspace.snapshot(LIBRARY)
        path = [("Summary", "", 0), ("Element", "Identifier", 0)]
        self.workspace.annotate(LIBRARY, ENTITY, path, "A sample identifier.",
                                ["https://example.org/issues/1"], digest)
        after = self.workspace.read(LIBRARY)
        self.assertEqual("A sample identifier.", description(path_node(member(after, ENTITY), path)))
        self.assertTrue(compare(before, after))
        self.assertEqual([], compare(before, after, ignore_docs=True))
        self.assertEqual(original, self.workspace.data(LIBRARY, baseline=True))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.workspace.annotate(LIBRARY, ENTITY, path, "Stale edit.", [], digest)

    def test_branch_versions_and_patch(self):
        version = self.workspace.fork(LIBRARY, "1.1.0")
        self.assertEqual("Draft", text(self.workspace.read(version), "Status"))
        self.assertEqual("ExampleLibrary_1_0_0.otm", text(self.workspace.read(version), "PreviousVersionLocation"))
        selection = branch_selection(self.workspace, ["OTM/example"])
        self.assertEqual([version], selection)
        self.assertEqual({LIBRARY, version}, set(dependency_closure(self.workspace, selection)[0]))
        self.assertIn("diff --git a/" + version, patch(self.workspace))
        with self.assertRaises(ValueError):
            self.workspace.read("../ExampleLibrary_1_0_0.otm")

    def test_preview_compiles_linked_example(self):
        self.workspace.add_note({
            "library": LIBRARY, "entity": ENTITY, "title": "Sample note",
            "use_case": "Pass an identifier through a sample workflow.",
            "links": ["https://example.org/issues/1"],
            "examples": [{"name": "sample", "value": {"Identifier": "example"}}],
        })
        output = self.root / "output"
        report = compile_preview(self.workspace, [(LIBRARY, ENTITY)], output)
        self.assertEqual({}, report["errors"])
        self.assertEqual({"checked": 1, "failed": 0}, report["checks"]["Designated examples"])
        self.assertEqual("HOLD", report["release_gate"])
        schema = load_json(output / "json/ExampleLibrary_1_0_0.schema.json")
        self.assertEqual(["Identifier"], schema["definitions"][ENTITY]["required"])
        self.assertTrue((output / "manifest.json").is_file())
