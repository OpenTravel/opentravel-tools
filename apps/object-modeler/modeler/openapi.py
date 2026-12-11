"""Upgrade compiler-generated OpenAPI descriptions and validate their JSON."""
from functools import lru_cache
from importlib.resources import files
import json
import re

from jsonschema import Draft202012Validator
from openapi_spec_validator import OpenAPIV32SpecValidator
from openapi_spec_validator.validation.keywords import KeywordValidator
from referencing import Registry, Resource

VERSION = "3.2.1"
SCHEMA_ID = "https://spec.openapis.org/oas/3.2/schema-base/2026-11-12"

# Structural fields containing OpenAPI objects. Instance data (including default
# values, examples, and vendor metadata) is deliberately outside this traversal.
HTTP_METHODS = "get put post delete options head patch trace query".split()
API_FIELDS = {
    "document": {"paths": "*path", "webhooks": "*path", "components": "components"},
    "components": {
        "schemas": "*schema", "parameters": "*parameter", "headers": "*parameter",
        "responses": "*response", "requestBodies": "*request", "examples": "*example",
        "callbacks": "*callback", "links": "*link", "pathItems": "*path",
        "mediaTypes": "*media", "securitySchemes": "*security",
    },
    "path": {**dict.fromkeys(HTTP_METHODS, "operation"),
             "additionalOperations": "*operation", "parameters": "+parameter"},
    "operation": {"parameters": "+parameter", "requestBody": "request",
                  "responses": "*response", "callbacks": "*callback"},
    "request": {"content": "*media"},
    "response": {"headers": "*parameter", "content": "*media", "links": "*link"},
    "parameter": {"schema": "schema", "content": "*media", "examples": "*example"},
    "media": {"schema": "schema", "itemSchema": "schema", "examples": "*example",
              "encoding": "*encoding", "prefixEncoding": "+encoding", "itemEncoding": "encoding"},
    "encoding": {"headers": "*parameter", "encoding": "*encoding",
                 "prefixEncoding": "+encoding", "itemEncoding": "encoding"},
}
SCHEMA_FIELDS = {
    **dict.fromkeys(("properties", "patternProperties", "$defs", "definitions",
                     "dependentSchemas"), "*schema"),
    **dict.fromkeys(("allOf", "anyOf", "oneOf", "prefixItems"), "+schema"),
    **dict.fromkeys(("not", "if", "then", "else", "items", "contains", "propertyNames",
                     "additionalProperties", "unevaluatedProperties", "unevaluatedItems",
                     "contentSchema"), "schema"),
}


def nodes(value, kind="document"):
    """Yield the actual API and Schema Objects in an OpenAPI document."""
    if kind.startswith("*"):
        if isinstance(value, dict):
            for name, child in value.items():
                if kind != "*response" or not name.startswith("x-"):
                    yield from nodes(child, kind[1:])
        return
    if kind.startswith("+"):
        if isinstance(value, list):
            for child in value:
                yield from nodes(child, kind[1:])
        return
    if not isinstance(value, dict):
        return
    yield kind, value
    if kind == "callback":
        for name, child in value.items():
            if name.startswith("{"):
                yield from nodes(child, "path")
        return
    fields = SCHEMA_FIELDS if kind == "schema" else API_FIELDS.get(kind, {})
    for key, child_kind in fields.items():
        if key in value:
            yield from nodes(value[key], child_kind)


def inline_schemas(document):
    return [value for kind, value in nodes(document) if kind == "schema"]


def discriminator_parents(document, schemas):
    inherited = {item["$ref"] for schema in schemas for item in schema.get("allOf", [])
                 if isinstance(item, dict) and isinstance(item.get("$ref"), str)}
    return {id(schema) for name, schema in document.get("components", {}).get("schemas", {}).items()
            if f"#/components/schemas/{name}" in inherited}


def has_composition(schema):
    return any(keyword in schema for keyword in ("allOf", "anyOf", "oneOf"))


def upgrade(document):
    """Convert OpenAPI 3.0 compiler output to Modeler's OpenAPI 3.2.1 profile."""
    version = document.get("openapi") if isinstance(document, dict) else None
    if version == VERSION:
        return False
    if not isinstance(version, str) or not re.fullmatch(r"3\.0\.\d+", version):
        raise ValueError(f"Expected compiler OpenAPI 3.0.x or {VERSION}, got {version!r}")
    schemas = inline_schemas(document)
    parents = discriminator_parents(document, schemas)
    for schema in schemas:
        for keyword, bound in (("exclusiveMinimum", "minimum"), ("exclusiveMaximum", "maximum")):
            exclusive = schema.get(keyword)
            if isinstance(exclusive, bool):
                del schema[keyword]
                if exclusive:
                    if bound not in schema:
                        raise ValueError(f"{keyword} requires {bound} in OpenAPI 3.0")
                    schema[keyword] = schema.pop(bound)
        if schema.pop("nullable", False) is True and isinstance(schema.get("type"), str):
            schema["type"] = [schema["type"], "null"]
        # DEx uses a standalone discriminator as metadata for its @type marker.
        # Keep the real OpenAPI discriminator on polymorphic schemas and their bases.
        if (schema.get("discriminator") == {"propertyName": "@type"}
                and not has_composition(schema) and id(schema) not in parents):
            schema.setdefault("x-otm-discriminator", schema.pop("discriminator"))
    document["openapi"] = VERSION
    return True


@lru_cache(maxsize=1)
def schema_validator():
    resources = files("modeler").joinpath("openapi32")
    schemas = [json.loads(file.read_bytes()) for file in resources.iterdir() if file.name.endswith(".json")]
    registry = Registry().with_resources((schema["$id"], Resource.from_contents(schema)) for schema in schemas)
    return Draft202012Validator(registry.contents(SCHEMA_ID), registry=registry,
                               format_checker=Draft202012Validator.FORMAT_CHECKER)


class PackageHandlers(dict):
    """Handle every URI scheme through the same publication-only resolver."""

    def __contains__(self, scheme):
        return True

    def __getitem__(self, scheme):
        return super().__getitem__("file")


class SchemaAlreadyChecked(KeywordValidator):
    def __call__(self, _schema):
        # schema-base checks inline schemas. The publication checker applies the
        # declared dialect to standalone schemas, including Draft 4 dependencies.
        return ()


class OpenAPIValidator(OpenAPIV32SpecValidator):
    """Use the published 3.2 schema with the validator's semantic checks."""

    keyword_validators = {**OpenAPIV32SpecValidator.keyword_validators, "schema": SchemaAlreadyChecked}

    def __init__(self, document, uri, retrieve):
        self.resolver_handlers = PackageHandlers(file=retrieve)
        self.schema_validator = schema_validator()
        super().__init__(document, base_uri=uri)


def validate(document, uri, retrieve):
    OpenAPIValidator(document, uri, retrieve).validate()
    schemas = inline_schemas(document)
    parents = discriminator_parents(document, schemas)
    for schema in schemas:
        if "discriminator" in schema and not has_composition(schema) and id(schema) not in parents:
            raise ValueError("A discriminator requires schema composition (OpenAPI 3.2.1 §4.25.2)")
