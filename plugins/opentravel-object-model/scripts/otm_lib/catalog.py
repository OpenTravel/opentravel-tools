"""Index authored libraries and declarations present in a compiled publication."""

from dataclasses import dataclass
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from lxml import etree

from .sources import Problem, WSDL, XSD, children, decode_json, local, qname, suffix, text, xml


OTM_KINDS = {"BusinessObject", "CoreObject", "ChoiceObject", "Simple", "ValueWithAttrs",
             "Enumeration_Closed", "Enumeration_Open", "ContextualFacet", "Resource", "Service"}
FACETS = {"ID", "Summary", "Detail", "Shared", "Simple", "Query", "Update", "Choice", "Custom",
          "Request", "Response", "Notification", "ActionFacet"}
FIELDS = {"Element", "Attribute", "Indicator"}
VERSION = re.compile(r"_(\d+(?:_\d+){0,2})(?:_Trim)?$")


def doc(node):
    return next((text(block, "Description") for block in children(node, "Documentation")), "")


def filename_identity(path):
    stem = re.sub(r"\.(?:defs\.)?(?:otm|wsdl|xsd|schema\.json|json|swagger|openapi)$", "", path.name)
    match = VERSION.search(stem)
    return (stem[:match.start()], match[1].replace("_", ".")) if match else (stem, "")


@dataclass
class Library:
    path: Path
    format: str
    root: object
    name: str
    version: str
    namespace: str = ""
    prefix: str = ""
    status: str = ""

    def info(self, source):
        return {"name": self.name, "version": self.version or None, "namespace": self.namespace or None,
                "status": self.status or None, "format": self.format, "path": source.relative(self.path)}


@dataclass
class Declaration:
    library: Library
    kind: str
    name: str
    node: object
    location: str | int
    parent: object = None
    description: str = ""

    def info(self, source):
        return {"name": self.name, "kind": self.kind, "location": self.location,
                "owner": self.parent.name if self.parent else None,
                "description": self.description, "library": self.library.info(source)}


def read_library(path, format):
    name, version = filename_identity(path)
    if format in ("rest", "json-schema"):
        body = decode_json(path.read_bytes())
        if not isinstance(body, dict):
            raise ValueError("Expected a JSON object.")
        info = body.get("info", {})
        model = body.get("x-otm-library") or info.get("x-otm-library") or {}
        name = model.get("LibraryName") or name
        version = model.get("LibraryVersion") or info.get("version") or version
        return Library(path, format, body, name, version, body.get("$id") or body.get("id") or body.get("x-otm-resource", {}).get("namespace", ""),
                       status=model.get("LibraryStatus", ""))
    root = xml(path).getroot()
    if format == "otm":
        if local(root) != "Library":
            raise ValueError("Expected an authored Library.")
        return Library(path, format, root, text(root, "Name") or name, version,
                       text(root, "Namespace"), text(root, "Prefix"), text(root, "Status"))
    expected = {"xsd": XSD + "schema", "wsdl": WSDL + "definitions"}
    if root.tag != expected[format]:
        raise ValueError(f"Expected a {format} declaration.")
    return Library(path, format, root, name, version, root.get("targetNamespace", ""))


def matches_library(library, source, selector):
    if not selector:
        return True
    name, at, version = selector.partition("@")
    identifiers = {library.name, library.path.name, source.relative(library.path), filename_identity(library.path)[0]}
    return name.casefold() in {item.casefold() for item in identifiers} and (not at or version == library.version)


