"""Read OpenTravel LibraryModel documents and maintain a sparse editing workspace."""
from collections import Counter, defaultdict
from contextlib import contextmanager
import fcntl
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
from shutil import copyfile
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import RLock
from urllib.parse import urlsplit

from lxml import etree as ET

TOOL = Path(__file__).resolve().parents[1]
SOURCE = TOOL / "source"
SCHEMA_SUBDIRECTORY = Path("schema-compiler/src/main/resources/ota2-context/schemas")
SCHEMAS = TOOL / ".cache/legacy" / SCHEMA_SUBDIRECTORY
META = frozenset("VersionScheme PatchLevel Status PreviousVersionLocation CrcValue "
                 "AlternateCredentials Namespace Prefix Name Includes Import Context Comments"
                 .split())
DOC = frozenset(("Documentation", "Example"))
FORMATS = {"01_04": "1.4.7", "01_05": "1.5.0", "01_06": "1.6.0"}
LIBRARY_NS = "http://www.OpenTravel.org/ns/OTA2/LibraryModel_v01_06"
VERSION = re.compile(r"_(\d+)_(\d+)_(\d+)\.otm\Z")
NCNAME = re.compile(r"[A-Za-z_][\w.\-]*\Z")
XSD = "http://www.w3.org/2001/XMLSchema"


def parser():
    return ET.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)


def parse(data):
    node = ET.fromstring(data, parser())
    if node.getroottree().docinfo.doctype:
        raise ValueError("DOCTYPE declarations are disabled")
    return node


def local(node):
    return ET.QName(node).localname


def tag(node, name):
    return f"{{{ET.QName(node).namespace}}}{name}"


def child(node, name):
    return node.find(tag(node, name))


def text(node, name):
    return node.findtext(tag(node, name), default="")


def description(node):
    doc = child(node, "Documentation")
    return text(doc, "Description") if doc is not None else ""


def references(node):
    doc = child(node, "Documentation")
    return [entry.text or "" for entry in doc.findall(tag(doc, "Reference"))] if doc is not None else []


