"""Offline inspection and evidence-based publication gates."""
from collections import Counter, defaultdict
from importlib.metadata import version as package_version
import json
from pathlib import Path
from subprocess import PIPE, STDOUT, run
from tempfile import TemporaryDirectory
import sys
from urllib.parse import unquote, urlsplit

from jsonschema import Draft4Validator, validators
from lxml import etree as ET
from openapi_spec_validator import validate as validate_api
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT4

from . import openapi
from .model import TOOL, XSD, local, parse, parser

JSON_TYPES = {".json", ".swagger", ".openapi"}
XML_TYPES = {".xml", ".xsd", ".wsdl"}
REVIEW_AREAS = {
    "Migration and compatibility": 20,
    "Examples and conformance evidence": 15,
    "Reproducible build and release control": 15,
    "Adoption by a new customer": 10,
    "Business and technical change explanation": 10,
    "Annotation and code semantics": 5,
}


def artifact_files(root):
    return sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink()
                  and not any(part.startswith(".") for part in p.relative_to(root).parts))


def mappings(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from mappings(child)
    elif isinstance(value, list):
        for child in value:
            yield from mappings(child)


def load_json(path):
    def reject(value):
        raise ValueError(f"Invalid JSON constant {value}")
    return json.loads(path.read_bytes(), parse_constant=reject)


def local_target(root, origin, ref):
    parts = urlsplit(ref)
    if parts.scheme or parts.netloc:
        return None, parts.fragment
    target = (origin.parent / unquote(parts.path)).resolve() if parts.path else origin
    if not target.is_relative_to(root):
        raise ValueError(f"Reference leaves the package: {ref}")
    return target, unquote(parts.fragment)


def pointer(value, location):
    if not location:
        return value
    if not location.startswith("/"):
        raise KeyError(location)
    for item in location[1:].split("/"):
        key = item.replace("~1", "/").replace("~0", "~")
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


def validate_json_example(path, definition, data, root):
    schema = load_json(path)
    pointer(schema, definition)
    root = root.resolve()

    def retrieve(uri):
        parts = urlsplit(uri)
        if parts.scheme != "file" or parts.netloc:
            raise ValueError(f"Remote schema resolution is disabled: {uri}")
        source = Path(unquote(parts.path)).resolve()
        if not source.is_relative_to(root):
            raise ValueError(f"Schema reference leaves the package: {uri}")
        return Resource.from_contents(load_json(source), default_specification=DRAFT4)

    registry = Registry(retrieve=retrieve)
    reference = path.resolve().as_uri() + "#" + definition
    Draft4Validator({"$ref": reference}, registry=registry).validate(data)


def inspect(root, review=None, independent_xml=False, *, require_current_openapi=False):
    """Inspect declared artifact types and record every unresolved local reference."""
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("Choose a publication directory")
    files = artifact_files(root)
    counts, errors = Counter(), {}
    dependencies = defaultdict(set)
    categories = ("XML parsing", "XSD compilation", "JSON parsing", "JSON metaschema",
                  "API conformance", "Local references", "Designated examples")
    if independent_xml:
        categories += ("Independent XML validation",)

    def fail(category, file, message):
        errors.setdefault(category, []).append({
            "file": file.relative_to(root).as_posix(), "message": str(message).replace(str(root) + "/", "")})

    objects, xml = {}, {}
    for file in files:
        if file.suffix in XML_TYPES:
            counts["XML parsing"] += 1
            try:
                xml[file] = parse(file.read_bytes())
            except (ET.XMLSyntaxError, ValueError) as exc:
                fail("XML parsing", file, exc)
        elif file.suffix in JSON_TYPES:
            counts["JSON parsing"] += 1
            try:
                objects[file] = load_json(file)
            except ValueError as exc:
                fail("JSON parsing", file, exc)

    for file in (p for p in files if p.suffix == ".xsd"):
        counts["XSD compilation"] += 1
        try:
            ET.XMLSchema(ET.parse(str(file), parser()))
        except (ET.XMLSyntaxError, ET.XMLSchemaParseError) as exc:
            fail("XSD compilation", file, exc)

    for file, doc in xml.items():
        for node in doc.iter():
            for attr in ("schemaLocation", "location"):
                value = node.get(attr)
                if value is None or not isinstance(node.tag, str):
                    continue
                if local(node) not in {"import", "include", "redefine"}:
                    continue
                counts["Local references"] += 1
                try:
                    target, _ = local_target(root, file, value)
                    if target is not None:
                        dependencies[file].add(target)
                    if target is None or target not in xml:
                        raise ValueError(value)
                except ValueError as exc:
                    fail("Local references", file, exc)

    current_apis = set()

    def retrieve_api_resource(uri):
        parts = urlsplit(uri)
        if parts.scheme != "file" or parts.netloc:
            raise ValueError(f"Remote reference has no offline resolution: {uri}")
        path = Path(unquote(parts.path)).resolve()
        if path not in objects:
            raise ValueError(f"Reference is outside the package or has no JSON target: {uri}")
        return objects[path]

    api_roles = {}

    def resolve_typed_reference(origin, ref, kind):
        seen = set()
        while True:
            target, fragment = local_target(root, origin, ref)
            if target is None:
                raise ValueError(f"Remote reference has no offline resolution: {ref}")
            dependencies[origin].add(target)
            if target not in objects:
                raise ValueError("Missing JSON target")
            resolved = pointer(objects[target], fragment)
            if kind == "schema":
                if not isinstance(resolved, (dict, bool)):
                    raise ValueError("Expected a JSON Schema")
                if target.suffix == ".openapi":
                    if target not in api_roles:
                        api_roles[target] = {id(node): role for role, node in openapi.nodes(objects[target])}
                    role = api_roles[target].get(id(resolved))
                    if role is not None and role != "schema":
                        raise ValueError(f"Expected a Schema Object, found {role}")
                return

            error = next(openapi.reference_validator(kind).iter_errors(resolved), None)
            if error is not None:
                raise ValueError(f"Expected an OpenAPI {kind} object: {error.message}")
            if not isinstance(resolved, dict) or "$ref" not in resolved:
                return
            address = target, fragment
            if address in seen:
                if kind == "path":
                    # Path Item Objects can contribute operations alongside a reference.
                    return
                raise ValueError(f"Cyclic OpenAPI {kind} reference")
            seen.add(address)
            origin, ref = target, resolved["$ref"]

    for file, document in objects.items():
        if file.name.endswith(".schema.json"):
            counts["JSON metaschema"] += 1
            try:
                validators.validator_for(document).check_schema(document)
            except Exception as exc:
                fail("JSON metaschema", file, exc)
        if file.suffix in {".swagger", ".openapi"}:
            counts["API conformance"] += 1
            expected = "swagger" if file.suffix == ".swagger" else "openapi"
            version = document.get(expected) if isinstance(document, dict) else None
            if file.suffix == ".openapi" and require_current_openapi and version != openapi.VERSION:
                fail("API conformance", file, f"Expected OpenAPI {openapi.VERSION}, got {version!r}")
            if file.suffix == ".openapi" and isinstance(version, str) and version.startswith("3.2."):
                current_apis.add(file)
                try:
                    openapi.validate(document, file.as_uri(), retrieve_api_resource)
                except Exception as exc:
                    fail("API conformance", file, exc)
            elif not isinstance(document, dict) or any(key not in document for key in
                                                       (expected, "info", "paths")):
                fail("API conformance", file, "Expected API version, info and paths")
        if not (file.name.endswith(".schema.json") or file.suffix in {".openapi", ".swagger"}):
            continue
        is_current_api = file in current_apis
        nodes = (list(openapi.nodes(document)) if is_current_api
                 else [("", node) for node in mappings(document)])
        xml_extensions = [node["x-xml-schema"] for _, node in nodes
                          if isinstance(node.get("x-xml-schema"), dict)]
        xml_ids = {id(node) for node in xml_extensions}
        if is_current_api:
            nodes.extend(("", extension) for extension in xml_extensions)
        for kind, node in nodes:
            typed = list(openapi.role_references(kind, node))
            if kind == "schema" and "$ref" in node:
                typed.append(("schema", node["$ref"]))
            for expected, ref in typed:
                counts["Local references"] += 1
                try:
                    resolve_typed_reference(file, ref, expected)
                except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
                    fail("Local references", file, f"{ref} ({exc})")
            keys = {"$xml-ref", "$dynamicRef"}
            if kind not in openapi.REFERENCE_TYPES and kind != "schema":
                keys.add("$ref")
            for key in keys & node.keys():
                ref = node[key]
                counts["Local references"] += 1
                try:
                    target, fragment = local_target(root, file, ref)
                    if target is None:
                        raise ValueError(f"Remote reference has no offline resolution: {ref}")
                    dependencies[file].add(target)
                    if key != "$xml-ref" and id(node) not in xml_ids:
                        if target not in objects:
                            raise ValueError("Missing JSON target")
                        resolved = pointer(objects[target], fragment)
                        if is_current_api and not isinstance(resolved, (dict, bool)):
                            raise ValueError("Expected an API object or JSON Schema")
                    elif target not in xml:
                        raise ValueError("Missing XML target")
                    elif fragment:
                        expected_name = fragment.removeprefix("/")
                        declarations = xml[target].findall(f"{{{XSD}}}element")
                        types = xml[target].findall(f"{{{XSD}}}complexType")
                        if not any(n.get("name") == expected_name for n in [*declarations, *types]):
                            raise ValueError(f"No global XML declaration for {ref}")
                except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
                    fail("Local references", file, f"{ref} ({exc})")

    if not errors.get("Local references"):
        for file, document in objects.items():
            if file.suffix in {".swagger", ".openapi"} and file not in current_apis:
                try:
                    validate_api(document, base_uri=file.as_uri())
                except Exception as exc:
                    fail("API conformance", file, exc)

    if require_current_openapi:
        pending = [file for file in files if file.suffix == ".openapi"]
        required_files = set()
        while pending:
            file = pending.pop()
            if file not in required_files:
                required_files.add(file)
                pending.extend(dependencies[file] - required_files)
        required_names = {file.relative_to(root).as_posix() for file in required_files}
        for category, findings in errors.items():
            for finding in findings:
                if finding["file"] in required_names:
                    message = finding["message"].splitlines()[0]
                    raise ValueError(f'OpenAPI {openapi.VERSION} export failed: {finding["file"]} '
                                     f'({category}): {message}')

    fixtures = root / "example-manifest.json"
    fixture_list = objects.get(fixtures, [])
    if not isinstance(fixture_list, list):
        fail("Designated examples", fixtures, "Expected a list of example assignments")
        fixture_list = []
    if fixture_list:
        for fixture in fixture_list:
            counts["Designated examples"] += 1
            try:
                schema_path, _ = local_target(root, fixtures, fixture["schema"])
                example_path, _ = local_target(root, fixtures, fixture["example"])
                if schema_path is None or example_path is None:
                    raise ValueError("A fixture must use local paths")
                if example_path.suffix == ".json":
                    validate_json_example(schema_path, fixture["definition"], load_json(example_path), root)
                else:
                    ET.XMLSchema(ET.parse(str(schema_path), parser())).assertValid(xml[example_path])
            except Exception as exc:
                fail("Designated examples", fixtures, f"{fixture.get('example')} ({exc})")

    if independent_xml and not any(errors.get(key) for key in
                                   ("XML parsing", "Local references", "Designated examples")):
        args = []
        for fixture in fixture_list:
            if fixture["example"].endswith(".xml"):
                args.extend((fixture["example"], fixture["schema"]))
        cache = TOOL / ".cache"
        cache.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix="jaxp-", dir=cache) as scratch:
            result = run(["java", f"-Duser.home={scratch}", f"-Djava.io.tmpdir={scratch}",
                          str(TOOL / "modeler/VerifySchemas.java"), str(root), *args],
                         text=True, stdout=PIPE, stderr=STDOUT, timeout=180)
        if result.returncode:
            fail("Independent XML validation", root, result.stdout)
        else:
            for row in result.stdout.splitlines():
                parts = row.split("\t", 2)
                if len(parts) == 3 and parts[0] in {"PASS", "FAIL"}:
                    counts["Independent XML validation"] += 1
                    if parts[0] == "FAIL":
                        fail("Independent XML validation", root / parts[1], parts[2])
    checks = {name: {"checked": counts[name], "failed": len(errors.get(name, []))}
              for name in categories}
    integrity_categories = ("XML parsing", "XSD compilation", "JSON parsing", "JSON metaschema",
                            "Local references", "API conformance")
    integrity = [checks[key] for key in integrity_categories if checks[key]["checked"]]
    integrity_score = (round(100 * sum((row["checked"] - row["failed"]) / row["checked"]
                                       for row in integrity) / len(integrity))
                       if integrity else 0)
    review = review or {}
    unreviewed = {}
    accepted = {}
    for name in REVIEW_AREAS:
        evidence = review.get(name)
        if (isinstance(evidence, dict) and type(evidence.get("rating")) is int
                and 0 <= evidence["rating"] <= 100 and evidence.get("evidence")
                and evidence.get("reviewer")):
            accepted[name] = evidence
        else:
            unreviewed[name] = "Needs documented assessment"
    weighted = round((25 * integrity_score + sum(REVIEW_AREAS[name] * item["rating"]
                                                for name, item in accepted.items())) / 100, 2)
    required = ("XML parsing", "XSD compilation", "JSON parsing", "JSON metaschema",
                "Local references", "Designated examples")
    passed = (independent_xml and counts["Independent XML validation"] > 0
              and weighted >= 90 and integrity_score >= 80 and not unreviewed and not errors
              and all(checks[key]["checked"] for key in required)
              and all(item["rating"] >= 80 for item in accepted.values()))
    versions = {"python": sys.version.split()[0], "libxml2": ".".join(map(str, ET.LIBXML_VERSION)),
                "jsonschema": package_version("jsonschema"),
                "openapi-spec-validator": package_version("openapi-spec-validator")}
    return {"checks": checks, "errors": errors, "validators": versions, "integrity_score": integrity_score,
            "readiness_score": weighted, "release_gate": "PASS" if passed else "HOLD",
            "reviewed": accepted, "unreviewed": unreviewed}
