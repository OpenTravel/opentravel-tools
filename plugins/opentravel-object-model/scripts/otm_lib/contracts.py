"""Resolve published REST and SOAP operations to their declared messages."""

from dataclasses import dataclass

from lxml import etree
from referencing import Registry, Resource
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT4

from .catalog import pointer_part
from .sources import Problem, WSDL, XSD, decode_json, qname, xml


HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options", "trace")

SOAP_BINDINGS = {
    "http://schemas.xmlsoap.org/wsdl/soap/": "http://schemas.xmlsoap.org/soap/envelope/",
    "http://schemas.xmlsoap.org/wsdl/soap12/": "http://www.w3.org/2003/05/soap-envelope",
}


def pointer(doc, fragment):
    for item in fragment.split("/")[1:] if fragment.startswith("/") else ():
        name = item.replace("~1", "/").replace("~0", "~")
        doc = doc[int(name)] if isinstance(doc, list) else doc[name]
    if fragment and not fragment.startswith("/"):
        raise ValueError(f"Expected a JSON Pointer: {fragment}")
    return doc


@dataclass
class Selection:
    path: object
    pointer: str = ""
    xml_element: tuple | None = None
    inline_schema: object = None
    xml_ref: str | None = None

    def info(self, source):
        info = {"path": source.relative(self.path)}
        if self.xml_ref:
            info["xml_reference"] = self.xml_ref
        elif self.xml_element:
            info["root"] = f"{{{self.xml_element[0]}}}{self.xml_element[1]}" if self.xml_element[0] else self.xml_element[1]
        else:
            info["pointer"] = self.pointer or None
        return info


def json_target(source, path, location):
    try:
        document = decode_json(path.read_bytes())
        if location and not location.startswith("/"):
            uri = path.as_uri()
            resource = Resource.from_contents(document, default_specification=DRAFT4)
            return Registry().with_resource(uri, resource).resolver(uri).lookup("#" + location).contents
        return pointer(document, location)
    except (OSError, KeyError, ValueError, IndexError, TypeError, Unresolvable) as exc:
        raise Problem("incomplete", f"Schema or contract target is missing or malformed: {source.relative(path)}#{location}") from exc


def reference_object(source, path, location, node):
    visited = set()
    while isinstance(node, dict) and isinstance(node.get("$ref"), str):
        path, location = source.resolve_local(path, node["$ref"])
        if (path, location) in visited:
            raise Problem("incomplete", "A contract reference is circular.")
        visited.add((path, location))
        node = json_target(source, path, location)
    return path, location, node


@dataclass
class Operation:
    library: object
    operation: str
    transport: str
    route: str
    node: object
    binding: object = None

    def info(self, source):
        return {"operation": self.operation, "binding": self.transport, "route": self.route,
                "artifact": self.library.info(source),
                "soap_binding": self.binding.get("name") if self.binding is not None else None}


