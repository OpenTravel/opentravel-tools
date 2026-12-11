from hashlib import sha256
import os
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch as mock_patch

from fixtures import ENTITY, LIBRARY, fixture
from modeler.compile import compile_preview
from modeler.model import SCHEMAS, compare, description, member, path_node, text
from modeler.quality import load_json
from modeler.release import build_release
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
        self.assertIn(("diff --git a/" + version).encode(), patch(self.workspace))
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

    def test_review_patch_applies_to_crlf_source(self):
        path = self.workspace.source / LIBRARY
        original = path.read_bytes().rstrip(b"\n").replace(b"\n", b"\r\n")
        path.write_bytes(original)
        self.workspace.annotate(LIBRARY, ENTITY, [], "Updated annotation.", [], self.workspace.digest(LIBRARY))
        patch_file = self.root / "review.patch"
        patch_file.write_bytes(patch(self.workspace))
        run(["git", "init", "-q"], cwd=self.workspace.source, check=True)
        run(["git", "apply", str(patch_file)], cwd=self.workspace.source, check=True, capture_output=True)
        self.assertEqual(self.workspace.data(LIBRARY), path.read_bytes())

    def test_review_patch_applies_to_nested_specifications_source(self):
        checkout = self.root / "specifications"
        source_directory = Path("object-model/OTA2.0/source")
        family = checkout / source_directory.parent
        family.mkdir(parents=True)
        workspace = fixture(family, self.workspace.schemas)
        workspace.annotate(LIBRARY, ENTITY, [], "Updated annotation.", [], workspace.digest(LIBRARY))
        workspace.add_note({
            "library": LIBRARY, "entity": ENTITY, "title": "Annotation update",
            "use_case": "Explain the identifier used by this object.",
            "links": ["https://example.org/issues/1"], "examples": [],
        })

        patch_file = self.root / "nested-review.patch"
        patch_file.write_bytes(patch(workspace))
        run(["git", "init", "-q"], cwd=checkout, check=True)
        directory = f"--directory={source_directory.as_posix()}"
        run(["git", "apply", "--check", directory, str(patch_file)], cwd=checkout, check=True, capture_output=True)
        run(["git", "apply", directory, str(patch_file)], cwd=checkout, check=True, capture_output=True)

        self.assertEqual(workspace.data(LIBRARY), (checkout / source_directory / LIBRARY).read_bytes())
        edit_notes = workspace.work / "modeler-changes.json"
        self.assertEqual(edit_notes.read_bytes(), (checkout / source_directory / edit_notes.name).read_bytes())

    def test_publication_uses_the_revision_sent_to_the_compiler(self):
        self.workspace.annotate(LIBRARY, ENTITY, [], "Before compiler launch.", [], self.workspace.digest(LIBRARY))
        compiler = self.root / "compiler"
        compiler.mkdir()
        (compiler / "schema-compiler-cli-test.jar").write_bytes(b"test fixture")
        output = self.root / "release"
        staged_digests = []

        def launch(_jars, project, _work, destination, _flags):
            staged = project.parent / "libraries" / LIBRARY
            staged_digests.append(sha256(staged.read_bytes()).hexdigest())
            self.workspace.annotate(LIBRARY, ENTITY, [], "Changed during export.", [], self.workspace.digest(LIBRARY))
            destination.mkdir()
            return "Synthetic compiler output."

        with mock_patch("modeler.release.launch", side_effect=launch):
            build_release(self.workspace, output, "Sample", (), None, compiler, branches=["OTM/example"])
        manifest = load_json(output / "manifest.json")
        self.assertEqual([manifest["inputs"]["editable_source"][LIBRARY]] * 2, staged_digests)
        docs = next(output.rglob(f"{ENTITY}.html")).read_text()
        self.assertIn("Before compiler launch.", docs)
        self.assertNotIn("Changed during export.", docs)
        self.assertNotEqual(self.workspace.digest(LIBRARY), staged_digests[0])
