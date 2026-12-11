"""Compile a selected, supported OpenTravel source graph into a preview package."""
from collections import defaultdict
from hashlib import sha256
from html import escape
from pathlib import Path

from lxml import etree as ET

from .model import (NCNAME, XSD, child, children, description, json_bytes, local, member,
                    named, parse, references, serialize, text, validate)
from .publication import documentation, html_file, link, manifest, notes_html, stage_output
from .quality import inspect

SIMPLE = {"Simple", "Enumeration_Closed"}
BODY = {"CoreObject", "BusinessObject", "ValueWithAttrs"}
DOC_NODES = {"Documentation", "Aliases", "Example", "Equivalent"}
XS = f"{{{XSD}}}"
PRIMITIVES = {
    "string": "string", "normalizedString": "string", "token": "string",
    "anyURI": "string", "date": "string", "dateTime": "string", "time": "string",
    "duration": "string", "language": "string", "boolean": "boolean",
    "integer": "integer", "int": "integer", "long": "integer", "short": "integer",
    "byte": "integer", "nonNegativeInteger": "integer", "positiveInteger": "integer",
    "decimal": "number", "double": "number", "float": "number",
}
NUMERIC_RANGES = {"nonNegativeInteger": (0, None), "positiveInteger": (1, None),
                  "int": (-(2**31), 2**31 - 1), "long": (-(2**63), 2**63 - 1),
                  "short": (-32768, 32767), "byte": (-128, 127)}


def check_children(node, allowed):
    extra = {local(item) for item in children(node)} - allowed
    if extra:
        raise ValueError(f"Unsupported {local(node)} children: {', '.join(sorted(extra))}")


def check_attributes(node, allowed):
    extra = set(node.attrib) - allowed
    if extra:
        raise ValueError(f"Unsupported {local(node)} attributes: {', '.join(sorted(extra))}")


def label(node, schema):
    note = description(node)
    refs = references(node)
    if note:
        schema["description"] = note
    if refs:
        schema["x-otm-references"] = refs


def xdoc(target, node):
    if description(node) or references(node):
        annotation = ET.SubElement(target, XS + "annotation")
        if description(node):
            ET.SubElement(annotation, XS + "documentation", source="Description").text = description(node)
        for url in references(node):
            ET.SubElement(annotation, XS + "documentation", source="Reference").text = url


