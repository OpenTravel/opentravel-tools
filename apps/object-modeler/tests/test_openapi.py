"""Conformance tests for both of the legacy compiler's OpenAPI layouts."""
from copy import deepcopy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fixtures import fixture
from jsonschema import Draft202012Validator, Draft4Validator

from modeler.model import SCHEMAS, json_bytes
from modeler.publication import compatibility_export
from modeler.quality import inspect, load_json
from modeler.release import build_release


EXTERNAL_SCHEMA = {
    "$schema": "http://json-schema.org/draft-04/schema#",
    "definitions": {"Rate": {"type": "number", "minimum": 0, "exclusiveMinimum": True}},
}
PAYLOAD = {"nullable": True, "exclusiveMinimum": False, "$ref": "literal data"}
API_PATH = "openapi/Rates/v1_0_0/Rates.openapi"
EMBEDDED_PATH = "openapi/Rates/Rates.defs.openapi"


def api(reference):
    return {
        "openapi": "3.0.0",
        "info": {"title": "Rates", "version": "1.0.0"},
        "paths": {"/rates/{code}": {"get": {
            "operationId": "getRate",
            "parameters": [
                {"name": "code", "in": "path", "required": True, "schema": {"type": "string"}},
                {"name": "limit", "in": "query", "schema": {
                    "type": "integer", "minimum": 0, "exclusiveMinimum": True,
                    "maximum": 5, "exclusiveMaximum": False, "nullable": True,
                }},
            ],
            "responses": {"200": {"description": "Rate", "content": {
                "application/json": {
                    "schema": {"$ref": reference}, "example": deepcopy(PAYLOAD),
                },
            }}},
        }}},
    }


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json_bytes(data))


def compiler_output(root):
    write(root / API_PATH, api("Rates_1_Trim.schema.json#/definitions/Rate"))
    write(root / API_PATH.replace("Rates.openapi", "Rates_1_Trim.schema.json"), EXTERNAL_SCHEMA)
    embedded = api("#/components/schemas/Rate")
    embedded["components"] = {"schemas": {
        "Rate": {"type": "number", "minimum": 0, "exclusiveMinimum": True},
        "Record": {"properties": {"nullable": {"type": "string", "nullable": True}},
                   "discriminator": {"propertyName": "@type"}},
        "Base": {"properties": {"@type": {"type": "string"}}, "required": ["@type"],
                 "discriminator": {"propertyName": "@type"}},
        "Child": {"allOf": [{"$ref": "#/components/schemas/Base"}]},
    }}
    write(root / EMBEDDED_PATH, embedded)
    swagger = {
        "swagger": "2.0", "info": {"title": "Rates", "version": "1.0.0"},
        "paths": {"/rates": {"get": {"responses": {"200": {"description": "OK"}}}}},
    }
    write(root / "swagger/Rates.swagger", swagger)


class OpenAPIExportTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = fixture(self.root, Path(os.environ.get("MODELER_TEST_SCHEMAS", SCHEMAS)))

    def test_compatibility_export_validates_and_preserves_both_layouts(self):
        reference = self.root / "reference"
        output = self.root / "output"
        compiler_output(reference)
        before = {file.relative_to(reference): file.read_bytes()
                  for file in reference.rglob("*") if file.is_file()}
        _, report = compatibility_export(self.workspace, reference, output)
        self.assertEqual({}, report["errors"])
        self.assertEqual({"checked": 3, "failed": 0}, report["checks"]["API conformance"])
        for path, content in before.items():
            self.assertEqual(content, (reference / path).read_bytes())
        for name in (API_PATH, EMBEDDED_PATH):
            with self.subTest(name=name):
                document = load_json(output / name)
                self.assertEqual("3.2.1", document["openapi"])
                self.assertEqual("1.0.0", document["info"]["version"])
                get_rate = document["paths"]["/rates/{code}"]["get"]
                limit = get_rate["parameters"][1]["schema"]
                self.assertEqual({"type": ["integer", "null"], "exclusiveMinimum": 0, "maximum": 5}, limit)
                validator = Draft202012Validator(limit)
                self.assertTrue(validator.is_valid(None))
                self.assertTrue(validator.is_valid(5))
                self.assertFalse(validator.is_valid(0))
                self.assertFalse(validator.is_valid(6))
                media = get_rate["responses"]["200"]["content"]["application/json"]
                self.assertEqual(PAYLOAD, media["example"])
        embedded = load_json(output / EMBEDDED_PATH)["components"]["schemas"]
        self.assertEqual({"type": "number", "exclusiveMinimum": 0}, embedded["Rate"])
        self.assertEqual({"type": ["string", "null"]}, embedded["Record"]["properties"]["nullable"])
        self.assertEqual({"propertyName": "@type"}, embedded["Record"]["x-otm-discriminator"])
        self.assertNotIn("discriminator", embedded["Record"])
        self.assertEqual({"propertyName": "@type"}, embedded["Base"]["discriminator"])
        external = output / API_PATH.replace("Rates.openapi", "Rates_1_Trim.schema.json")
        self.assertEqual(EXTERNAL_SCHEMA, load_json(external))
        self.assertFalse(Draft4Validator(load_json(external)["definitions"]["Rate"]).is_valid(0))
        self.assertEqual(before[Path("swagger/Rates.swagger")],
                         (output / "swagger/Rates.swagger").read_bytes())

    def test_source_publication_validates_json_and_xml_profile_api_artifacts(self):
        compiler = self.root / "compiler"
        compiler.mkdir()
        (compiler / "schema-compiler-cli-fixture.jar").touch()

        def launch(_jars, _project, _work, destination, _flags):
            compiler_output(destination)
            return "Synthetic compiler output."

        output = self.root / "publication"
        with patch("modeler.release.launch", side_effect=launch):
            result, _, _ = build_release(self.workspace, output, "Sample", (), None, compiler,
                                         branches=["OTM/example"])
        self.assertEqual({}, result["errors"])
        self.assertEqual({"checked": 6, "failed": 0}, result["checks"]["API conformance"])
        apis = list(output.rglob("*.openapi"))
        self.assertEqual(4, len(apis))
        self.assertEqual({"3.2.1"}, {load_json(path)["openapi"] for path in apis})

    def test_invalid_api_is_rejected_before_export_becomes_visible(self):
        reference = self.root / "reference"
        output = self.root / "output"
        compiler_output(reference)
        path = reference / API_PATH
        document = load_json(path)
        document["info"].pop("title")
        write(path, document)
        with self.assertRaisesRegex(ValueError, r"Rates\.openapi \(API conformance\)"):
            compatibility_export(self.workspace, reference, output)
        self.assertFalse(output.exists())
        self.assertEqual("3.0.0", load_json(path)["openapi"])

    def test_invalid_transitive_api_reference_blocks_export(self):
        reference = self.root / "reference"
        compiler_output(reference)
        schema = deepcopy(EXTERNAL_SCHEMA)
        schema["definitions"]["Rate"] = {"$ref": "missing.schema.json#/definitions/Rate"}
        write(reference / API_PATH.replace("Rates.openapi", "Rates_1_Trim.schema.json"), schema)
        with self.assertRaisesRegex(ValueError, r"Rates_1_Trim\.schema\.json.*missing\.schema\.json"):
            compatibility_export(self.workspace, reference, self.root / "output")

    def test_quality_checks_spec_structure_schema_dialect_and_semantics(self):
        def change(document, case):
            operation = document["paths"]["/rates/{code}"]["get"]
            if case == "bad embedded schema":
                document["components"]["schemas"]["Rate"]["exclusiveMinimum"] = True
            elif case == "missing API title":
                document["info"].pop("title")
            elif case == "missing path parameter":
                operation["parameters"].pop(0)
            elif case == "duplicate operation ID":
                document["paths"]["/other-rates/{id}"] = deepcopy(document["paths"]["/rates/{code}"])
                document["paths"]["/other-rates/{id}"]["get"]["parameters"][0]["name"] = "id"
            elif case == "standalone discriminator":
                document["components"]["schemas"]["Rate"]["discriminator"] = {"propertyName": "@type"}

        reference = self.root / "reference"
        output = self.root / "output"
        compiler_output(reference)
        compatibility_export(self.workspace, reference, output)
        file = output / EMBEDDED_PATH
        document = load_json(file)
        for case, expected in [
            ("bad embedded schema", "number"),
            ("missing API title", "title"),
            ("missing path parameter", "Path parameter"),
            ("duplicate operation ID", "is not unique"),
            ("standalone discriminator", "discriminator requires schema composition"),
        ]:
            with self.subTest(case=case):
                invalid = deepcopy(document)
                change(invalid, case)
                write(file, invalid)
                report = inspect(output)
                findings = report["errors"]["API conformance"]
                self.assertTrue(any(finding["file"] == EMBEDDED_PATH and expected in finding["message"]
                                    for finding in findings), findings)

    def test_quality_checks_openapi_32_query_operations(self):
        versioned = api("#/components/schemas/Rate")
        versioned["openapi"] = "3.2.1"
        versioned["jsonSchemaDialect"] = "https://spec.openapis.org/oas/3.2/dialect/2026-02-26"
        versioned["components"] = {"schemas": {"Rate": {"type": "number"}}}
        path = versioned["paths"]["/rates/{code}"]
        query = path["query"] = path.pop("get")
        query["parameters"].pop(1)
        file = self.root / "query.openapi"
        write(file, versioned)
        self.assertEqual({}, inspect(self.root)["errors"])
        query["parameters"].clear()
        write(file, versioned)
        findings = inspect(self.root)["errors"]["API conformance"]
        self.assertIn("Path parameter", findings[0]["message"])
