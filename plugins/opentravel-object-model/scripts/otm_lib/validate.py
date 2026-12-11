"""Validate an explicitly selected message using only the chosen publication."""

from functools import lru_cache
from pathlib import Path

from jsonschema import Draft4Validator
from jsonschema.exceptions import SchemaError, UnknownType
from jsonschema.validators import validator_for
from lxml import etree
from referencing import Registry, Resource
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT4, specification_with

from .catalog import pointer_part
from .contracts import SOAP_BINDINGS, json_target, operations, rest_messages, soap_messages, xml_reference
from .sources import Problem, decode_json, xml


def resources(source, selection):
    @lru_cache(maxsize=None)
    def retrieve(uri):
        target, _ = source.resolve_local(selection.path, uri)
        document = json_target(source, target, "")
        if not isinstance(document, (dict, bool)):
            raise Problem("incomplete", f"JSON schema is invalid: {source.relative(target)}")
        try:
            return Resource.from_contents(document, default_specification=DRAFT4)
        except Exception as exc:
            # referencing uses its own exceptions for unknown schema dialects.
            raise Problem("unsupported", f"Unknown JSON schema dialect in {source.relative(target)}.") from exc

    uri = selection.path.as_uri()
    return Registry(retrieve=retrieve).with_resource(uri, retrieve(uri))


def check_references(resource, resolver, seen, specification):
    node = resource.contents
    if not isinstance(node, dict):
        return
    key = id(node)
    if key in seen:
        return
    seen.add(key)
    if node.get("nullable"):
        raise Problem("unsupported", "OpenAPI 3.0 nullable schemas require a dialect-aware validator.")
    for keyword in ("$ref", "$dynamicRef", "$recursiveRef"):
        if keyword in node:
            target = resolver.lookup(node[keyword])
            check_references(Resource.from_contents(target.contents, default_specification=specification),
                             target.resolver, seen, specification)
    for nested in resource.subresources():
        check_references(nested, resolver.in_subresource(nested), seen, specification)


def check_json(source, selection, payload):
    try:
        data = decode_json(payload.read_bytes())
    except (OSError, ValueError) as exc:
        return [{"path": "", "message": f"Invalid JSON payload: {exc}"}]
    registry = resources(source, selection)
    start = selection.path.as_uri()
    reference = start + "#" + selection.pointer
    try:
        scoped = registry.resolver(start).lookup(reference)
        dialect = selected_dialect(source, selection, scoped, registry)
        validator_class, specification = dialect
        check_references(Resource.from_contents(scoped.contents, default_specification=specification),
                         scoped.resolver, set(), specification)
        validator_class.check_schema(scoped.contents)
        validator = validator_class({"$ref": reference}, registry=registry)
        return [
            {"path": "".join("/" + pointer_part(str(key)) for key in error.absolute_path),
             "schema_path": "".join("/" + pointer_part(str(key)) for key in error.absolute_schema_path),
             "message": error.message}
            for error in sorted(validator.iter_errors(data), key=lambda error: (tuple(map(str, error.path)), error.message))
        ]
    except (Unresolvable, SchemaError, UnknownType, RecursionError) as exc:
        cause = exc
        while cause.__cause__ is not None:
            cause = cause.__cause__
            if isinstance(cause, Problem):
                raise cause
        raise Problem("incomplete", f"Could not validate with the selected JSON schema: {exc}") from exc


def selected_dialect(source, selection, scoped, registry):
    start = selection.path
    schema = scoped.contents
    seen = set()
    while isinstance(schema, dict) and isinstance(schema.get("$ref"), str):
        start, fragment = source.resolve_local(start, schema["$ref"])
        if (start, fragment) in seen:
            break
        seen.add((start, fragment))
        schema = json_target(source, start, fragment)
    document = registry.get_or_retrieve(start.as_uri()).value.contents
    identifier = document.get("$schema") if isinstance(document, dict) else None
    if identifier:
        return validator_for(document), specification_with(identifier)
    if isinstance(document, dict) and str(document.get("openapi", "")).startswith(("3.1", "3.2")):
        raise Problem("unsupported", "Select a standalone JSON Schema from this OpenAPI 3.1+ publication.")
    return Draft4Validator, DRAFT4


class LocalSchemaResolver(etree.Resolver):
    def __init__(self, source, origin):
        self.source = source
        self.origin = origin

    def resolve(self, url, public_id, context):
        target, _ = self.source.resolve_local(self.origin, url)
        xml(target)  # Reject DTDs before lxml loads a referenced schema.
        return self.resolve_filename(str(target), context)


def expanded(identity):
    namespace, name = identity
    return f"{{{namespace}}}{name}" if namespace else name


