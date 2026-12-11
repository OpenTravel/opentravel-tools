from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from modeler.model import TOOL
from modeler.occurrences import Bound, enforce_bounds
from modeler.quality import load_json


class ExplicitOccurrenceTest(TestCase):
    def test_normalizes_only_configured_fields_across_embedded_and_standalone_contracts(self):
        with TemporaryDirectory(dir=TOOL) as scratch:
            root = Path(scratch)
            xsd = root / "Test_6_0_0.xsd"
            xsd.write_text("""<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"
                targetNamespace="urn:test">
                <xs:complexType name="Object"><xs:sequence>
                <xs:element name="Selected" maxOccurs="unbounded" minOccurs="0"/>
                <xs:element name="Another" maxOccurs="unbounded" minOccurs="0"/>
                </xs:sequence></xs:complexType>
                </xs:schema>""")
            schema = '{"Object":{"x-otm-entity":{"EntityName":"Object"},"properties":' \
                     '{"Selected":{"type":"array"},"Another":{"type":"array"}}}}'
            (root / "Test_6.schema.json").write_text('{"definitions":' + schema + '}')
            (root / "Test.defs.openapi").write_text('{"components":{"schemas":' + schema + '}}')
            result, = enforce_bounds(root, [Bound("Test_6_0_0", "urn:test", "Object", "Selected", 10000)])
            self.assertEqual(len(result["json"]), 2)
            self.assertIn('name="Selected" maxOccurs="10000"', xsd.read_text())
            self.assertIn('name="Another" maxOccurs="unbounded"', xsd.read_text())
            result = load_json(root / "Test.defs.openapi")["components"]["schemas"]["Object"]["properties"]
            self.assertEqual(result["Selected"]["maxItems"], 10000)
            self.assertNotIn("maxItems", result["Another"])