def declarations(library):
    def element(kind, name, node, parent=None):
        return Declaration(library, kind, name, node, node.sourceline, parent, doc(node))

    if library.format == "otm":
        for node in library.root:
            kind = local(node)
            name = node.get("name")
            if kind not in OTM_KINDS or not name:
                continue
            item = element(kind, name, node)
            yield item
            if kind == "ContextualFacet" and node.get("facetOwner"):
                yield element(kind, f"{node.get('facetOwner').split(':')[-1]}_{node.get('type', 'Custom')}_{name}", node, item)
            for sub in node:
                label = sub.get("name") or sub.get("Name") or sub.get("label") or sub.get("actionId")
                tag = local(sub)
                if tag in FACETS:
                    yield element("Facet", f"{name}_{tag}" + (f"_{label}" if label else ""), sub, item)
                if tag in ("Operation", "Action") and label:
                    yield element(tag, label, sub, item)
    elif library.format == "xsd":
        for node in library.root:
            if node.get("name"):
                yield element(local(node), node.get("name"), node)
    elif library.format == "wsdl":
        for parent in library.root.findall(WSDL + "portType"):
            for node in parent.findall(WSDL + "operation"):
                yield element("SOAP operation", node.get("name", ""), node)
    else:
        root = library.root
        for branch, group in (("/definitions", root.get("definitions", {})), ("/$defs", root.get("$defs", {})),
                              ("/components/schemas", root.get("components", {}).get("schemas", {}))):
            for name, schema in group.items():
                yield Declaration(library, "JSON Schema", name, schema, branch + "/" + pointer_part(name),
                                  description=schema.get("description", "") if isinstance(schema, dict) else "")
        if library.format == "json-schema" and not any(key in root for key in ("definitions", "$defs")):
            yield Declaration(library, "JSON Schema", root.get("title", library.name), root, "",
                              description=root.get("description", ""))
        for path, item in root.get("paths", {}).items():
            for method in ("get", "post", "put", "patch", "delete", "head", "options", "trace"):
                if method in item:
                    operation = item[method]
                    yield Declaration(library, "REST operation", operation.get("operationId", f"{method.upper()} {path}"),
                                      operation, f"/paths/{pointer_part(path)}/{method}",
                                      description=operation.get("summary") or operation.get("description", ""))


def pointer_part(key):
    return key.replace("~", "~0").replace("/", "~1")


def field_nodes(node):
    for child in node:
        kind = local(child)
        if kind in FIELDS:
            yield child
        elif kind in FACETS:
            yield from field_nodes(child)