class Preview:
    def __init__(self, workspace):
        self.workspace = workspace
        self.documents = {}
        self.objects = {}
        self.index = None
        self.schemas = {}
        self.definitions = {}

    def document(self, library):
        if library not in self.documents:
            doc = self.workspace.read(library)
            validate(doc, self.workspace.schemas)
            self.documents[library] = doc
        return self.documents[library]

    def option(self, library, entity, qname):
        if not qname:
            raise ValueError(f"{entity} has no assigned type")
        prefix, sep, local_name = qname.partition(":")
        if not sep:
            return library, prefix
        doc = self.document(library)
        if prefix == text(doc, "Prefix"):
            return library, local_name
        if prefix in {"xsd", "xs"}:
            return None, local_name
        resolve = [n for n in doc.findall("{*}Import") if n.get("prefix") == prefix]
        if len(resolve) != 1:
            raise ValueError(f"Unknown or ambiguous prefix {prefix!r} in {library}")
        import_key = resolve[0].get("namespace")
        if import_key == XSD:
            return None, local_name
        if import_key == "http://www.opentravel.org/OTM/Common/v0" and local_name == "Empty":
            return None, "Empty"
        if self.index is None:
            self.index = self.workspace.resolve_index()
        candidates = self.index[import_key, local_name]
        hints = {Path(value.rsplit("/", 1)[-1]).name for value in resolve[0].get("fileHints", "").split()}
        preferred = [candidate for candidate in candidates if Path(candidate).name in hints]
        candidates = preferred or candidates
        if len(candidates) != 1:
            raise ValueError(f"Expected one definition for {qname} from {library}, found {candidates}")
        return candidates[0], local_name

    def add(self, library, entity):
        key = library, entity
        if key in self.objects:
            return
        node = member(self.document(library), entity)
        self.objects[key] = node
        try:
            self.discover(library, entity, node)
        except ValueError as exc:
            raise ValueError(f"{library} / {entity}: {exc}") from exc

    def discover(self, library, entity, node):
        kind = local(node)
        if not NCNAME.fullmatch(entity):
            raise ValueError("Invalid export name")
        if kind == "Simple":
            check_children(node, DOC_NODES | {"List"})
            check_attributes(node, {"name", "type", "maxLength", "minLength", "minInclusive",
                                    "maxInclusive", "minExclusive", "maxExclusive", "pattern",
                                    "totalDigits", "fractionDigits"})
            if child(node, "List") is not None or node.get("totalDigits") or node.get("fractionDigits"):
                raise ValueError("Lists and decimal precision are outside the preview profile")
            self.collect_type(library, entity, node.get("type"))
        elif kind == "Enumeration_Closed":
            check_children(node, DOC_NODES | {"Value"})
            check_attributes(node, {"name"})
            values = [value.get("literal") for value in node.findall("{*}Value")]
            if not values or None in values or len(values) != len(set(values)):
                raise ValueError("A closed enumeration needs unique, nonempty literals")
        elif kind in BODY:
            for prop in self.properties(library, entity, node):
                if local(prop) != "Indicator":
                    self.collect_type(library, entity, prop.get("type"))
        else:
            raise ValueError(f"{kind} is outside the preview profile")

    def collect_type(self, library, entity, value):
        origin, name = self.option(library, entity, value)
        if origin:
            self.add(origin, name)
        elif name not in PRIMITIVES:
            raise ValueError(f"Unsupported preview primitive {value}")

    def properties(self, library, entity, node):
        kind = local(node)
        check_attributes(node, {"name", "notExtendable", "abstract"})
        if node.get("abstract") == "true" or node.get("notExtendable") == "true":
            raise ValueError("Abstract and explicitly sealed objects are outside the preview profile")
        facets = {"ID", "Summary", "Detail", "Simple"} if kind != "ValueWithAttrs" else set()
        direct = {"Element", "Attribute", "Indicator"} if kind == "ValueWithAttrs" else set()
        check_children(node, DOC_NODES | facets | direct)
        aliases = child(node, "Aliases")
        if kind == "ValueWithAttrs" or (aliases is not None and len(aliases)):
            raise ValueError("ValueWithAttrs and aliases are outside the preview profile")
        simple = child(node, "Simple")
        if simple is not None and self.option(library, entity, simple.get("type")) != (None, "Empty"):
            raise ValueError("Nonempty CoreObject simple facets are outside the preview profile")
        props = []
        for facet in ("ID", "Summary", "Detail"):
            scope = child(node, facet)
            if scope is not None:
                if facet != "Summary" and any(local(item) not in DOC_NODES for item in children(scope)):
                    raise ValueError(f"Nonempty {facet} facets require versioned wire names in the full compiler")
                check_children(scope, DOC_NODES | {"Element", "Attribute", "Indicator"})
                props.extend(item for item in children(scope) if local(item) not in DOC_NODES)
        names = set()
        for item in props:
            prop = named(item)
            if not NCNAME.fullmatch(prop) or prop in names:
                raise ValueError(f"Duplicate or invalid property name {prop}")
            names.add(prop)
            check_children(item, DOC_NODES)
            check_attributes(item, {"name", "type", "repeat", "referenceRepeat", "mandatory",
                                    "publishAsElement", "reference"})
            if item.get("reference") == "true":
                raise ValueError("ID references are outside the preview profile")
        return props

    def initialize(self):
        namespaces = sorted({text(self.documents[key], "Namespace") for key, _ in self.objects})
        prefixes = {namespace: f"n{i}" for i, namespace in enumerate(namespaces, 1)}
        for namespace in namespaces:
            filenames = sorted({Path(key).stem for key, _ in self.objects
                                if text(self.documents[key], "Namespace") == namespace})
            key = "__".join(filenames)
            if any(value["filename"] == key for value in self.schemas.values()):
                key += "-" + sha256(namespace.encode()).hexdigest()[:8]
            self.schemas[namespace] = {
                "prefix": prefixes[namespace], "filename": key,
                "root": ET.Element(XS + "schema",
                                   nsmap={"xs": XSD, **{p: n for n, p in prefixes.items()}},
                                   attrib={"targetNamespace": namespace, "elementFormDefault": "qualified"}),
                "imports": set(),
            }

    def wire_type(self, library, entity, qname):
        source, name = self.option(library, entity, qname)
        if source is None:
            if name not in PRIMITIVES:
                raise ValueError(f"Unsupported preview primitive {qname}")
            info = {"type": PRIMITIVES[name]}
            low, high = NUMERIC_RANGES.get(name, (None, None))
            if low is not None:
                info["minimum"] = low
            if high is not None:
                info["maximum"] = high
            return "xs:" + name, info
        origin, target = (text(self.documents[key], "Namespace") for key in (library, source))
        target_info = self.schemas[target]
        if origin != target:
            self.schemas[origin]["imports"].add(target)
        ref = ("" if origin == target else target_info["filename"] + ".schema.json")
        return target_info["prefix"] + ":" + name, {"$ref": ref + "#/definitions/" + name}

    def emit_simple(self, parent, library, name, node):
        simple = ET.SubElement(parent, XS + "simpleType", name=name)
        xdoc(simple, node)
        if local(node) == "Enumeration_Closed":
            restriction = ET.SubElement(simple, XS + "restriction", base="xs:string")
            values = []
            for value in node.findall("{*}Value"):
                literal = value.get("literal")
                option = ET.SubElement(restriction, XS + "enumeration", value=literal)
                xdoc(option, value)
                values.append(literal)
            return {"type": "string", "enum": values}
        base, schema = self.wire_type(library, name, node.get("type"))
        restriction = ET.SubElement(simple, XS + "restriction", base=base)
        rules = {}
        for facet, api_name in [("maxLength", "maxLength"), ("minLength", "minLength"),
                                ("pattern", "pattern"), ("minInclusive", "minimum"),
                                ("maxInclusive", "maximum"), ("minExclusive", "minimum"),
                                ("maxExclusive", "maximum")]:
            value = node.get(facet)
            if value is None:
                continue
            ET.SubElement(restriction, XS + facet, value=value)
            if facet in {"maxLength", "minLength"}:
                rule = int(value)
            elif facet == "pattern":
                raise ValueError(f"{name}: XSD patterns need an explicit JSON portability mapping")
            else:
                rule = float(value)
            rules[api_name] = rule
            if facet.endswith("Exclusive"):
                rules["exclusiveMinimum" if facet.startswith("min") else "exclusiveMaximum"] = True
        return {"allOf": [schema, rules]} if rules else schema

    def emit_body(self, parent, library, name, node):
        namespace = text(self.documents[library], "Namespace")
        xs_type = ET.SubElement(parent, XS + "complexType", name=name)
        xdoc(xs_type, node)
        properties, required = {}, []
        seq = ET.SubElement(xs_type, XS + "sequence")
        for prop in self.properties(library, name, node):
            kind, prop_name = local(prop), named(prop)
            is_attribute = kind == "Attribute" or kind == "Indicator" and prop.get("publishAsElement") != "true"
            mandatory = prop.get("mandatory") in {"true", "1"}
            base, value = self.wire_type(library, name, prop.get("type", "xsd:boolean"))
            if "$ref" in value and (description(prop) or references(prop)):
                value = {"allOf": [value]}
            label(prop, value)
            if is_attribute:
                slot = ET.SubElement(xs_type, XS + "attribute", name=prop_name,
                                     type=base, use="required" if mandatory else "optional")
            else:
                multiplicity = prop.get("repeat", "0")
                repeat = None if multiplicity == "*" else int(multiplicity)
                ceiling = "unbounded" if repeat is None else str(max(1, repeat))
                slot = ET.SubElement(seq, XS + "element", name=prop_name, type=base,
                                     minOccurs="1" if mandatory else "0", maxOccurs=ceiling)
                if repeat is None or repeat > 1:
                    value = {"type": "array", "items": value}
                    if repeat is not None:
                        value["maxItems"] = repeat
                    if mandatory:
                        value["minItems"] = 1
            xdoc(slot, prop)
            properties[prop_name] = value
            if mandatory:
                required.append(prop_name)
        if not len(seq):
            xs_type.remove(seq)
        ET.SubElement(parent, XS + "element", name=name,
                      type=self.schemas[namespace]["prefix"] + ":" + name)
        schema = {"type": "object", "properties": properties, "additionalProperties": False}
        if required:
            schema["required"] = required
        return schema

    def emit(self, root):
        self.initialize()
        definitions = defaultdict(dict)
        for (library, name), node in sorted(self.objects.items()):
            namespace = text(self.documents[library], "Namespace")
            xs_root = self.schemas[namespace]["root"]
            try:
                value = (self.emit_simple(xs_root, library, name, node) if local(node) in SIMPLE
                         else self.emit_body(xs_root, library, name, node))
            except ValueError as exc:
                raise ValueError(f"{library} / {name}: {exc}") from exc
            if name in definitions[namespace]:
                raise ValueError(f"Duplicate wire name {namespace} / {name}")
            label(node, value)
            definitions[namespace][name] = value
        xml, json = root / "schemas", root / "json"
        xml.mkdir()
        json.mkdir()
        for namespace, schema in self.schemas.items():
            filename = schema["filename"]
            for target in reversed(sorted(schema["imports"])):
                schema["root"].insert(0, ET.Element(XS + "import", namespace=target,
                    schemaLocation=self.schemas[target]["filename"] + ".xsd"))
            ET.indent(schema["root"], space="  ")
            (xml / (filename + ".xsd")).write_bytes(serialize(schema["root"]))
            data = {"$schema": "http://json-schema.org/draft-04/schema#", "title": filename,
                    "definitions": definitions[namespace]}
            (json / (filename + ".schema.json")).write_bytes(json_bytes(data))
        return xml, json

    def fixtures(self, root, notes):
        fixtures = []
        for note in notes:
            library, entity = note["library"], note["entity"]
            if (library, entity) not in self.objects:
                continue
            namespace = text(self.documents[library], "Namespace")
            filename = self.schemas[namespace]["filename"]
            for example in note.get("examples", []):
                prefix = f"examples/{Path(library).stem}/{example['name']}"
                filepath = root / (prefix + ".json")
                filepath.parent.mkdir(parents=True, exist_ok=True)
                if filepath.exists():
                    raise ValueError(f"Duplicate example path {prefix}")
                filepath.write_bytes(json_bytes(example["value"]))
                fixtures.append({"entity": entity, "example": prefix + ".json",
                                 "schema": "json/" + filename + ".schema.json",
                                 "definition": "/definitions/" + entity})
                if example.get("xml"):
                    (root / (prefix + ".xml")).write_bytes(serialize(parse(example["xml"].encode())))
                    fixtures.append({"entity": entity, "example": prefix + ".xml",
                                     "schema": "schemas/" + filename + ".xsd"})
        return fixtures