def operations(catalog, args):
    selected = catalog.select(args.library)
    results = []
    unavailable = []
    requested_method, _, requested_route = args.operation.partition(" ")
    explicit_route = requested_method.lower() in HTTP_METHODS and requested_route.startswith("/")
    for library in selected:
        if library.format == "rest" and args.binding != "soap" and not args.soap_binding:
            if ".defs." in library.path.name and any(
                other.path.name == library.path.name.replace(".defs.", ".")
                and other.path.is_relative_to(library.path.parent) for other in selected
            ):
                continue
            for route, path_item in library.root.get("paths", {}).items():
                if explicit_route and route != requested_route:
                    continue
                location = "/paths/" + pointer_part(route)
                try:
                    path, location, path_item = reference_object(catalog.source, library.path, location, path_item)
                except Problem as exc:
                    unavailable.append({"path": catalog.source.relative(library.path),
                                        "location": location, "message": str(exc)})
                    continue
                methods = (requested_method.lower(),) if explicit_route else HTTP_METHODS
                for method in methods:
                    if method in path_item:
                        name = path_item[method].get("operationId") or f"{method.upper()} {route}"
                        results.append(Operation(library, name, "rest", f"{method.upper()} {route}",
                                                 (path, location, path_item, method)))
        if library.format == "wsdl" and args.binding != "rest":
            for binding in library.root.findall(WSDL + "binding"):
                if args.soap_binding and binding.get("name") != args.soap_binding:
                    continue
                if not soap_style(binding):
                    continue
                for node in binding.findall(WSDL + "operation"):
                    name = node.get("name")
                    results.append(Operation(library, name, "soap", binding.get("name"), node, binding))
    matches = [item for item in results if args.operation.casefold() in (item.operation.casefold(), item.route.casefold())]
    catalog.warnings.extend(unavailable)
    if not matches:
        if unavailable:
            raise Problem("incomplete", "Missing path-item references prevented complete operation discovery.",
                          warnings=unavailable)
        abstract = [item.info(catalog.source) for lib in selected if lib.format == "wsdl"
                    for item in catalog.symbols[lib.path]
                    if item.name.casefold() == args.operation.casefold() and args.binding != "rest"]
        if abstract:
            raise Problem("incomplete", "The selected WSDL declares the operation without a supported SOAP binding.",
                          candidates=abstract)
        raise Problem("not-found", f"Operation {args.operation} is missing from the selected publication.")
    if len(matches) != 1:
        raise Problem("ambiguous", "Choose a contract path, binding, or HTTP method and route.",
                      candidates=[item.info(catalog.source) for item in matches])
    return matches[0]


def rest_messages(source, operation, *, direction=None, status=None):
    path, location, path_item, method = operation.node
    node = path_item[method]
    path_location = location
    location += "/" + method
    root = operation.library.root
    requests = {}
    responses = {}

    def add_content(destination, origin, at, content):
        for media, value in content.items():
            if json_media(media) and "schema" in value:
                destination[media] = Selection(origin, at + "/" + pointer_part(media) + "/schema")
            elif isinstance(value.get("x-xml-schema"), dict) and "$xml-ref" in value["x-xml-schema"]:
                destination[media] = Selection(origin, xml_ref=value["x-xml-schema"]["$xml-ref"])

    if direction != "response" and "requestBody" in node:
        origin, at, request = reference_object(source, path, location + "/requestBody", node["requestBody"])
        add_content(requests, origin, at + "/content", request.get("content", {}))
    if direction != "response" and root.get("swagger") == "2.0":
        parameters = [
            (f"{at}/parameters/{index}", param)
            for obj, at in ((path_item, path_location), (node, location))
            for index, param in enumerate(obj.get("parameters", []))
        ]
        for at, param in parameters:
            origin, at, param = reference_object(source, path, at, param)
            if param.get("in") == "body" and "schema" in param:
                for media in node.get("consumes", root.get("consumes", [])):
                    if json_media(media):
                        requests[media] = Selection(origin, at + "/schema")
                    elif "xml" in media and param.get("x-xml-schema", {}).get("$ref"):
                        requests[media] = Selection(origin, xml_ref=param["x-xml-schema"]["$ref"])
    candidates = node.get("responses", {}) if direction != "request" else {}
    for code, response in candidates.items():
        if direction == "response" and (code != status if status else not code.startswith("2")):
            continue
        origin, at, response = reference_object(source, path, location + "/responses/" + pointer_part(code), response)
        content = responses[code] = {}
        add_content(content, origin, at + "/content", response.get("content", {}))
        if root.get("swagger") == "2.0" and "schema" in response:
            for media in node.get("produces", root.get("produces", [])):
                if json_media(media):
                    content[media] = Selection(origin, at + "/schema")
                elif "xml" in media and response.get("x-xml-schema", {}).get("$ref"):
                    content[media] = Selection(origin, xml_ref=response["x-xml-schema"]["$ref"])
    return requests, responses