def http_url(value):
    parsed = urlsplit(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and not (
        parsed.username or parsed.password or any(c.isspace() for c in value)
    )


def named(node):
    return next((node.get(k) for k in ("name", "literal", "id", "context", "prefix")
                 if node.get(k) is not None), "")


def children(node):
    return (n for n in node if isinstance(n.tag, str))


def keyed(node):
    counts = Counter()
    for item in children(node):
        key = (local(item), named(item))
        index = counts[key]
        counts[key] += 1
        yield (*key, index), item


def members(root):
    return (node for node in children(root) if local(node) not in META)


def member(root, name):
    kind, separator, label = name.partition(":")
    matches = [item for item in members(root)
               if named(item) == (label if separator else name)
               and (not separator or local(item) == kind)]
    if len(matches) != 1:
        raise ValueError(f"Expected one member named {name!r}, found {len(matches)}")
    return matches[0]


def path_node(node, path):
    for step in path:
        key = tuple(step)
        result = next((child for selector, child in keyed(node) if selector == key), None)
        if result is None:
            raise ValueError(f"Unknown node {key}")
        node = result
    return node


def normalize(node):
    attrs = sorted(node.attrib.items())
    return (node.tag, attrs, (node.text or "").strip(),
            [normalize(item) for item in children(node)])


def validate(root, schema_dir=SCHEMAS):
    if local(root) != "Library":
        raise ValueError("Expected an OTM Library root")
    suffix = ET.QName(root).namespace.rsplit("LibraryModel_v", 1)[-1]
    if suffix not in FORMATS:
        raise ValueError(f"Unknown OpenTravel LibraryModel namespace {ET.QName(root).namespace}")
    schema_path = schema_dir / f"OTA2_LibraryModel_v{FORMATS[suffix]}.xsd"
    try:
        schema = library_schema(schema_path)
        schema.assertValid(root)
    except ET.DocumentInvalid as exc:
        raise ValueError(str(exc.error_log.last_error)) from exc
    except OSError as exc:
        raise ValueError(f"LibraryModel validator missing at {schema_path}") from exc


@lru_cache
def library_schema(path):
    return ET.XMLSchema(ET.parse(str(path), parser()))


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def version_label(name):
    found = VERSION.search(name)
    return ".".join(found.groups()) if found else ""


def indentation(node, offset):
    depth = len(list(node.iterancestors())) + offset
    return "\n" + "    " * max(depth, 0)


def insert(parent, node, index=None):
    if index is None:
        index = len(parent)
    if index > 0:
        previous = parent[index - 1]
        after = previous.tail or indentation(parent, 0)
        previous.tail = indentation(parent, 1)
    else:
        after = parent.text or indentation(parent, 0)
        parent.text = indentation(parent, 1)
    node.tail = indentation(parent, 1) if index < len(parent) else after
    parent.insert(index, node)
    return node


def update_doc(node, summary, urls):
    if len(urls) > 10 or len(set(urls)) != len(urls) or any(not http_url(u) for u in urls):
        raise ValueError("Provide up to ten distinct HTTP or HTTPS references")
    doc = child(node, "Documentation")
    if doc is None:
        doc = insert(node, ET.Element(tag(node, "Documentation")), 0)
    label = child(doc, "Description")
    if label is None:
        label = insert(doc, ET.Element(tag(doc, "Description")), 0)
    label.text = summary
    for old in doc.findall(tag(doc, "Reference")):
        doc.remove(old)
    index = next((i for i, item in enumerate(doc) if isinstance(item.tag, str)
                  and local(item) in {"MoreInfo", "OtherDoc"}), len(doc))
    for url in urls:
        insert(doc, ET.Element(tag(doc, "Reference")), index).text = url
        index += 1


def serialize(root):
    return ET.tostring(root.getroottree(), encoding="UTF-8",
                       xml_declaration=True) + b"\n"


def render_tree(node):
    return {"kind": local(node), "name": named(node), "attributes": dict(node.attrib),
            "description": description(node), "references": references(node),
            "text": (node.text or "").strip(), "children": [
                {"key": list(key), **render_tree(item)}
                for key, item in keyed(node) if local(item) not in DOC]}


class Workspace:
    def __init__(self, source, work, schemas=SCHEMAS):
        self.source = Path(source).resolve()
        self.work = Path(work).resolve()
        self.schemas = Path(schemas)
        if not self.source.is_dir() or self.work == self.source or self.work.is_relative_to(self.source):
            raise ValueError("Choose a model source directory and a separate work directory")
        self.lock = RLock()
        self._catalog = None

    def get_path(self, base, key):
        rel = PurePosixPath(key)
        if rel.is_absolute() or ".." in rel.parts or rel.suffix != ".otm":
            raise ValueError("Choose a relative .otm path in the workspace")
        file = (base / rel).resolve()
        if not file.is_relative_to(base):
            raise ValueError("The library is outside the workspace")
        return file

    def data(self, key, baseline=False):
        file = self.get_path(self.work, key)
        if baseline or not file.is_file():
            file = self.get_path(self.source, key)
        return file.read_bytes()

    def read(self, key, baseline=False):
        return parse(self.data(key, baseline))

    def snapshot(self, key):
        data = self.data(key)
        return parse(data), sha256(data).hexdigest()

    def digest(self, key):
        return sha256(self.data(key)).hexdigest()

    @staticmethod
    def library_paths(root):
        return {p.relative_to(root).as_posix() for p in root.rglob("*.otm")
                if p.is_file() and not p.is_symlink()}

    def edited(self):
        return sorted(self.library_paths(self.work))

    def catalog(self):
        if self._catalog is None:
            keys = self.library_paths(self.source) | self.library_paths(self.work)
            self._catalog = [self.metadata(key) for key in sorted(keys)]
        return self._catalog

    @contextmanager
    def export_snapshot(self, output):
        """Capture consistent export inputs while allowing further edits during compilation."""
        if Path(output).resolve().is_relative_to(self.source):
            raise ValueError("Choose an output directory outside the source")
        with TemporaryDirectory(prefix="modeler-input-") as directory:
            root = Path(directory)
            source, draft = root / "source", root / "draft"
            source.mkdir()
            draft.mkdir()
            with self.editing():
                for origin, target in ((self.source, source), (self.work, draft)):
                    for key in self.library_paths(origin):
                        path = target / key
                        path.parent.mkdir(parents=True, exist_ok=True)
                        copyfile(self.get_path(origin, key), path)
                    notes = origin / "modeler-changes.json"
                    if notes.is_file():
                        copyfile(notes, target / notes.name)
            yield Workspace(source, draft, self.schemas)

    def metadata(self, key, root=None):
        if root is None:
            root = self.read(key)
        return {"path": key, "name": text(root, "Name"), "namespace": text(root, "Namespace"),
                "status": text(root, "Status") or "Draft", "version": version_label(key),
                "edited": self.get_path(self.work, key).is_file(),
                "members": [{"name": named(node), "kind": local(node),
                             "abstract": node.get("abstract", "false") == "true"}
                            for node in members(root)]}

    def resolve_index(self):
        index = defaultdict(list)
        for library in self.catalog():
            for entity in library["members"]:
                index[library["namespace"], entity["name"]].append(library["path"])
        return index

    @contextmanager
    def editing(self):
        self.work.mkdir(parents=True, exist_ok=True)
        with self.lock, (self.work / ".edit-lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def write(self, key, root, expected=None):
        with self.editing():
            file = self.get_path(self.work, key)
            source = self.get_path(self.source, key)
            if expected is not None and (not (file.exists() or source.exists())
                                         or expected != self.digest(key)):
                raise ValueError("This library changed. Reload before saving.")
            if expected is None and (file.exists() or source.exists()):
                raise ValueError("A library already exists at this path")
            crc = child(root, "CrcValue")
            if crc is not None:
                root.remove(crc)
            validate(root, self.schemas)
            write_atomic(file, serialize(root))
            self._catalog = None

    def revert(self, key, expected):
        with self.editing():
            path = self.get_path(self.work, key)
            if not path.is_file() or not expected or self.digest(key) != expected:
                raise ValueError("This draft changed or no longer exists. Reload the library.")
            if any(note["library"] == key for note in self.notes()):
                raise ValueError("This library has linked release notes. Remove its notes before reverting.")
            path.unlink()
            self._catalog = None

    def annotate(self, key, entity, path, summary, urls, expected):
        if not expected:
            raise ValueError("An edit requires the current library revision")
        if not summary.strip():
            raise ValueError("Enter a description")
        root = self.read(key)
        update_doc(path_node(member(root, entity), path), summary, urls)
        self.write(key, root, expected)

    def replace_member(self, key, entity, xml, expected):
        if not expected:
            raise ValueError("An edit requires the current library revision")
        root = self.read(key)
        replacement = parse(xml.encode("utf-8"))
        if ET.QName(root).namespace != ET.QName(replacement).namespace:
            raise ValueError("The member must use the library's OTM namespace")
        previous = member(root, entity) if entity else None
        if any(node is not previous and local(node) == local(replacement)
               and named(node) == named(replacement) for node in members(root)):
            raise ValueError("An object with this name and kind already exists")
        if previous is not None:
            replacement.tail = previous.tail
            root.replace(previous, replacement)
        else:
            insert(root, replacement, member_position(root, local(replacement)))
        self.write(key, root, expected)

    def delete_member(self, key, entity, expected):
        if not expected:
            raise ValueError("An edit requires the current library revision")
        root = self.read(key)
        root.remove(member(root, entity))
        self.write(key, root, expected)

    def create(self, key, namespace, prefix, first_member):
        self.get_path(self.work, key)
        version = VERSION.search(key)
        if version is None:
            raise ValueError("Use a versioned library path such as OTM/MyLibrary_1_0_0.otm")
        library_name = Path(key).name[:VERSION.search(Path(key).name).start()]
        if not all(NCNAME.fullmatch(value) for value in (library_name, prefix, first_member)):
            raise ValueError("Choose valid XML names for the library, prefix and first object")
        if not http_url(namespace):
            raise ValueError("Choose an HTTP or HTTPS model namespace")
        numbers = tuple(map(int, version.groups()))
        name_version = tuple(map(int, re.findall(r"\d+", urlsplit(namespace).path.rsplit("/", 1)[-1])))
        if (*name_version, 0, 0)[:3] != numbers or not re.search(r"/v\d+(?:_\d+){0,2}$", namespace):
            raise ValueError("The namespace version must match the OTM filename")
        root = ET.Element(f"{{{LIBRARY_NS}}}Library", nsmap={"otm": LIBRARY_NS, "xsd": XSD})
        for name, value in (("VersionScheme", "OTA2"), ("Status", "Draft"),
                            ("Namespace", namespace), ("Prefix", prefix), ("Name", library_name)):
            ET.SubElement(root, tag(root, name)).text = value
        ET.SubElement(root, tag(root, "Import"), namespace=XSD, prefix="xsd")
        ET.SubElement(root, tag(root, "Import"), namespace="http://www.opentravel.org/OTM/Common/v0",
                      prefix="ota2")
        entity = ET.SubElement(root, tag(root, "CoreObject"), name=first_member)
        for name, attributes in (("Aliases", {}), ("Simple", {"type": "ota2:Empty"}),
                                 ("Summary", {}), ("Detail", {})):
            ET.SubElement(entity, tag(root, name), **attributes)
        ET.indent(root, space="    ")
        self.write(key, root)

    def fork(self, key, version):
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise ValueError("Enter a version such as 6.1.0")
        numbers = tuple(map(int, version.split(".")))
        previous = VERSION.search(key)
        if previous is None or numbers <= tuple(map(int, previous.groups())):
            raise ValueError("Choose a version higher than the current version")
        new_key = key[:previous.start()] + "_" + "_".join(map(str, numbers)) + ".otm"
        root = self.read(key)
        namespace = child(root, "Namespace")
        base = re.sub(r"/v\d+(?:_\d+){0,2}$", "", namespace.text or "")
        number_parts = (numbers if numbers[2] else numbers[:2] if numbers[1] else numbers[:1])
        namespace.text = base + "/v" + "_".join(map(str, number_parts))
        prefix = child(root, "Prefix")
        if prefix is not None and prefix.text:
            old_prefix = prefix.text
            stem = re.sub(r"-\d{4,6}$", "", old_prefix)
            prefix.text = stem + "-" + "".join(f"{part:02d}" for part in numbers[:2])
            if numbers[2]:
                prefix.text += f"{numbers[2]:02d}"
            for item in root.iter():
                if not isinstance(item.tag, str):
                    continue
                for field, value in item.attrib.items():
                    if field in {"type", "baseType", "extends", "owner", "facetRef"} and value.startswith(old_prefix + ":"):
                        item.set(field, prefix.text + value[len(old_prefix):])
        status = child(root, "Status")
        if status is None:
            status = insert(root, ET.Element(tag(root, "Status")), 1)
        status.text = "Draft"
        link = child(root, "PreviousVersionLocation")
        if link is None:
            link = insert(root, ET.Element(tag(root, "PreviousVersionLocation")), root.index(status) + 1)
        link.text = PurePosixPath(key).name
        self.write(new_key, root)
        return new_key

    def notes(self):
        path = self.work / "modeler-changes.json"
        if not path.is_file():
            path = self.source / "modeler-changes.json"
        entries = json.loads(path.read_text()) if path.is_file() else []
        if not isinstance(entries, list):
            raise ValueError("Expected a list of release change records")
        return entries

    def remove_note(self, library, entity, title):
        with self.editing():
            notes = self.notes()
            remaining = [entry for entry in notes
                         if (entry["library"], entry["entity"], entry["title"]) != (library, entity, title)]
            if len(remaining) == len(notes):
                raise ValueError("The release note no longer exists")
            write_atomic(self.work / "modeler-changes.json", json_bytes(remaining))

    def add_note(self, record):
        for field in ("library", "entity", "title", "use_case"):
            if not isinstance(record.get(field), str) or not record[field].strip():
                raise ValueError(f"Missing {field.replace('_', ' ')}")
        member(self.read(record["library"]), record["entity"])
        if not record.get("links") or any(not http_url(url) for url in record["links"]):
            raise ValueError("Add a link to the issue, use case or supporting specification")
        if record.get("examples") is not None:
            examples = record["examples"]
            if not isinstance(examples, list):
                raise ValueError("Examples must be a list")
            for example in examples:
                if not isinstance(example.get("name"), str) or not NCNAME.fullmatch(example["name"]):
                    raise ValueError("Each example needs a file-safe name without spaces")
                if not isinstance(example.get("value"), dict):
                    raise ValueError("Each example needs a JSON object value")
        with self.editing():
            notes = self.notes()
            identity = (record["library"], record["entity"], record["title"])
            notes = [note for note in notes
                     if (note["library"], note["entity"], note["title"]) != identity]
            notes.append(record)
            write_atomic(self.work / "modeler-changes.json", json_bytes(notes))


def member_position(root, kind):
    ordering = {"Service": 1, "Resource": 2}
    rank = ordering.get(kind, 0)
    return next((i for i, n in enumerate(root) if isinstance(n.tag, str)
                 and ordering.get(local(n), 0) > rank), len(root))


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def compare(old, new, ignore_docs=False, ignore_metadata=False, ignore_versions=False):
    """Compare model semantics, retaining field order and occurrence indices."""
    changes = []

    def record(path, field, before, after, impact):
        if before != after:
            changes.append({"path": path, "field": field, "before": before,
                            "after": after, "impact": impact})

    def index_attrs(node):
        values = dict(node.attrib)
        if ignore_versions:
            for name, value in values.items():
                values[name] = re.sub(r"-\d{4,6}:", ":", value)
                values[name] = re.sub(r"/v\d+(?:_\d+){0,2}$", "/v", values[name])
        return values

    def visit(left, right, path):
        documentation = any(step[0] in DOC for step in path)
        metadata = bool(path and path[0][0] in META)
        impact = "documentation" if documentation else "metadata" if metadata else "review"
        record(path, "text", (left.text or "").strip(), (right.text or "").strip(), impact)
        left_attrs, right_attrs = index_attrs(left), index_attrs(right)
        for key in sorted(left_attrs.keys() | right_attrs.keys()):
            record(path, key, left_attrs.get(key), right_attrs.get(key), impact)
        def index(parent):
            return {key: node for key, node in keyed(parent)
                    if not (ignore_docs and key[0] in DOC)
                    and not (not path and (key[0] == "CrcValue" or
                                           ignore_metadata and key[0] in META))}
        a, b = index(left), index(right)
        common = a.keys() & b.keys()
        a_order, b_order = [k for k in a if k in common], [k for k in b if k in common]
        if path and not documentation:
            record(path, "child order", a_order, b_order, impact)
        for key in dict.fromkeys([*a, *b]):
            if key in common:
                visit(a[key], b[key], [*path, key])
            else:
                classification = ("documentation" if documentation or key[0] in DOC else
                                  "metadata" if not path and key[0] in META else "review")
                record([*path, key], "node",
                       ET.tostring(a[key], encoding="unicode", with_tail=False) if key in a else None,
                       ET.tostring(b[key], encoding="unicode", with_tail=False) if key in b else None,
                       classification)

    visit(old, new, [])
    return changes