def compile_preview(workspace, selections, output):
    if not selections:
        raise ValueError("Select at least one library and member")
    with workspace.export_snapshot(output) as inputs:
        return _compile_preview(inputs, selections, output)


def _compile_preview(workspace, selections, output):
    compiler = Preview(workspace)
    for library, name in selections:
        compiler.add(library, name)
    with stage_output(output) as stage:
        xml, json = compiler.emit(stage)
        notes = [note for note in workspace.notes()
                 if (note["library"], note["entity"]) in compiler.objects]
        fixtures = compiler.fixtures(stage, notes)
        (stage / "example-manifest.json").write_bytes(json_bytes(fixtures))
        notes_html(stage, notes, fixtures, "These examples target the Python source preview profile.")
        documentation(stage, "OpenTravel source preview",
                      [(xml, [], list(xml.glob("*.xsd"))),
                       (json, list(json.glob("*.schema.json")), [])])
        html_file(stage / "model.html", "Compiled model", "".join(
            f"<h2>{escape(entity)}</h2><code>{escape(library)}</code>"
            f"<p>{escape(description(node))}</p><ul>" + "".join(
                f"<li>{escape(named(prop))} {escape(description(prop))}</li>"
                for prop in (compiler.properties(library, entity, node) if local(node) in BODY else []))
            + "</ul>" for (library, entity), node in sorted(compiler.objects.items())))
        index = stage / "index.html"
        index.write_text(index.read_text().replace("</ul></main>",
                         f"<li>{link('Compiled model', 'model.html')}</li></ul></main>"))
        quality = inspect(stage)
        (stage / "quality.json").write_bytes(json_bytes(quality))
        if quality["errors"]:
            first = next(iter(quality["errors"].values()))[0]
            raise ValueError(f"Preview verification failed in {first['file']}: {first['message']}")
        inputs = {key: workspace.digest(key) for key in compiler.documents}
        manifest(stage, {"editable_source": inputs, "selections": selections, "notes": notes},
                 "Python source preview")
    return quality