def xml_reference(source, path, reference):
    target, fragment = source.resolve_local(path, reference)
    schema = xml(target).getroot()
    name = fragment.strip("/")
    if schema.tag != XSD + "schema" or not any(
        element.get("name") == name for element in schema.findall(XSD + "element")
    ):
        raise Problem("incomplete", f"XML declaration is missing: {reference}")
    return Selection(target, xml_element=(schema.get("targetNamespace", ""), name))


def json_media(media):
    return media == "application/json" or media.endswith("+json")


def soap_style(binding):
    for child in binding:
        for namespace in SOAP_BINDINGS:
            if child.tag == f"{{{namespace}}}binding":
                return namespace, child.get("style", "document")
    return None


def wsdl_documents(source, initial):
    available = {initial.path: initial.root}
    queue = [initial.path]
    while queue:
        path = queue.pop()
        for node in available[path].findall(WSDL + "import"):
            if not node.get("location"):
                raise Problem("incomplete", "A WSDL import has no location.")
            target, _ = source.resolve_local(path, node.get("location"))
            if target not in available:
                document = xml(target).getroot()
                if document.tag != WSDL + "definitions" or document.get("targetNamespace") != node.get("namespace"):
                    raise Problem("incomplete", f"WSDL import does not match its namespace: {source.relative(target)}")
                available[target] = document
                queue.append(target)
    return available


def wsdl_entry(documents, kind, identity):
    namespace, name = identity
    for path, body in documents.items():
        if body.get("targetNamespace", "") == namespace:
            for item in body.findall(WSDL + kind):
                if item.get("name") == name:
                    return path, item
    raise Problem("incomplete", f"WSDL {kind} {identity} is missing.")


def schema_selection(source, documents, identity):
    namespace, name = identity
    queue = [(path, node, True) for path, wsdl in documents.items()
             for node in wsdl.findall("./" + WSDL + "types/" + XSD + "schema")]
    visited = set()
    while queue:
        path, schema, inline = queue.pop(0)
        key = (path, schema.sourceline if inline else None)
        if key in visited:
            continue
        visited.add(key)
        if schema.get("targetNamespace", "") == namespace and any(
            element.get("name") == name for element in schema.findall(XSD + "element")
        ):
            return Selection(path, xml_element=identity, inline_schema=schema if inline else None)
        for entry in schema:
            if entry.tag in {XSD + "include", XSD + "import", XSD + "redefine"} and entry.get("schemaLocation"):
                if entry.tag == XSD + "import" and entry.get("namespace", "") != namespace:
                    continue
                target, _ = source.resolve_local(path, entry.get("schemaLocation"))
                queue.append((target, xml(target).getroot(), False))
    raise Problem("incomplete", f"XSD element {identity} is missing from the WSDL schema closure.")


