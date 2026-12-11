"""Upgrade compiler-generated OpenAPI descriptions and validate their JSON."""
from functools import lru_cache
from importlib.resources import files
import json
import re

from jsonschema import Draft202012Validator
from openapi_spec_validator import OpenAPIV32SpecValidator
from openapi_spec_validator.validation.keywords import KeywordValidator, PathsValidator, ResponsesValidator
from referencing import Registry, Resource

VERSION = "3.2.1"
SCHEMA_ID = "https://spec.openapis.org/oas/3.2/schema-base/2026-11-12"
STRUCTURE_ID = "https://spec.openapis.org/oas/3.2/schema/2026-11-12"
DIALECT = "https://spec.openapis.org/oas/3.2/dialect/2026-02-26"
OLD_DIALECTS = {"https://spec.openapis.org/oas/" + suffix for suffix in (
    "3.1/dialect/base", "3.1/dialect/2024-10-25", "3.1/dialect/2024-11-10", "3.2/dialect/2025-09-17",
)}

# Structural fields containing OpenAPI objects. Instance data (including default
# values, examples, and vendor metadata) is deliberately outside this traversal.
HTTP_METHODS = "get put post delete options head patch trace query".split()
API_FIELDS = {
    "document": {"paths": "*routes", "webhooks": "*path", "components": "components", "info": "info"},
    "components": {
        "schemas": "*schema", "parameters": "*parameter", "headers": "*header",
        "responses": "*response", "requestBodies": "*request", "examples": "*example",
        "callbacks": "*callback", "links": "*link", "pathItems": "*path",
        "mediaTypes": "*media", "securitySchemes": "*security",
    },
    "path": {**dict.fromkeys(HTTP_METHODS, "operation"),
             "additionalOperations": "*operation", "parameters": "+parameter"},
    "operation": {"parameters": "+parameter", "requestBody": "request",
                  "responses": "*statuses", "callbacks": "*callback"},
    "request": {"content": "*media"},
    "response": {"headers": "*header", "content": "*media", "links": "*link"},
    "parameter": {"schema": "schema", "content": "*media", "examples": "*example"},
    "header": {"schema": "schema", "content": "*media", "examples": "*example"},
    "media": {"schema": "schema", "itemSchema": "schema", "examples": "*example",
              "encoding": "*encoding", "prefixEncoding": "+encoding", "itemEncoding": "encoding"},
    "encoding": {"headers": "*header", "encoding": "*encoding",
                 "prefixEncoding": "+encoding", "itemEncoding": "encoding"},
}
REFERENCE_TYPES = {
    "callback": "callbacks-or-reference", "example": "example-or-reference",
    "header": "header-or-reference", "link": "link-or-reference",
    "media": "media-type-or-reference", "operation": "operation",
    "parameter": "parameter-or-reference", "path": "path-item",
    "request": "request-body-or-reference", "response": "response-or-reference",
    "security": "security-scheme-or-reference",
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
            child_kind = {"*routes": "path", "*statuses": "response"}.get(kind, kind[1:])
            for name, child in value.items():
                if kind == "*routes" and not name.startswith("/"):
                    continue
                if kind == "*statuses" and name.startswith("x-"):
                    continue
                yield from nodes(child, child_kind)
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
    return {id(schema) for name, schema in components(document).items()
            if f"#/components/schemas/{name}" in inherited}


def components(document):
    return document.get("components", {}).get("schemas", {})


def role_references(kind, node):
    """Yield references that require the target to have a specific OpenAPI role."""
    if "$ref" in node and kind in REFERENCE_TYPES:
        yield kind, node["$ref"]
    if kind == "link" and "operationRef" in node:
        yield "operation", node["operationRef"]
    discriminator = node.get("discriminator")
    if kind == "schema" and isinstance(discriminator, dict):
        targets = discriminator.get("mapping", {})
        refs = list(targets.values()) if isinstance(targets, dict) else []
        if "defaultMapping" in discriminator:
            refs.append(discriminator["defaultMapping"])
        for ref in refs:
            if isinstance(ref, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", ref):
                ref = "#/components/schemas/" + ref
            yield "schema", ref


def has_composition(schema):
    return any(keyword in schema for keyword in ("allOf", "anyOf", "oneOf"))


def upgrade(document):
    """Convert OpenAPI 3.0 compiler output to Modeler's OpenAPI 3.2.1 profile."""
    version = document.get("openapi") if isinstance(document, dict) else None
    if version == VERSION:
        return False
    if not isinstance(version, str) or not re.fullmatch(r"3\.(?:0\.\d+|1\.\d+|2\.0)", version):
        raise ValueError(f"Expected OpenAPI 3.0.x, 3.1.x, 3.2.0, or {VERSION}, got {version!r}")
    schemas = inline_schemas(document)
    dialect = document.get("jsonSchemaDialect")
    if isinstance(dialect, str) and dialect in OLD_DIALECTS:
        document["jsonSchemaDialect"] = DIALECT
    for schema in schemas:
        dialect = schema.get("$schema")
        if isinstance(dialect, str) and dialect in OLD_DIALECTS:
            schema["$schema"] = DIALECT
    document["openapi"] = VERSION
    if not version.startswith("3.0."):
        return True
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
    return True


@lru_cache(maxsize=1)
def schema_validator():
    resources = files("modeler").joinpath("openapi32")
    schemas = [json.loads(file.read_bytes()) for file in resources.iterdir() if file.name.endswith(".json")]
    registry = Registry().with_resources((schema["$id"], Resource.from_contents(schema)) for schema in schemas)
    return Draft202012Validator(registry.contents(SCHEMA_ID), registry=registry,
                               format_checker=Draft202012Validator.FORMAT_CHECKER)


@lru_cache(maxsize=len(REFERENCE_TYPES))
def reference_validator(kind):
    definition = REFERENCE_TYPES[kind]
    return schema_validator().evolve(schema={"$ref": f"{STRUCTURE_ID}#/$defs/{definition}"})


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


class APIPathsValidator(PathsValidator):
    def __call__(self, paths):
        for url in paths.keys():
            if url.startswith("/"):
                yield from self.path_validator(url, paths / url)


class APIResponsesValidator(ResponsesValidator):
    def __call__(self, responses):
        for code in responses.keys():
            if not code.startswith("x-"):
                yield from self.response_validator(code, responses / code)


class OpenAPIValidator(OpenAPIV32SpecValidator):
    """Use the published 3.2 schema with the validator's semantic checks."""

    keyword_validators = {
        **OpenAPIV32SpecValidator.keyword_validators,
        "paths": APIPathsValidator,
        "responses": APIResponsesValidator,
        "schema": SchemaAlreadyChecked,
    }

    def __init__(self, document, uri, retrieve):
        self.resolver_handlers = PackageHandlers(file=retrieve)
        self.schema_validator = schema_validator()
        super().__init__(document, base_uri=uri)


def validate(document, uri, retrieve):
    OpenAPIValidator(document, uri, retrieve).validate()
    operations = {node.get("operationId") for kind, node in nodes(document) if kind == "operation"}
    for kind, node in nodes(document):
        if kind == "link" and "operationId" in node and node["operationId"] not in operations:
            raise ValueError(f'Link operationId does not identify an operation: {node["operationId"]}')
    shapes = set()
    for path in document.get("paths", {}):
        if path.startswith("/"):
            shape = re.sub(r"\{[^{}]+\}", "{}", path)
            if shape in shapes:
                raise ValueError(f"Path template matches another path: {path}")
            shapes.add(shape)

    schemas = inline_schemas(document)
    parents = discriminator_parents(document, schemas)
    for schema in schemas:
        discriminator = schema.get("discriminator")
        if discriminator is None:
            continue
        if not has_composition(schema) and id(schema) not in parents:
            raise ValueError("A discriminator requires schema composition (OpenAPI 3.2.1 §4.25.2)")
        name = discriminator["propertyName"]
        if (name in schema.get("properties", {}) and "defaultMapping" not in discriminator
                and not property_required(schema, name, components(document))):
            raise ValueError(f"An optional discriminating property {name!r} requires defaultMapping")


def property_required(schema, name, catalog, visited=frozenset()):
    # A property can be required on the schema, by inheritance, or in every
    # alternative. Guard against recursive component references.
    if not isinstance(schema, dict) or id(schema) in visited:
        return False
    if name in schema.get("required", ()):
        return True
    visited = visited | {id(schema)}
    ref = schema.get("$ref", "")
    if ref.startswith("#/components/schemas/"):
        target = catalog.get(ref.removeprefix("#/components/schemas/"))
        if property_required(target, name, catalog, visited):
            return True
    if any(property_required(item, name, catalog, visited) for item in schema.get("allOf", ())):
        return True
    return any(schema.get(keyword) and all(property_required(item, name, catalog, visited)
                                           for item in schema[keyword])
               for keyword in ("anyOf", "oneOf"))
