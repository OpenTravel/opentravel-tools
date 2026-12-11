"""Exercise the packaged CLI from outside the plugin directory with synthetic inputs."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


PLUGIN = Path(__file__).resolve().parents[1]
COMMAND = PLUGIN / "scripts/otm.py"
DRAFT4 = "http://json-schema.org/draft-04/schema#"


class CliTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.authored = self.root / "authored"
        self.published = self.root / "published"
        self.authored.mkdir()
        self.published.mkdir()

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data))
        return path

    def cli(self, *args, code=0, env=None):
        environment = {key: val for key, val in os.environ.items() if not key.startswith("OTM_")}
        result = subprocess.run([sys.executable, "-B", str(COMMAND), *map(str, args)], cwd=self.root,
                                capture_output=True, text=True, env=environment | (env or {}), timeout=15)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def author(self, file, name, namespace, content, status="Final"):
        return self.write(self.authored / file, f"""<Library xmlns="urn:otm">
          <VersionScheme>OTA2</VersionScheme><Status>{status}</Status>
          <Namespace>{namespace}</Namespace><Prefix>local</Prefix><Name>{name}</Name>
          {content}</Library>""")

    def authored_fixture(self):
        self.author("Common_4_0_0.otm", "Common", "urn:shared:v4",
                    """<CoreObject name="Parent"><Summary><Element name="Name" mandatory="true"
                      type="xsd:string"/></Summary></CoreObject>""")
        self.author("CodeList_4_0_0.otm", "CodeList", "urn:shared:v4",
                    '<Enumeration_Open name="ClassCode"><Value literal="Suite"/></Enumeration_Open>')
        self.author("CodeList_5_0_0.otm", "CodeList", "urn:shared:v5",
                    '<Enumeration_Open name="ClassCode"><Value literal="Cabin"/></Enumeration_Open>')
        self.author("product/Hospitality_2_0_0.otm", "Hospitality", "urn:product:v2", """
          <Import prefix="shared" namespace="urn:shared:v4" fileHints="Common_4_0_0.otm CodeList_4_0_0.otm"/>
          <Import prefix="missing" namespace="urn:shared:v5" fileHints="CodeList_5_1_0.otm"/>
          <CoreObject name="Room"><Documentation><Description>Room classification</Description></Documentation>
            <Extension extends="shared:Parent"/>
            <Summary><Element name="ClassificationCode" type="shared:ClassCode" repeat="3"/>
            <Element name="NextCode" type="missing:ClassCode"/></Summary>
          </CoreObject>""")
        self.author("demo/Example_1_0_0.otm", "Example", "urn:demo:v1", '<CoreObject name="Room"/>')
        self.author("resources/Offers_2_0_0.otm", "Offers", "urn:rest:v2", '<Resource name="OffersResource"/>')
        self.author("services/Offers_2_0_0.otm", "Offers", "urn:soap:v2", '<Service name="OffersResource"/>')

    def rest_fixture(self):
        self.write(self.published / "Model_4_1_0.schema.json", {
            "$schema": DRAFT4, "definitions": {"FacilityID": {"type": "object",
                "required": ["@type"], "properties": {"@type": {"type": "string"},
                "child": {"$ref": "#/definitions/FacilityID"}}}},
        })
        ref = {"$ref": "Model_4_1_0.schema.json#/definitions/FacilityID"}
        self.write(self.published / "FacilityResource_1_0_0.swagger", {
            "swagger": "2.0", "info": {"version": "1.0.0"}, "consumes": ["application/json"],
            "produces": ["application/json"], "paths": {"/Facilities": {"post": {
                "operationId": "Post", "parameters": [{"in": "body", "schema": ref}],
                "responses": {"200": {"schema": ref}},
            }}},
        })
        self.write(self.published / "Offers_2_0_0.openapi", {
            "openapi": "3.0.0", "info": {"version": "2.0.0"},
            "paths": {"/Offers": {"post": {"operationId": "FindSinglePropertyOffers",
                "requestBody": {"content": {"application/json": {"schema": ref}}},
                "responses": {"201": {"content": {"application/json": {"schema": ref}}}},
            }}},
        })

    def soap_fixture(self):
        self.write(self.published / "Message.xsd", """<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"
          targetNamespace="urn:orders" xmlns:o="urn:orders" elementFormDefault="qualified">
          <xs:element name="CreateOrderRQ"><xs:complexType><xs:sequence>
            <xs:element name="OrderId" type="xs:string"/>
          </xs:sequence></xs:complexType></xs:element>
          <xs:element name="CreateOrderRS" type="xs:string"/>
          <xs:element name="Correlation" type="xs:integer"/>
        </xs:schema>""")
        self.write(self.published / "Order_5_0_0.wsdl", """<wsdl:definitions
          xmlns:wsdl="http://schemas.xmlsoap.org/wsdl/" xmlns:soap="http://schemas.xmlsoap.org/wsdl/soap/"
          xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:o="urn:orders" targetNamespace="urn:orders">
          <wsdl:types><xs:schema targetNamespace="urn:orders"><xs:include schemaLocation="Message.xsd"/></xs:schema></wsdl:types>
          <wsdl:message name="Request"><wsdl:part name="header" element="o:Correlation"/>
            <wsdl:part name="data" element="o:CreateOrderRQ"/></wsdl:message>
          <wsdl:message name="Response"><wsdl:part name="data" element="o:CreateOrderRS"/></wsdl:message>
          <wsdl:portType name="OrderPort"><wsdl:operation name="CreateOrder">
            <wsdl:input message="o:Request"/><wsdl:output message="o:Response"/>
          </wsdl:operation></wsdl:portType>
          <wsdl:binding name="OrderBinding" type="o:OrderPort"><soap:binding style="document"/>
            <wsdl:operation name="CreateOrder">
              <wsdl:input><soap:header use="literal" message="o:Request" part="header"/>
                <soap:body parts="data" use="literal"/></wsdl:input>
              <wsdl:output><soap:body parts="data" use="literal"/></wsdl:output>
            </wsdl:operation>
          </wsdl:binding>
        </wsdl:definitions>""")

    def selected_release(self):
        return ("--release", "2020A", "--publication-root", self.published)

    def test_authored_search_import_facet_and_version(self):
        self.authored_fixture()
        matches = self.cli("search", "room classification", "--authored-root", self.authored)["matches"]
        self.assertEqual(matches[0]["library"]["name"], "Hospitality")
        room = self.cli("inspect", "Room_Summary", "--library", "Hospitality@2.0.0",
                        "--authored-root", self.authored)["fields"]
        self.assertTrue(room[0]["inherited"])
        self.assertEqual(room[1]["max"], 3)
        self.assertEqual(room[1]["reference"]["target"]["library"]["path"], "CodeList_4_0_0.otm")
        self.assertEqual(room[2]["reference"]["status"], "unresolved")
        self.assertEqual(self.cli("inspect", "ClassCode", "--library", "CodeList@5.0.0",
                                  "--authored-root", self.authored)["enumeration"]["values"], ["Cabin"])

    def test_status_and_ambiguous_library(self):
        self.authored_fixture()
        root = ("--authored-root", self.authored)
        matches = self.cli("search", "Room", *root)["matches"]
        self.assertNotIn("Example", {item["library"]["name"] for item in matches})
        matches = self.cli("search", "Room", *root, "--include-drafts")["matches"]
        self.assertIn("Example", {item["library"]["name"] for item in matches})
        check = self.cli("inspect", "OffersResource", *root, "--library", "Offers@2.0.0", code=2)
        self.assertEqual(check["status"], "ambiguous")
        self.assertEqual(self.cli("inspect", "OffersResource", *root, "--library",
                                  "services/Offers_2_0_0.otm")["declaration"]["kind"], "Service")

    def test_publication_selection_and_contracts(self):
        self.authored_fixture()
        self.rest_fixture()
        args = self.selected_release()
        self.assertEqual(self.cli("search", "FacilityID", *args, "--authored-root", self.authored)["source"]["kind"],
                         "published")
        result = self.cli("inspect", "FacilityID", *args, "--library", "Model@4.1.0")
        self.assertNotIn("fields", result)
        self.assertEqual(result["schema"]["required"], ["@type"])
        result = self.cli("resolve", "POST /Facilities", *args)
        self.assertEqual(result["request"]["application/json"]["target"]["path"], "Model_4_1_0.schema.json")
        result = self.cli("resolve", "FindSinglePropertyOffers", *args)
        self.assertIn("201", result["responses"])
        self.assertEqual(self.cli("search", "Room", *args, "--authored-root", self.authored)["matches"], [])

    def test_json_uses_selected_schema_and_incomplete_is_distinct(self):
        self.rest_fixture()
        path = self.write(self.root / "payload.json", {"@type": "FacilityID"})
        original = path.read_bytes()
        args = (*self.selected_release(), "--direction", "request", "--media-type", "application/json",
                "--payload", path)
        self.assertEqual(self.cli("validate", "POST /Facilities", *args)["status"], "ok")
        self.assertEqual(path.read_bytes(), original)
        self.write(path, {})
        result = self.cli("validate", "POST /Facilities", *args, code=1)
        self.assertIn("@type", result["errors"][0]["message"])
        (self.published / "Model_4_1_0.schema.json").unlink()
        result = self.cli("validate", "POST /Facilities", *args, code=2)
        self.assertEqual(result["status"], "incomplete")
        self.assertIn("Model_4_1_0.schema.json", result["message"])

    def test_soap_body_envelope_and_headers(self):
        self.soap_fixture()
        publication = ("--publication-root", self.published, "--library", "Order_5_0_0.wsdl", "--release", "sample")
        result = self.cli("resolve", "CreateOrder", *publication)
        self.assertEqual(result["soap_binding"], "OrderBinding")
        self.assertEqual(result["messages"]["response"]["body"][0]["root"], "{urn:orders}CreateOrderRS")
        valid = '<CreateOrderRQ xmlns="urn:orders"><OrderId>1</OrderId></CreateOrderRQ>'
        payload = self.write(self.root / "order.xml", valid)
        args = (*publication, "--direction", "request", "--media-type", "text/xml", "--payload", payload)
        self.assertEqual(self.cli("validate", "CreateOrder", *args)["scope"], ["SOAP Body message schema"])
        self.write(payload, f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
                            f'<s:Header><Correlation xmlns="urn:orders">2</Correlation></s:Header>'
                            f'<s:Body>{valid}</s:Body></s:Envelope>')
        result = self.cli("validate", "CreateOrder", *args)
        self.assertIn("Declared SOAP header {urn:orders}Correlation", result["scope"])
        self.write(payload, '<Envelope xmlns="http://www.w3.org/2003/05/soap-envelope"><Body/></Envelope>')
        result = self.cli("validate", "CreateOrder", *args, code=1)
        self.assertIn("version", result["errors"][0]["message"])
        self.write(payload, '<CreateOrderRQ xmlns="urn:other"/>')
        result = self.cli("validate", "CreateOrder", *args, code=1)
        self.assertIn("Expected XML root", result["errors"][0]["message"])

    def test_unrelated_references_do_not_block_selected_messages(self):
        self.rest_fixture()
        path = self.published / "Offers_2_0_0.openapi"
        api = json.loads(path.read_text())
        api["paths"]["/Unrelated"] = {"$ref": "MissingPath.json"}
        self.write(path, api)
        release = self.selected_release()
        self.assertEqual(self.cli("resolve", "POST /Facilities", *release)["status"], "ok")
        args = (*release, "--direction", "request", "--media-type", "application/json",
                "--payload", self.write(self.root / "data.json", {"@type": "FacilityID"}))
        api["paths"]["/Offers"]["post"]["responses"]["422"] = {"$ref": "MissingError.json"}
        self.write(path, api)
        self.assertEqual(self.cli("validate", "FindSinglePropertyOffers", *args)["status"], "ok")

    def test_soap_request_does_not_require_response_and_rejects_wrapper_text(self):
        self.soap_fixture()
        schema = self.published / "Message.xsd"
        schema.write_text(schema.read_text().replace('<xs:element name="CreateOrderRS" type="xs:string"/>', ''))
        body = '<CreateOrderRQ xmlns="urn:orders"><OrderId>1</OrderId></CreateOrderRQ>'
        payload = self.write(self.root / "order.xml", body)
        args = ("--publication-root", self.published, "--direction", "request",
                "--media-type", "text/xml", "--payload", payload)
        self.assertEqual(self.cli("validate", "CreateOrder", *args)["status"], "ok")
        self.write(payload, f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
                            f'<s:Body>stray text{body}</s:Body></s:Envelope>')
        failure = self.cli("validate", "CreateOrder", *args, code=1)
        self.assertIn("whitespace", failure["errors"][0]["message"])

    def test_explicit_publication_root_overrides_environment_and_invalid_schema_is_incomplete(self):
        self.rest_fixture()
        self.authored_fixture()
        result = self.cli("search", "FacilityID", "--publication-root", self.published, env={
            "OTM_AUTHORED_ROOT": str(self.authored),
        })
        self.assertEqual(result["source"]["kind"], "published")
        self.assertTrue(result["matches"])
        schema = self.published / "Model_4_1_0.schema.json"
        data = json.loads(schema.read_text())
        data["definitions"]["FacilityID"]["type"] = "invalid-type"
        self.write(schema, data)
        payload = self.write(self.root / "bad-schema.json", {})
        result = self.cli("validate", "POST /Facilities", *self.selected_release(),
                          "--direction", "request", "--media-type", "application/json", "--payload", payload,
                          code=2)
        self.assertEqual(result["status"], "incomplete")

    def test_draft4_anchors_and_schema_reference_cycles(self):
        self.rest_fixture()
        schema = self.published / "Model_4_1_0.schema.json"
        data = json.loads(schema.read_text())
        model = data["definitions"]["FacilityID"]
        model["id"] = "#facility"
        self.write(schema, data)
        swagger = self.published / "FacilityResource_1_0_0.swagger"
        api = json.loads(swagger.read_text())
        api["paths"]["/Facilities"]["post"]["parameters"][0]["schema"] = {
            "$ref": "Model_4_1_0.schema.json#facility",
        }
        self.write(swagger, api)
        payload = self.write(self.root / "facility.json", {"@type": "FacilityID"})
        args = (*self.selected_release(), "--direction", "request", "--media-type", "application/json",
                "--payload", payload)
        self.assertEqual(self.cli("validate", "POST /Facilities", *args)["status"], "ok")
        data["definitions"]["FacilityID"] = {"id": "#facility", "$ref": "#facility"}
        self.write(schema, data)
        self.assertEqual(self.cli("validate", "POST /Facilities", *args, code=2)["status"], "incomplete")

    def test_no_fallback_to_unrelated_publication(self):
        self.rest_fixture()
        result = self.cli("resolve", "POST /Facilities", "--release", "2020A", code=2, env={
            "OTM_RELEASE": "2026A", "OTM_PUBLICATION_ROOT": str(self.published),
            "OTM_CACHE_DIR": str(self.root / "cache"),
        })
        self.assertEqual(result["status"], "source-unavailable")


if __name__ == "__main__":
    unittest.main()
