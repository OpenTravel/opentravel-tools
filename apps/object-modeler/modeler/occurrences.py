"""Preserve explicit high occurrence limits that the legacy compiler emits as unbounded."""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .model import XSD, json_bytes, member, parse, serialize, text
from .quality import artifact_files, load_json

XS = f"{{{XSD}}}"


@dataclass(frozen=True)
class Bound:
    library_stem: str
    namespace: str
    entity: str
    field: str
    limit: int


def configured_bounds(workspace, libraries, selections):
    bounds = []
    for library, entity, field in selections:
        if library not in libraries:
            raise ValueError(f"Occurrence rule refers to a library outside the release scope: {library}")
        document = workspace.read(library)
        fields = [node for node in member(document, entity).findall(".//{*}Element")
                  if node.get("name") == field]
        if len(fields) != 1 or int(fields[0].get("repeat", "0")) <= 5000:
            raise ValueError(f"Expected one high, explicit repeat count for {entity}.{field}")
        bounds.append(Bound(Path(library).stem, text(document, "Namespace"), entity, field,
                            int(fields[0].get("repeat"))))
    return bounds


def patch_xml(file, bounds):
    doc = parse(file.read_bytes())
    count = Counter()
    for bound in bounds:
        if (doc.get("targetNamespace") != bound.namespace
                or file.stem not in {bound.library_stem, bound.library_stem + "_Trim"}):
            continue
        entity = doc.find(f"{XS}complexType[@name='{bound.entity}']")
        if entity is None:
            continue
        fields = [node for node in entity.iter(XS + "element")
                  if node.get("name", node.get("ref", "").rsplit(":", 1)[-1]) == bound.field]
        if len(fields) != 1 or fields[0].get("maxOccurs") != "unbounded":
            raise ValueError(f"Expected one unbounded XML field for {bound.entity}.{bound.field} in {file}")
        fields[0].set("maxOccurs", str(bound.limit))
        count[bound] += 1
    if count:
        file.write_bytes(serialize(doc))
    return count


def patch_json(file, bounds):
    doc = load_json(file)
    definitions = (doc.get("definitions") or doc.get("components", {}).get("schemas") or {})
    count = Counter()
    for bound in bounds:
        major = "_".join(bound.library_stem.split("_")[:-2])
        if file.name not in {f"{major}.schema.json", f"{major}_Trim.schema.json"}:
            # Embedded API definitions identify the model entity independently of its schema filename.
            if not file.name.endswith((".defs.openapi", ".defs.swagger")):
                continue
            names = [name for name, model in definitions.items()
                     if model.get("x-otm-entity", {}).get("EntityName") == bound.entity]
        else:
            names = [bound.entity] if bound.entity in definitions else []
        if len(names) > 1:
            raise ValueError(f"Ambiguous API definitions for {bound.entity} in {file}")
        for name in names:
            field = definitions[name].get("properties", {}).get(bound.field)
            if not field or field.get("type") != "array" or "maxItems" in field:
                raise ValueError(f"Expected one uncapped JSON array for {bound.entity}.{bound.field} in {file}")
            field["maxItems"] = bound.limit
            count[bound] += 1
    if count:
        file.write_bytes(json_bytes(doc))
    return count


def enforce_bounds(root, bounds):
    evidence = {bound: {"xml": [], "json": []} for bound in bounds}
    if not evidence:
        return []
    xml_names = {f"{bound.library_stem}{suffix}.xsd" for bound in bounds for suffix in ("", "_Trim")}
    json_names = {f"{'_'.join(bound.library_stem.split('_')[:-2])}{suffix}.schema.json"
                  for bound in bounds for suffix in ("", "_Trim")}
    for file in artifact_files(root):
        if file.name in xml_names:
            target, found = "xml", patch_xml(file, bounds)
        elif file.name in json_names or file.name.endswith((".defs.openapi", ".defs.swagger")):
            target, found = "json", patch_json(file, bounds)
        else:
            continue
        for bound in found:
            evidence[bound][target].append(file.relative_to(root).as_posix())
    for bound, files in evidence.items():
        if not all(files.values()):
            raise ValueError(f"Missing XML or JSON occurrence rule target for {bound.entity}.{bound.field}")
    return [{"entity": bound.entity, "field": bound.field, "limit": bound.limit, **files}
            for bound, files in evidence.items()]