class Catalog:
    def __init__(self, source):
        self.source = source
        self.libraries = []
        self.warnings = []
        self.symbols = {}
        for path in source.files():
            format = suffix(path)
            if not format:
                continue
            try:
                library = read_library(path, format)
                items = list(declarations(library))
            except (OSError, TypeError, ValueError, AttributeError, etree.XMLSyntaxError) as exc:
                self.warnings.append({"path": source.relative(path), "message": str(exc)})
                continue
            self.libraries.append(library)
            self.symbols[path] = items

    def select(self, selector):
        matches = [library for library in self.libraries if matches_library(library, self.source, selector)]
        if selector and not matches:
            raise Problem("not-found", f"Library {selector} is missing from the selected source.", warnings=self.warnings)
        return matches

    def search(self, query, library, limit, include_drafts):
        def words(value):
            return re.findall(r"[a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value).lower())

        terms = set(words(query))
        if not terms:
            raise Problem("invalid-input", "Enter a name or travel concept.")
        hits = []
        for model in self.select(library):
            path = self.source.relative(model.path)
            if model.format == "otm" and not include_drafts and (
                model.status.casefold() in {"draft", "underreview", "obsolete"}
                or {"sandbox", "demo", "demonstration", "strawman"} & set(path.casefold().split("/"))
            ):
                continue
            for item in self.symbols[model.path]:
                candidates = [item]
                if model.format == "otm":
                    candidates.extend(Declaration(model, local(field), field.get("name", ""), field,
                                                  field.sourceline, item, doc(field))
                                      for field in item.node
                                      if local(field) in FIELDS and field.get("name"))
                if item.kind == "JSON Schema" and isinstance(item.node, dict):
                    candidates.extend(Declaration(model, "property", key, schema,
                                                  item.location + "/properties/" + pointer_part(key), item,
                                                  schema.get("description", "") if isinstance(schema, dict) else "")
                                      for key, schema in item.node.get("properties", {}).items())
                if model.format == "xsd":
                    candidates.extend(Declaration(model, "element", field.get("name", ""), field,
                                                  field.sourceline, item, "")
                                      for field in item.node.iterdescendants(XSD + "element") if field.get("name"))
                for candidate in candidates:
                    name = set(words(candidate.name))
                    context = set(words(candidate.description or "")) | set(words(model.name))
                    if candidate.parent:
                        context.update(words(candidate.parent.name))
                    score = 8 * len(name & terms) + len(context & terms)
                    if terms <= name | context and score:
                        exact = 100 if candidate.name.casefold() == query.casefold() else 0
                        hits.append((score + exact, candidate))
        hits.sort(key=lambda hit: (-hit[0], hit[1].name.casefold(), hit[1].library.path, str(hit[1].location)))
        return [item.info(self.source) | {"score": score} for score, item in hits[:limit]]

    def get(self, name, library):
        matches = [item for model in self.select(library) for item in self.symbols[model.path]
                   if item.name.casefold() == name.casefold()]
        if not matches:
            raise Problem("not-found", f"Declaration {name} is missing from the selected source.")
        if len(matches) > 1:
            raise Problem("ambiguous", "Choose a library version or source-relative path.",
                          candidates=[item.info(self.source) for item in matches])
        return matches[0]

    def reference(self, library, value):
        prefix, colon, name = value.partition(":")
        if not colon:
            name, prefix = prefix, ""
        if prefix == "xsd" or value in {"ota2:Empty", "ota2:String_EnumExtension"}:
            return {"status": "built-in", "name": value}, None
        imports = [entry for entry in children(library.root, "Import") if entry.get("prefix") == prefix]
        namespaces = {entry.get("namespace") for entry in imports} if imports else (
            {library.namespace} if prefix in ("", library.prefix) else set()
        )
        hints = {Path(unquote(urlsplit(hint).path)).name for entry in imports
                 for hint in entry.get("fileHints", "").split()}
        hints.update(Path(unquote(urlsplit(entry.text or "").path)).name
                     for entry in children(library.root, "Includes"))
        libraries = [model for model in self.libraries if model.namespace in namespaces]
        candidates = [item for model in libraries for item in self.symbols[model.path]
                      if item.name == name or name in text(item.node, "Aliases").split()]
        if not imports:
            own = [item for item in candidates if item.library == library]
            candidates = own or candidates
        if hints:
            hinted = [item for item in candidates if item.library.path.name in hints]
            # Imports can explicitly pin a library even when it is absent.
            if imports and any(entry.get("fileHints") for entry in imports):
                candidates = hinted
            else:
                candidates = hinted or candidates
        if len(candidates) == 1:
            return {"status": "resolved", "target": candidates[0].info(self.source)}, candidates[0]
        return {"status": "ambiguous" if candidates else "unresolved", "name": value,
                "candidates": [item.info(self.source) for item in candidates]}, None

    def inspect(self, name, library):
        item = self.get(name, library)
        model = item.library
        result = {"declaration": item.info(self.source)}
        if model.format == "otm":
            result.update(self.authored_inspection(item, set()))
        elif item.kind == "JSON Schema":
            result["schema"] = item.node
            result["evidence"] = "published schema"
        elif model.format in ("xsd", "wsdl"):
            result["declaration_xml"] = etree.tostring(item.node, encoding="unicode", with_tail=False)
            result["evidence"] = "published declaration"
        else:
            result["definition"] = item.node
            result["evidence"] = "published contract"
        return result

    def authored_inspection(self, item, visited):
        if (item.library.path, item.location, item.name) in visited:
            return {"fields": [], "references": [{"status": "cycle", "name": item.name}]}
        visited = visited | {(item.library.path, item.location, item.name)}
        fields = []
        refs = []
        owner = item.parent if item.kind == "Facet" else item
        if item.kind == "ContextualFacet" and item.node.get("facetOwner"):
            refs.append(self.reference(item.library, item.node.get("facetOwner"))[0])
        for extension in children(owner.node, "Extension"):
            base = extension.get("extends")
            if not base:
                continue
            ref, parent = self.reference(owner.library, base)
            if parent and item.kind == "Facet":
                name = f"{parent.name}_{local(item.node)}"
                parent = next((candidate for candidate in self.symbols[parent.library.path]
                               if candidate.name == name), None)
            refs.append(ref)
            if parent:
                inherited = self.authored_inspection(parent, visited)
                refs.extend(inherited["references"])
                fields.extend(row | {"inherited": True} for row in inherited["fields"])
        for field in field_nodes(item.node):
            field_type = field.get("type")
            reference = self.reference(item.library, field_type)[0] if field_type else None
            repeat = field.get("repeat", "0")
            fields.append({"name": field.get("name"), "kind": local(field), "type": field_type,
                           "min": int(field.get("mandatory", "false") in ("true", "1")),
                           "max": max(1, int(repeat)) if repeat.isdigit() else ("unbounded" if repeat == "*" else repeat),
                           "facet": local(field.getparent()), "description": doc(field),
                           "location": field.sourceline, "library": item.library.info(self.source),
                           "reference": reference})
        result = {"fields": fields, "references": refs}
        if item.kind.startswith("Enumeration_"):
            result["enumeration"] = {"open": item.kind == "Enumeration_Open",
                                     "values": [value.get("literal", value.get("code", value.text))
                                                for value in children(item.node, "Value")]}
        if item.kind in OTM_KINDS:
            result["facets"] = [facet.name for facet in self.symbols[item.library.path]
                                if facet.kind == "Facet" and facet.parent is item]
        return result
