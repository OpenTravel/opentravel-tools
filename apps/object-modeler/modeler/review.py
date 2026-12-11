"""Review a model change and package it for a version-controlled project."""
from difflib import diff_bytes, unified_diff
from io import BytesIO
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from lxml import etree as ET

from .model import compare, json_bytes, member, parse, serialize
from .publication import stage_output

PROJECT_NS = "http://www.OpenTravel.org/ns/OTA2/Project_v01_00"
P = f"{{{PROJECT_NS}}}"


def input_files(path):
    path = Path(path).resolve()
    if path.is_dir():
        return {p.relative_to(path).as_posix(): p for p in sorted(path.rglob("*.otm"))
                if p.is_file() and not p.is_symlink()}
    if path.suffix == ".otp":
        root = parse(path.read_bytes())
        inputs = {}
        for node in root.findall(P + "UnmanagedProjectItem"):
            value = node.findtext(P + "FileLocation")
            parts = urlsplit(value)
            if parts.scheme not in {"", "file"} or parts.netloc:
                raise ValueError(f"Cannot resolve project item offline: {value}")
            decoded = Path(unquote(parts.path))
            resolved = (path.parent / decoded).resolve()
            if resolved.is_file():
                inputs[value] = resolved
            else:
                raise ValueError(f"Missing project item {value}")
        if root.findall(P + "ManagedProjectItem"):
            raise ValueError("Materialize managed project libraries as local sources first")
        return inputs
    if path.suffix == ".otm" and path.is_file():
        return {path.name: path}
    raise ValueError("Select an OTM file, an unmanaged OTP project, or a model directory")


def compare_inputs(old, new, options, entity=None):
    before, after = input_files(old), input_files(new)
    if len(before) == len(after) == 1 and Path(old).suffix == Path(new).suffix == ".otm":
        a, b = (parse(next(iter(values.values())).read_bytes()) for values in (before, after))
        if entity:
            a, b = member(a, entity), member(b, entity)
        return [{"library": str(Path(new).name), **entry} for entry in compare(a, b, **options)]
    changes = []
    for key in sorted(before.keys() | after.keys()):
        if key not in before or key not in after:
            changes.append({"library": key, "field": "library", "path": [],
                            "before": key if key in before else None, "after": key if key in after else None,
                            "impact": "review"})
        else:
            a, b = (parse(values[key].read_bytes()) for values in (before, after))
            if before[key].read_bytes() != after[key].read_bytes():
                changes.extend({"library": key, **entry} for entry in compare(a, b, **options))
    return changes


def patch(workspace):
    pieces = []
    keys = workspace.edited()
    notes = "modeler-changes.json"
    if (workspace.work / notes).is_file():
        keys.append(notes)
    for key in keys:
        before = workspace.source / key
        after = workspace.work / key
        exists = before.is_file()
        left = BytesIO(before.read_bytes()).readlines() if exists else []
        right = BytesIO(after.read_bytes()).readlines()
        if left == right:
            continue
        def git_path(prefix):
            value = f"{prefix}/{key}"
            if re.search(r'\s|["\\]', value):
                return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t") + '"'
            return value
        first, second = git_path("a").encode(), git_path("b").encode()
        pieces.append(b"diff --git " + first + b" " + second + b"\n")
        if not exists:
            pieces.append(b"new file mode 100644\n")
        for line in diff_bytes(unified_diff, left, right, first if exists else b"/dev/null", second):
            pieces.append(line if line.endswith(b"\n") else line + b"\n\\ No newline at end of file\n")
    return b"".join(pieces)


def stage_project(workspace, output, selected):
    if not selected:
        raise ValueError("Supply the project library paths, including required dependencies")
    if Path(output).resolve().is_relative_to(workspace.source):
        raise ValueError("Choose an output directory outside the source")
    with stage_output(output) as stage:
        root = ET.Element(P + "Project", nsmap={"otp": PROJECT_NS})
        ET.SubElement(root, P + "projectId").text = "urn:opentravel:modeler:local-project"
        ET.SubElement(root, P + "name").text = "OpenTravel local compilation"
        ET.SubElement(root, P + "description").text = "Libraries selected in OpenTravel Modeler"
        for key in sorted(set(selected)):
            target = stage / "libraries" / key
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(workspace.data(key))
            node = ET.SubElement(root, P + "UnmanagedProjectItem", defaultItem="true")
            ET.SubElement(node, P + "FileLocation").text = target.relative_to(stage).as_posix()
        ET.indent(root, space="  ")
        (stage / "model.otp").write_bytes(serialize(root))


def prepare_pr(workspace, output):
    changes = patch(workspace)
    if not changes:
        raise ValueError("There are no local edits to review")
    notes = workspace.notes()
    rows = ["## Proposed model changes", ""]
    rows.extend(f"- `{key}`" for key in workspace.edited())
    for item in notes:
        rows.extend(["", "### " + item["title"], "", item["use_case"], "",
                     *("- " + url for url in item["links"])])
        for example in item.get("examples", []):
            rows.extend(["", "`" + example["name"] + "`", "", "```json",
                         json_bytes(example["value"]).decode().strip(), "```"])
    with stage_output(output) as stage:
        (stage / "review.patch").write_bytes(changes)
        (stage / "pr-body.md").write_text("\n".join(rows).rstrip() + "\n", encoding="utf-8")
