"""Resolve publication profiles from repository branches and OTM imports."""
from collections import defaultdict, deque
from pathlib import Path, PurePosixPath
import re
from urllib.parse import urlsplit

from .model import XSD, local, text
from .quality import load_json

COMMON_V0 = "http://www.opentravel.org/OTM/Common/v0"
BUILTINS = {XSD, COMMON_V0, "http://www.opentravel.org/OTM/Common/message/v2"}


def profile(path):
    data = load_json(Path(path))
    if (not isinstance(data, dict) or not isinstance(data.get("id"), str)
            or not data["id"] or not isinstance(data.get("libraries"), list)
            or not data["libraries"]):
        raise ValueError("A release profile needs an id and a nonempty libraries list")
    return data


def branch_selection(workspace, branches, history=False):
    clean = []
    for branch in branches:
        path = PurePosixPath(branch)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise ValueError(f"Select a model branch relative to the source: {branch}")
        clean.append(path)
    selected = {}
    for library in workspace.catalog():
        file = PurePosixPath(library["path"])
        if any(path == file or path in file.parents for path in clean):
            family = re.sub(r"_\d+_\d+_\d+\.otm$", "", library["path"])
            version = tuple(map(int, library["version"].split("."))) if library["version"] else ()
            key = library["path"] if history else family
            if key not in selected or version > selected[key][0]:
                selected[key] = (version, library["path"])
    if not selected:
        raise ValueError("No OTM libraries match the selected branches")
    return sorted(value for _, value in selected.values())


def dependency_closure(workspace, selected):
    catalog = defaultdict(list)
    for library in workspace.catalog():
        catalog[library["namespace"]].append(library)
    result = set(selected)
    unresolved = set()
    pending = deque(sorted(result))

    def add(key):
        if key not in result:
            result.add(key)
            pending.append(key)

    while pending:
        key = pending.popleft()
        doc = workspace.read(key)
        named_imports = defaultdict(set)
        for entity in doc.iter():
            if not isinstance(entity.tag, str) or local(entity) == "Import":
                continue
            for value in entity.attrib.values():
                match = re.fullmatch(r"([\w.-]+):([A-Za-z_][\w.\-]*)(?:#[\w.\-]+)?", value)
                if match:
                    named_imports[match[1]].add(match[2])
        for node in doc.findall("{*}Import"):
            namespace = node.get("namespace")
            prefix = node.get("prefix")
            if namespace in BUILTINS:
                continue
            hints = {Path(urlsplit(hint).path).name for hint in node.get("fileHints", "").split()}
            matches = catalog[namespace]
            context = PurePosixPath(key).parts[0]
            nearby = [lib for lib in matches if lib["path"].split("/")[0] == context]
            matches = nearby or matches
            if hints:
                hinted = [lib for lib in matches if Path(lib["path"]).name in hints]
                for lib in hinted:
                    add(lib["path"])
            else:
                hinted = []
            for name in named_imports[prefix]:
                sources = [lib for lib in matches
                           if any(node["name"] == name for node in lib["members"])]
                preferred = [lib for lib in hinted if lib in sources]
                sources = preferred or sources
                if len(sources) == 1:
                    add(sources[0]["path"])
                elif sources:
                    # Prefer a library already in this release profile. Report unresolved ambiguity otherwise.
                    explicit = [lib for lib in sources if lib["path"] in result]
                    if len(explicit) != 1:
                        unresolved.add((key, f"{prefix}:{name}"))
                else:
                    unresolved.add((key, f"{prefix}:{name}"))
        previous = text(doc, "PreviousVersionLocation")
        if previous:
            previous_name = Path(urlsplit(previous).path).name
            if previous_name:
                previous_path = (PurePosixPath(key).parent / previous_name).as_posix()
                if workspace.get_path(workspace.source, previous_path).is_file() or \
                        workspace.get_path(workspace.work, previous_path).is_file():
                    add(previous_path)
    return sorted(result), sorted(unresolved)
