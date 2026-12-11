from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from modeler.editorial import publish_overview
from modeler.model import json_bytes


class PublicationOverviewTest(unittest.TestCase):
    def test_profile_overview_uses_the_emitted_schema_description(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            schema_dir = root / "json"
            schema_dir.mkdir()
            (schema_dir / "Sample.schema.json").write_bytes(json_bytes({"definitions": {
                "Sample": {"properties": {"Code": {"description": "A sample code."}}},
            }}))
            template = root / "overview.txt"
            template.write_text("Sample publication\n\nRequired field is {{Sample.Sample.Code|lower}}\n")
            readme = publish_overview(root, schema_dir, template, "Sample", True)
            self.assertIn("Required field is a sample code.", readme.read_text())
            self.assertIn("change-records.html", (root / "release-notes.html").read_text())
