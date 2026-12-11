"""Export and audit a publication candidate with scoped annotation changes."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from lxml import etree as ET

from .openapi import upgrade as upgrade_openapi
from .model import (META, XSD, child, children, compare, description, json_bytes, keyed,
                    local, named, parse, references, serialize, text)
from .quality import artifact_files, inspect, load_json, local_target, mappings

APPINFO = "http://www.OpenTravel.org/ns/OTA2/AppInfo_v01_00"
AMPERSAND = re.compile(rb"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[\da-fA-F]+;)")


@contextmanager
def stage_output(destination):
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError(f"Choose a new output directory: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".modeler-", dir=destination.parent) as staging:
        stage = Path(staging) / "publication"
        stage.mkdir()
        yield stage
        if destination.exists():
            raise ValueError(f"Output appeared during the build: {destination}")
        stage.rename(destination)


def page(title, body):
    return ("<!doctype html><html lang='en'><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            f"<title>{escape(title)}</title><style>body{{font:16px system-ui;color:#202c37;"
            "max-width:64rem;margin:3rem auto;padding:0 1.25rem;line-height:1.55}"
            "a{color:#205e78}code,pre{background:#edf2f4}pre{padding:1rem;overflow:auto}"
            "li{margin:.4rem 0}</style>"
            f"<main><h1>{escape(title)}</h1>{body}</main></html>\n")


def link(label, href):
    return f'<a href="{escape(href, quote=True)}">{escape(label)}</a>'


def relative(origin, target):
    from urllib.parse import quote
    return quote(os.path.relpath(target, origin.parent).replace(os.sep, "/"), safe="/")


def html_file(path, title, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page(title, body), encoding="utf-8")


def manifest(root, inputs, mode):
    files = {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
             for p in artifact_files(root) if p.name != "manifest.json"}
    data = {"format": 1, "builder": "OpenTravel Modeler 0.1.0", "mode": mode,
            "inputs": inputs, "files": files}
    (root / "manifest.json").write_bytes(json_bytes(data))
    return data


@dataclass(frozen=True)
class Annotation:
    library: str
    namespace: str
    entity: str
    facet: str
    field: str
    previous: str
    summary: str
    urls: tuple


def annotations(workspace):
    result = []
    for key in workspace.edited():
        try:
            old = workspace.read(key, baseline=True)
        except FileNotFoundError as exc:
            raise ValueError(f"{key} is new. Use source compilation for structural edits.") from exc
        new = workspace.read(key)
        edits = compare(old, new, ignore_docs=True)
        if edits:
            raise ValueError(f"{key} has a structural or metadata change. Use source compilation.")
        matching = dict(keyed(new))
        for obj_key, old_object in keyed(old):
            if obj_key[0] in META:
                continue
            new_object = matching[obj_key]
            if not compare(old_object, new_object):
                continue

            def walk(left, right, path=()):
                left_doc, right_doc = child(left, "Documentation"), child(right, "Documentation")
                old_notes, new_notes = description(left), description(right)
                old_refs, new_refs = references(left), references(right)
                def other_doc(node):
                    return [ET.tostring(n, encoding="unicode", with_tail=False)
                            for n in children(node) if local(n) not in {"Description", "Reference"}
                            ] if node is not None else []
                if other_doc(left_doc) != other_doc(right_doc):
                    raise ValueError("The compatibility export supports descriptions and reference links")
                if old_notes != new_notes or old_refs != new_refs:
                    if len(path) > 2 or (path and path[-1][0] not in {"Attribute", "Element", "Indicator"}):
                        raise ValueError(f"No proven wire mapping for {named(old_object)} {path}")
                    facet = path[0][0] if len(path) == 2 else ""
                    field = path[-1][1] if path else ""
                    result.append(Annotation(Path(key).stem, text(new, "Namespace"), named(old_object),
                                             facet, field, old_notes, new_notes, tuple(new_refs)))
                if compare(left, right) and [ET.tostring(n, with_tail=False)
                                            for n in left.findall(f"{{*}}Example")] != [
                        ET.tostring(n, with_tail=False) for n in right.findall(f"{{*}}Example")]:
                    raise ValueError("Use linked release fixtures for compatibility examples")
                rights = dict(keyed(right))
                for subkey, desc in keyed(left):
                    if subkey[0] not in {"Documentation", "Example"} and subkey in rights:
                        walk(desc, rights[subkey], (*path, subkey))

            walk(old_object, new_object)
    return result


def same_text(first, second):
    return " ".join((first or "").split()) == " ".join((second or "").split())


def patch_xsd(root, item):
    if root.get("targetNamespace") != item.namespace:
        return 0
    ns = {"x": XSD, "ota": APPINFO}
    count = 0
    for decl in root.xpath("./x:*[x:annotation/x:appinfo/ota:OTA2Entity=$entity]",
                           namespaces=ns, entity=item.entity):
        name = decl.get("name", "")
        implied = item.entity + "_" + item.facet
        if item.facet and name not in {item.entity, implied}:
            continue
        targets = [decl]
        if item.field:
            targets = decl.xpath(".//x:element[@name=$field] | .//x:attribute[@name=$field]"
                                 " | .//x:element[substring-after(@ref, ':')=$field]",
                                 namespaces=ns, field=item.field)
        for target in targets:
            docs = target.xpath("./x:annotation/x:documentation[@source='Description']", namespaces=ns)
            if docs and not same_text(docs[0].text, item.previous):
                continue
            if not docs and item.previous:
                continue
            note = target.find(f"{{{XSD}}}annotation")
            if note is None:
                note = ET.Element(f"{{{XSD}}}annotation")
                target.insert(0, note)
            node = docs[0] if docs else ET.Element(f"{{{XSD}}}documentation", source="Description")
            if not docs:
                note.insert(0, node)
            node.text = item.summary
            for old in note.xpath("./x:documentation[@source='Reference']", namespaces=ns):
                note.remove(old)
            for url in item.urls:
                ET.SubElement(note, f"{{{XSD}}}documentation", source="Reference").text = url
            count += 1
    return count


def xsd_repair(file, items):
    original = file.read_bytes()
    data = original
    try:
        root = parse(data)
    except ET.XMLSyntaxError:
        # The legacy compiler sometimes emitted raw ampersands in documentation.
        # Limit recovery to annotation text and still require a strict parse.
        data = re.sub(rb"(<(?:\w+:)?documentation\b[^>]*>)(.*?)(</(?:\w+:)?documentation>)",
                      lambda m: m[1] + AMPERSAND.sub(b"&amp;", m[2]) + m[3], data, flags=re.S)
        root = parse(data)
    changed = {}
    repaired = data != original
    if file.name == "OTA2_Message_v2.0.0.xsd":
        inline = root.xpath(
            ".//x:attribute[@name='sequenceLocation'][@use='prohibited']/x:simpleType",
            namespaces={"x": XSD})
        for item in inline:
            item.getparent().remove(item)
        repaired = repaired or bool(inline)
    for item in items:
        hits = patch_xsd(root, item)
        if hits:
            changed[item] = hits
    if changed or repaired:
        file.write_bytes(serialize(root) if changed or file.name == "OTA2_Message_v2.0.0.xsd" else data)
    return repaired, changed


def json_patch(document, item):
    count = 0
    for name, value in document.get("definitions", {}).items():
        info = value.get("x-otm-entity", {})
        if name not in {item.entity, item.entity + "_" + item.facet} and (
                info.get("EntityName") != item.entity or item.facet):
            continue
        prop = value.get("properties", {}).get(item.field) if item.field else value
        if not isinstance(prop, dict):
            continue
        if not same_text(prop.get("description"), item.previous):
            # DEx omitted descriptions from some top-level core definitions.
            if item.field or "description" in prop:
                continue
        prop["description"] = item.summary
        if item.urls:
            prop["x-otm-references"] = list(item.urls)
        count += 1
    return count


def repair_json(file, stage, items):
    data = load_json(file)
    repair_count = 0
    changes = {}
    xml_extensions = {id(node["x-xml-schema"]) for node in mappings(data)
                      if isinstance(node.get("x-xml-schema"), dict)}
    for obj in mappings(data):
        ref = obj.get("$ref")
        if ref == "built-ins/OTA2_BuiltIns_v2.0.0.otm#/definitions/String_EnumExtension":
            target = file.parent / "OTM_BuiltIns.schema.json"
            if not target.is_file():
                raise ValueError(f"No JSON built-in found for {file}")
            built_in = load_json(target)
            if "String_EnumExtension" not in built_in["definitions"]:
                # Match the restrictions in the XML built-in.
                built_in["definitions"]["String_EnumExtension"] = {
                    "type": "string", "minLength": 1, "maxLength": 128}
                target.write_bytes(json_bytes(built_in))
            obj["$ref"] = target.name + "#/definitions/String_EnumExtension"
            repair_count += 1
        key = "$xml-ref" if "$xml-ref" in obj else "$ref" if id(obj) in xml_extensions else ""
        xml_ref = obj.get(key)
        if xml_ref:
            target, fragment = local_target(stage, file, xml_ref)
            if target is not None and not target.is_file():
                candidates = sorted(p for p in file.parent.glob(f"*/{target.name}") if p.is_file())
                if len(candidates) == 1:
                    obj[key] = relative(file, candidates[0]) + ("#" + fragment if fragment else "")
                    repair_count += 1
    for item in items:
        major = item.library.rsplit("_", 3)[1]
        library = item.library.rsplit("_", 3)[0]
        if file.name == f"{library}_{major}.schema.json" or file.name in {
                f"{item.library}.schema.json", f"{item.library}_Trim.schema.json"}:
            hits = json_patch(data, item)
            if hits:
                changes[item] = hits
    if repair_count or changes:
        file.write_bytes(json_bytes(data))
    return repair_count, changes


def upgrade_openapi_exports(stage):
    """Migrate each generated API in staging before publishing any of them."""
    for file in artifact_files(stage):
        if file.suffix != ".openapi":
            continue
        document = load_json(file)
        try:
            changed = upgrade_openapi(document)
        except ValueError as exc:
            raise ValueError(f"{file.relative_to(stage)}: {exc}") from exc
        if changed:
            file.write_bytes(json_bytes(document))


def update_legacy_docs(root, items):
    for doc in root.rglob("*.html"):
        applicable = [item for item in items if doc.parent.name == item.library
                      and doc.stem in {item.entity, item.entity + "_" + item.facet,
                                       item.entity + "_Summary"}]
        if not applicable:
            continue
        html = doc.read_text(encoding="utf-8")
        original = html
        for item in applicable:
            if item.previous:
                html = html.replace(escape(item.previous, quote=False), escape(item.summary, quote=False))
            if item.urls and html != original:
                refs = "<p>References " + " · ".join(link(url, url) for url in item.urls) + "</p>"
                html = html.replace("</body>", refs + "</body>").replace("</BODY>", refs + "</BODY>")
        if html != original:
            doc.write_text(html, encoding="utf-8")


def documentation(root, title, schema_locations):
    index = root / "index.html"
    entries = []
    for directory, json_files, xsd_files in schema_locations:
        relative_index = directory / "index.html"
        names = [f"<li>{link(file.name, relative(relative_index, file))}</li>"
                 for file in sorted([*json_files, *xsd_files])]
        html_file(relative_index, title + " contracts", "<ul>" + "".join(names) + "</ul>")
        entries.append(f"<li>{link(directory.name, relative(index, relative_index))}</li>")
    artifacts = [("Release notes", root / "release-notes.html"),
                 ("Quality evidence", root / "quality.json"),
                 ("Scope and checksums", root / "manifest.json"),
                 ("Example assignments", root / "example-manifest.json")]
    entries.extend(f"<li>{link(label, relative(index, target))}</li>" for label, target in artifacts)
    html_file(index, title, "<p>Start with the release notes and choose the appropriate schema. "
              "The example manifest gives the validation context for each new fixture.</p><ul>"
              + "".join(entries) + "</ul>")


def notes_html(root, notes, fixtures, intro, filename="release-notes.html"):
    rows = []
    for record in notes:
        links = " · ".join(link(url, url) for url in record["links"])
        related = [f'<li>{link(Path(fixture["example"]).stem, fixture["example"])}</li>'
                   for fixture in fixtures if fixture.get("entity") == record["entity"]]
        rows.append(f'<section><h2>{escape(record["title"])}</h2>'
                    f'<p><code>{escape(record["library"])} / {escape(record["entity"])}</code></p>'
                    f'<p>{escape(record["use_case"])}</p><p>{links}</p>'
                    + ("<ul>" + "".join(related) + "</ul>" if related else "") + "</section>")
    html_file(root / filename, "Linked changes" if filename == "change-records.html" else "Release notes",
              f"<p>{escape(intro)}</p>" + "".join(rows))


def compatibility_fixtures(root, notes):
    result = []
    for record in notes:
        library = Path(record["library"]).stem
        name = record["entity"]
        major_name = "_".join(library.split("_")[:-2])
        candidates = list(root.glob(f"*/json/{major_name}.schema.json"))
        for example in record.get("examples", []):
            if len(candidates) != 1:
                raise ValueError(f"No unique full JSON schema for example {name}")
            schema = candidates[0]
            definition = f"/definitions/{name}"
            entry = load_json(schema)["definitions"].get(name)
            if entry is None:
                raise ValueError(f"No JSON definition for {name}")
            value = dict(example["value"])
            if "@type" in entry.get("required", []) and "@type" not in value:
                value = {"@type": name, **value}
            folder = root / "review-examples" / library
            folder.mkdir(parents=True, exist_ok=True)
            json_path = folder / (example["name"] + ".json")
            if json_path.exists():
                raise ValueError(f"Duplicate example name {example['name']}")
            json_path.write_bytes(json_bytes(value))
            result.append({"entity": name, "example": json_path.relative_to(root).as_posix(),
                           "schema": schema.relative_to(root).as_posix(), "definition": definition})
            if example.get("xml"):
                xml = parse(example["xml"].encode())
                candidates_xsd = list(root.glob(f"*/schemas/{library}.xsd"))
                if len(candidates_xsd) != 1:
                    raise ValueError(f"No unique full XSD for example {name}")
                xml_path = folder / (example["name"] + ".xml")
                xml_path.write_bytes(serialize(xml))
                result.append({"entity": name, "example": xml_path.relative_to(root).as_posix(),
                               "schema": candidates_xsd[0].relative_to(root).as_posix()})
    return result


def compatibility_export(workspace, reference, output):
    with workspace.export_snapshot(output) as inputs:
        return _compatibility_export(inputs, reference, output)


def _compatibility_export(workspace, reference, output):
    reference = Path(reference).resolve()
    output = Path(output).resolve()
    if not reference.is_dir() or output.is_relative_to(reference):
        raise ValueError("Choose an existing candidate and a separate output directory")
    edits = annotations(workspace)
    baseline = {p.relative_to(reference).as_posix(): sha256(p.read_bytes()).hexdigest()
                for p in artifact_files(reference)}
    with stage_output(output) as stage:
        for key in baseline:
            target = stage / key
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(reference / key, target)

        hits = {item: {"xsd": 0, "json": 0} for item in edits}
        repairs = {"xsd files": 0, "JSON and API references": 0}
        for file in artifact_files(stage):
            if file.suffix == ".xsd":
                fixed, changes = xsd_repair(file, edits)
                repairs["xsd files"] += int(fixed)
                kind = "xsd"
            elif file.name.endswith(".schema.json") or file.suffix in {".swagger", ".openapi"}:
                fixed, changes = repair_json(file, stage, edits)
                repairs["JSON and API references"] += fixed
                kind = "json"
            else:
                continue
            for item, count in changes.items():
                hits[item][kind] += count
        for item, counts in hits.items():
            if not all(counts.values()):
                raise ValueError(f"Cannot export {item.entity} {item.field}: found {counts}")

        update_legacy_docs(stage, edits)
        notes = workspace.notes()
        fixtures = compatibility_fixtures(stage, notes)
        (stage / "example-manifest.json").write_bytes(json_bytes(fixtures))
        notes_html(stage, notes, fixtures, "Compatibility export of the supplied publication. "
                   "The original artifacts are retained with scoped annotation and reference repairs.")
        locations = [(folder, list(folder.glob("*.schema.json")), list(folder.glob("*.xsd")))
                     for folder in [*stage.glob("*/json"), *stage.glob("*/schemas")]]
        documentation(stage, "OpenTravel compatibility candidate", locations)
        # Supply the missing JSON library frame targets advertised by the legacy overview.
        for folder in stage.glob("*_JSON_Compiler_Output/documentation"):
            for xsd in stage.glob("*_XML_Compiler_Output/schemas/*_*_*_*.xsd"):
                if not re.search(r"_\d+_\d+_\d+$", xsd.stem):
                    continue
                frame = folder / xsd.stem / "library-frame.html"
                if not frame.is_file():
                    schema_name = "_".join(xsd.stem.split("_")[:-2]) + ".schema.json"
                    schema = folder.parent / "json" / schema_name
                    xml_doc = next(stage.glob(f"*_XML_Compiler_Output/documentation/"
                                              f"{xsd.stem}/library-summary.html"), None)
                    targets = ([schema] if schema.is_file() else []) + ([xml_doc] if xml_doc else [])
                    html_file(frame, xsd.stem, "<ul>" + "".join(
                        f"<li>{link(target.name, relative(frame, target))}</li>" for target in targets) + "</ul>")
        upgrade_openapi_exports(stage)
        quality = inspect(stage, require_current_openapi=True)
        (stage / "quality.json").write_bytes(json_bytes(quality))
        details = {"reference_files": len(baseline), "retained_paths": len(baseline),
                   "byte_identical": sum(sha256((stage / key).read_bytes()).hexdigest() == value
                                         for key, value in baseline.items()), "repairs": repairs,
                   "projected": [{"entity": item.entity, "facet": item.facet, "field": item.field,
                                  **counts} for item, counts in hits.items()]}
        (stage / "comparison.json").write_bytes(json_bytes(details))
        source = {key: workspace.digest(key) for key in workspace.edited()}
        if (workspace.work / "modeler-changes.json").is_file():
            source["modeler-changes.json"] = sha256((workspace.work / "modeler-changes.json").read_bytes()).hexdigest()
        manifest(stage, {"reference": baseline, "editable_source": source}, "compatibility")
    return details, quality