def check_xsd(source, selection, node):
    expected = expanded(selection.xml_element)
    if node.tag != expected:
        return [{"path": "/", "message": f"Expected XML root {expected}; received {node.tag}."}]
    resolver = LocalSchemaResolver(source, selection.path)
    try:
        document = xml(selection.path, resolver=resolver)
        if selection.inline_schema is not None:
            root = next(part for part in document.getroot().iter(selection.inline_schema.tag)
                        if part.sourceline == selection.inline_schema.sourceline)
            schema = etree.XMLSchema(root)
        else:
            schema = etree.XMLSchema(document)
    except (etree.XMLSchemaParseError, etree.XMLSyntaxError, ValueError) as exc:
        raise Problem("incomplete", f"Could not compile the selected XSD: {exc}") from exc
    if schema.validate(node):
        return []
    return [{"path": entry.path or "/", "line": entry.line, "message": entry.message}
            for entry in schema.error_log]


def check_soap(source, contract, direction, node):
    try:
        message = contract["messages"][direction]
    except KeyError as exc:
        raise Problem("not-found", f"This binding has no {direction} message.") from exc
    identity = etree.QName(node)
    envelope = identity.localname == "Envelope" or identity.namespace in SOAP_BINDINGS.values()
    scope = ["SOAP Body message schema"]
    if not envelope:
        if len(message["body"]) != 1:
            raise Problem("unsupported", "Use a SOAP envelope for a message with multiple body parts.")
        return scope, check_xsd(source, message["body"][0], node)
    scope.insert(0, "SOAP envelope structure and version")
    namespace = "{" + contract["envelope"] + "}"
    if node.tag != namespace + "Envelope":
        return scope, [{"path": "/", "message": "SOAP envelope version does not match the selected binding."}]
    elements = [item for item in node if isinstance(item.tag, str)]
    names = [item.tag for item in elements]
    if names not in ([namespace + "Body"], [namespace + "Header", namespace + "Body"]):
        return scope, [{"path": "/Envelope", "message": "Expected an optional Header followed by exactly one Body."}]
    for wrapper in [node, *elements]:
        if (wrapper.text or "").strip() or any((child.tail or "").strip() for child in wrapper):
            return scope, [{"path": "/Envelope", "message": "SOAP envelope, header, and body wrappers allow only whitespace character data."}]
    body = [part for part in elements[-1] if isinstance(part.tag, str)]
    if any(part.tag == namespace + "Fault" for part in body):
        raise Problem("unsupported", "SOAP fault validation is outside request and response body validation.")
    if len(body) != len(message["body"]):
        return scope, [{"path": "/Envelope/Body", "message": f"Expected {len(message['body'])} body parts."}]
    errors = [error for selection, part in zip(message["body"], body) for error in check_xsd(source, selection, part)]
    if len(elements) == 2:
        for header in message["headers"]:
            declared = elements[0].findall(expanded(header.xml_element))
            if declared:
                scope.append("Declared SOAP header " + expanded(header.xml_element))
                for part in declared:
                    errors.extend(check_xsd(source, header, part))
    return scope, errors


def validate(catalog, args):
    source = catalog.source
    operation = operations(catalog, args)
    payload = Path(args.payload).expanduser()
    if not payload.is_file():
        raise Problem("invalid-input", f"Payload file not found: {payload}")
    media = args.media_type.lower()
    meta = operation.info(source) | {"direction": args.direction, "media_type": media}
    if operation.transport == "rest":
        request, response = rest_messages(source, operation, direction=args.direction, status=args.status)
        if args.direction == "request":
            if args.status:
                raise Problem("invalid-input", "Choose a status only for a response.")
            choices = request
        else:
            statuses = [code for code, choices in response.items() if code.startswith("2") and media in choices]
            if not args.status and len(statuses) != 1:
                raise Problem("ambiguous" if len(statuses) > 1 else "not-found",
                              "Select the HTTP response status.", candidates=statuses)
            status = args.status or statuses[0]
            if status not in response:
                raise Problem("not-found", f"HTTP response {status} is not declared.")
            meta["http_status"] = status
            choices = response[status]
        selection = choices.get(media)
        if not selection:
            raise Problem("unsupported", f"No payload schema is declared for {media}.",
                          candidates=list(choices))
        if selection.xml_ref:
            selection = xml_reference(source, selection.path, selection.xml_ref)
        meta["schema"] = selection.info(source)
        if selection.xml_element is None:
            return meta | {"scope": ["JSON Schema"], "errors": check_json(source, selection, payload)}
    elif media not in {"text/xml", "application/xml", "application/soap+xml"} or args.status:
        raise Problem("invalid-input", "SOAP validation requires an XML media type and has no HTTP response status.")
    try:
        root = xml(payload).getroot()
    except (etree.XMLSyntaxError, ValueError) as exc:
        return meta | {"scope": ["XML parsing"], "errors": [{"path": "/", "message": str(exc)}]}
    if operation.transport == "soap":
        description = soap_messages(
            source, operation, direction=args.direction,
            include_headers=any(child.tag in {f"{{{ns}}}Header" for ns in SOAP_BINDINGS.values()} for child in root),
        )
        scopes, errors = check_soap(source, description, args.direction, root)
        message = description["messages"][args.direction]
        meta["schema"] = [part.info(source) for part in message["body"]]
        return meta | {"scope": scopes, "errors": errors}
    return meta | {"scope": ["XSD"], "errors": check_xsd(source, selection, root)}