def soap_messages(source, operation, *, direction=None, include_headers=True):
    documents = wsdl_documents(source, operation.library)
    binding = operation.binding
    namespace, style = soap_style(binding)
    tag = f"{{{namespace}}}"
    action = operation.node.find(tag + "operation")
    if (action.get("style", style) if action is not None else style) != "document":
        raise Problem("unsupported", "Only document/literal SOAP bindings are supported.")
    port_path, port = wsdl_entry(documents, "portType", qname(binding, binding.get("type")))
    port_operation = next((node for node in port.findall(WSDL + "operation")
                           if node.get("name") == operation.operation), None)
    if port_operation is None:
        raise Problem("incomplete", f"The portType does not declare {operation.operation}.")

    def select_part(part):
        if not part.get("element"):
            raise Problem("unsupported", "Type-only SOAP parts are unsupported.")
        return schema_selection(source, documents, qname(part, part.get("element")))

    messages = {}
    for message_direction, name in (("request", "input"), ("response", "output")):
        if direction and direction != message_direction:
            continue
        declared = port_operation.find(WSDL + name)
        wrapped = operation.node.find(WSDL + name)
        if declared is None or wrapped is None:
            continue
        body = wrapped.find(tag + "body")
        if body is None or body.get("use") != "literal":
            raise Problem("unsupported", "Only literal SOAP body parts are supported.")
        identity = qname(declared, declared.get("message"))
        message_path, message = wsdl_entry(documents, "message", identity)
        parts = {p.get("name"): p for p in message.findall(WSDL + "part")}
        body_parts = body.get("parts").split() if "parts" in body.attrib else list(parts)
        if any(part not in parts for part in body_parts):
            raise Problem("incomplete", f"A SOAP Body part is missing from {identity[1]}.")
        headers = []
        for header in wrapped.findall(tag + "header") if include_headers else ():
            _, definition = wsdl_entry(documents, "message", qname(header, header.get("message")))
            part = next((p for p in definition.findall(WSDL + "part") if p.get("name") == header.get("part")), None)
            if part is None:
                raise Problem("incomplete", "A SOAP Header part is missing.")
            if header.get("use") != "literal":
                raise Problem("unsupported", "Only literal SOAP header parts are supported.")
            headers.append(select_part(part))
        messages[message_direction] = {"message": identity[1], "wsdl": source.relative(message_path),
                               "body": [select_part(parts[part]) for part in body_parts], "headers": headers}
    return {"port_type": port.get("name"), "port_type_wsdl": source.relative(port_path),
            "action": action.get("soapAction") if action is not None else None,
            "envelope": SOAP_BINDINGS[namespace], "messages": messages}


def discover_examples(source, operation, roots):
    names = {name.casefold() for name in roots}
    if operation.transport == "rest":
        names.update({operation.operation.casefold(), operation.library.name.casefold()})
    directories = [operation.library.path.parent / "examples"]
    if operation.transport == "rest" and ".defs." in operation.library.path.name:
        directories.extend(operation.library.path.parent.glob("*/examples"))
    files = [file for path in directories for file in path.glob("*")
             if file.is_file() and not file.is_symlink() and file.suffix in (".xml", ".json")
             and file.stem.casefold() in names]
    return sorted({source.relative(file) for file in files})


def resolved(source, selection):
    details = selection.info(source)
    try:
        if selection.xml_ref:
            target = xml_reference(source, selection.path, selection.xml_ref)
        elif selection.xml_element:
            return details
        else:
            node = json_target(source, selection.path, selection.pointer)
            path, location, _ = reference_object(source, selection.path, selection.pointer, node)
            target = Selection(path, location)
        return details | {"target": target.info(source)}
    except (Problem, OSError, ValueError, etree.XMLSyntaxError) as exc:
        return details | {"status": "incomplete", "message": str(exc)}


def contract(catalog, args):
    source = catalog.source
    op = operations(catalog, args)
    result = op.info(source)
    if op.transport == "soap":
        soap = soap_messages(source, op)
        result.update({key: value for key, value in soap.items() if key != "messages"})
        result["messages"] = {
            direction: {**message, "body": [part.info(source) for part in message["body"]],
                        "headers": [part.info(source) for part in message["headers"]]}
            for direction, message in soap["messages"].items()
        }
        result["examples"] = discover_examples(source, op, [message["message"] for message in soap["messages"].values()])
        return op, soap, result
    requests, responses = rest_messages(source, op)
    result["request"] = {media: resolved(source, selection) for media, selection in requests.items()}
    result["responses"] = {status: {media: resolved(source, selection) for media, selection in selections.items()}
                           for status, selections in responses.items()}
    targets = list(result["request"].values()) + [
        value for selections in result["responses"].values() for value in selections.values()
    ]
    targets = [target.get("target", target) for target in targets]
    names = [target.get("pointer") or target.get("root", "") for target in targets]
    result["examples"] = discover_examples(source, op, [name.rsplit("/", 1)[-1].rsplit("}", 1)[-1] for name in names])
    return op, (requests, responses), result
