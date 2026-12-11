"""Build publication profiles from the editable repository with the OpenTravel compiler."""
from collections import Counter
import csv
from hashlib import sha256
from html import escape
import io
from pathlib import Path
import re
import shutil
from subprocess import PIPE, STDOUT, TimeoutExpired, run
from tempfile import TemporaryDirectory

from lxml import etree as ET

from .editorial import publish_overview
from .model import (TOOL, XSD, child, children, description, json_bytes, local,
                    member, members, named, parse, references, text)
from .occurrences import configured_bounds, enforce_bounds
from .publication import (APPINFO, AMPERSAND, Annotation, compatibility_fixtures, documentation,
                          html_file, link, manifest, notes_html, relative, repair_json, stage_output,
                          upgrade_openapi_exports, xsd_repair)
from .quality import artifact_files, inspect, load_json
from .review import stage_project
from .scope import branch_selection, dependency_closure

DEFAULT_COMPILER = TOOL / ".cache/legacy/schema-compiler-cli/target"
ENGINE = "org.opentravel.schemacompiler.cli.Main"
PHASES = {
    "XML": ("-X", "-W", "-O", "-E"),
    "JSON": ("-J", "-S", "-O", "-E"),
}


def compiler_jars(directory):
    files = sorted(path.resolve() for path in Path(directory).glob("*.jar")
                   if not path.name.endswith(("-sources.jar", "-javadoc.jar")))
    if not any(p.name.startswith("schema-compiler-cli-") for p in files):
        raise ValueError("Build the OpenTravel compiler with build-compiler.sh or supply its lib directory")
    return files


def launch(jars, project, work, output, flags):
    home, tmp = work / "home", work / "tmp"
    home.mkdir(exist_ok=True)
    tmp.mkdir(exist_ok=True)
    import os
    command = ["java", f"-Duser.home={home}", f"-Djava.io.tmpdir={tmp}", "-cp",
               os.pathsep.join(str(file) for file in jars), ENGINE,
               *flags, "-d", str(output), str(project)]
    try:
        completed = run(command, cwd=work, stdout=PIPE, stderr=STDOUT, timeout=240,
                        text=True, check=False)
    except TimeoutExpired as exc:
        raise ValueError("The OpenTravel compiler exceeded four minutes.") from exc
    findings = completed.stdout.replace(str(work) + "/", "")
    if completed.returncode or re.search(r"\[(?:Error|Fatal)\]|Exception in thread", findings, re.I):
        raise ValueError("OpenTravel compiler failed.\n" + findings[-14000:])
    if not output.exists():
        raise ValueError("The OpenTravel compiler did not produce a publication.\n" + findings[-4000:])
    return findings


def node_rows(node, depth=0):
    rows = []
    for field in children(node):
        kind = local(field)
        if kind in {"Documentation", "Example"}:
            continue
        title = named(field) or kind
        data = [field.get(key) for key in ("type", "extends", "facetRef") if field.get(key)]
        refs = " · ".join(link(url, url) for url in references(field) if url.startswith(("http:", "https:")))
        rows.append("<tr>"
                    f"<td>{'&nbsp;' * (depth * 3)}{escape(title)}</td><td>{escape(kind)}</td>"
                    f"<td>{escape(', '.join(data))}</td><td>{escape(description(field))}"
                    + (f"<br>{refs}" if refs else "") + "</td></tr>")
        rows.extend(node_rows(field, depth + 1))
    return rows


def generated_docs(root, source, scope, schema_dir):
    docs = root / "documentation"
    directory = docs / "index.html"
    libraries = []
    for key in scope:
        model = source.read(key)
        name = Path(key).stem
        lib = docs / name
        index = lib / "library-summary.html"
        entities = {}
        links = []
        for obj in members(model):
            entry_name = named(obj)
            if not re.fullmatch(r"[A-Za-z_][\w.\-]*", entry_name):
                continue
            entry = lib / (entry_name + ".html")
            if entry_name in entities:
                entry = lib / (entry_name + "_" + local(obj) + ".html")
            else:
                entities[entry_name] = (obj, entry)
            refs = " · ".join(link(url, url) for url in references(obj)
                              if url.startswith(("http:", "https:")))
            rows = "".join(node_rows(obj))
            html_file(entry, entry_name, f'<p>{link(name, index.name)}</p>'
                      f"<p>{escape(local(obj))} · {escape(description(obj))}</p>"
                      + (f"<p>{refs}</p>" if refs else "")
                      + ("<table><thead><tr><th>Field or facet</th><th>Kind</th><th>Assigned type"
                         "</th><th>Description</th></tr></thead><tbody>" + rows + "</tbody></table>"
                         if rows else ""))
            links.append((entry_name, local(obj), entry.name))
            for field in children(obj):
                facet = local(field)
                if facet in {"Summary", "Detail", "ID", "Shared", "Choice", "Custom", "Query"} and len(field):
                    facet_path = lib / f"{entry.stem}_{facet}.html"
                    facet_rows = "".join(node_rows(field))
                    html_file(facet_path, entry_name + " " + facet,
                              f"<p>{link(entry_name, entry.name)}</p><table>{facet_rows}</table>")
        candidate = schema_dir / (name + ".xsd")
        if candidate.is_file():
            schema = parse(candidate.read_bytes())
            for node in children(schema):
                annotation = node.find(f"{XS}annotation/{XS}appinfo/{{{APPINFO}}}OTA2Entity")
                wire_name = node.get("name", "")
                if annotation is None or not re.fullmatch(r"[A-Za-z_][\w.\-]*", wire_name):
                    continue
                mapped = entities.get(annotation.text)
                if not mapped:
                    continue
                obj, entry = mapped
                wire_doc = lib / (wire_name + ".html")
                if not wire_doc.is_file():
                    note = node.findtext(f"{XS}annotation/{XS}documentation") or description(obj)
                    html_file(wire_doc, wire_name, f"<p>{link(named(obj), entry.name)}</p>"
                              f"<p>{escape(note)}</p><p>{link('XML schema', relative(wire_doc, candidate))}</p>")
        body = f"<p>{escape(text(model, 'Namespace'))} · {escape(text(model, 'Status') or 'Draft')}</p>"
        body += "<ul>" + "".join(f"<li>{link(entry, file)} <small>{escape(kind)}</small></li>"
                                 for entry, kind, file in sorted(links)) + "</ul>"
        html_file(index, name, body)
        html_file(lib / "library-frame.html", name, body)
        libraries.append(f"<li>{link(name, relative(directory, index))}</li>")
    html_file(directory, "Model documentation", "<ul>" + "".join(libraries) + "</ul>")
    html_file(docs / "overview-frame.html", "Model documentation", "<ul>" + "".join(libraries) + "</ul>")
    return directory


def documented_members(workspace, scope, notes):
    annotations = []
    seen = set()
    for record in notes:
        key, entity = record["library"], record["entity"]
        if (key, entity) in seen or key not in scope:
            continue
        seen.add((key, entity))
        root = workspace.read(key)
        obj = member(root, entity)
        if description(obj):
            annotations.append(Annotation(Path(key).stem, text(root, "Namespace"), named(obj), "", "",
                                          "", description(obj), tuple(references(obj))))
        for area in ("Summary", "Detail", "ID", "Shared"):
            facet = child(obj, area)
            if facet is None:
                continue
            for field in children(facet):
                if local(field) in {"Element", "Attribute", "Indicator"} and references(field):
                    annotations.append(Annotation(Path(key).stem, text(root, "Namespace"), named(obj),
                                                  area, named(field), description(field),
                                                  description(field), tuple(references(field))))
    return annotations


XS = f"{{{XSD}}}"


def json_contract(document):
    textual_annotations = {"description", "title", "$comment"}
    extensions = {"x-otm-entity", "x-otm-library", "x-otm-references",
                  "x-otm-annotations", "x-otm-deprecation"}
    if isinstance(document, dict):
        return {key: value if key in {"const", "default", "enum"} else json_contract(value)
                for key, value in sorted(document.items())
                if not (key in textual_annotations and isinstance(value, str))
                and key not in extensions
                and not (key == "externalDocs" and isinstance(value, dict)
                         and isinstance(value.get("url"), str))}
    if isinstance(document, list):
        return [json_contract(value) for value in document]
    return document


def xml_contract(file):
    parsed = parse(AMPERSAND.sub(b"&amp;", file.read_bytes()))
    qnames = {"type", "base", "ref", "itemType", "substitutionGroup", "element", "message",
              "binding", "memberTypes"}

    def expand(node, value):
        tokens = value.split()
        return " ".join(f'{{{node.nsmap.get(prefix)}}}{name}' if sep and prefix in node.nsmap else token
                        for token in tokens for prefix, sep, name in [token.partition(":")])

    def item(node, top=False):
        if local(node) in {"annotation", "documentation"}:
            return None
        if node.tag == XS + "simpleType" and node.getparent() is not None and \
                node.getparent().get("use") == "prohibited":
            return None
        attrs = tuple(sorted((key, expand(node, value) if key in qnames else value)
                             for key, value in node.attrib.items()))
        descendants = [value for child_node in children(node) if (value := item(child_node)) is not None]
        return node.tag, attrs, (node.text or "").strip(), tuple(sorted(set(descendants)) if top else descendants)

    return item(parsed, top=True)


def compare_publications(reference, output):
    reference = Path(reference).resolve()
    if not reference.is_dir():
        raise ValueError(f"Reference publication is missing at {reference}")
    output = Path(output).resolve()
    old = {p.relative_to(reference).as_posix(): p for p in artifact_files(reference)}
    new = {p.relative_to(output).as_posix(): p for p in artifact_files(output)}
    def norm(file):
        if file.suffix in {".xsd", ".wsdl"}:
            return xml_contract(file)
        return json_contract(load_json(file))
    def is_contract(file):
        return file.suffix in {".xsd", ".wsdl", ".openapi", ".swagger"} or file.name.endswith(".schema.json")
    previous, current = ({name for name, path in collection.items() if is_contract(path)}
                         for collection in (old, new))
    changes = []
    for key in sorted(previous & current):
        if norm(old[key]) != norm(new[key]):
            changes.append(key)
    return {"reference_files": len(old), "rebuilt_files": len(new),
            "reference_contracts": len(previous), "rebuilt_contracts": len(current),
            "shared_contracts": len(previous & current),
            "normalized_contract_matches": len(previous & current) - len(changes),
            "missing_contracts": sorted(previous - current), "new_contracts": sorted(current - previous),
            "changed_contracts": changes, "missing_paths_by_category": dict(
                Counter(Path(key).suffix for key in old.keys() - new.keys()))}


def version_chart(stage, workspace, selected, libraries):
    data = io.StringIO(newline="")
    writer = csv.writer(data)
    writer.writerow(["Library", "Version", "Status", "Namespace", "Scope", "Source"])
    for key in libraries:
        info = workspace.metadata(key)
        writer.writerow([info["name"], info["version"], info["status"], info["namespace"],
                         "Selected" if key in selected else "Dependency", key])
    (stage / "library-versions.csv").write_text(data.getvalue())


def build_release(workspace, output, label, selected, libraries, compiler, reference=None,
                  compiler_options=None, overview=None, explicit_occurrence_limits=(),
                  *, branches=(), include_history=False):
    with workspace.export_snapshot(output) as inputs:
        if branches:
            selected = branch_selection(inputs, branches, include_history)
        else:
            selected = list(selected)
        libraries = libraries if libraries is not None else dependency_closure(inputs, selected)[0]
        return _build_release(inputs, output, label, selected, libraries, compiler, reference,
                              compiler_options, overview, explicit_occurrence_limits)


def _build_release(workspace, output, label, selected, libraries, compiler, reference,
                   compiler_options, overview, explicit_occurrence_limits):
    if not re.fullmatch(r"[\w.-]+", label):
        raise ValueError("Use a file-safe release identifier such as 2026A")
    jars = compiler_jars(compiler)
    options = compiler_options or {}
    option_keys = {"service_endpoint": "-s", "resource_base_url": "-p", "example_context": "-C"}
    unexpected = set(options) - option_keys.keys()
    if unexpected:
        raise ValueError(f"Unknown compiler options: {', '.join(sorted(unexpected))}")
    flags_by_profile = {key: [*flags, *(part for option, flag in option_keys.items()
                                      if option in options for part in (flag, options[option]))]
                        for key, flags in PHASES.items()}
    excluded = sorted(set(workspace.edited()) - set(libraries))
    bounds = configured_bounds(workspace, libraries, explicit_occurrence_limits)
    notes = [note for note in workspace.notes() if note["library"] in libraries]

    with stage_output(output) as stage:
        with TemporaryDirectory(prefix=".source-", dir=stage.parent) as scratch:
            work = Path(scratch)
            stage_project(workspace, work / "project", libraries)
            project = work / "project" / "model.otp"
            for name, flags in flags_by_profile.items():
                folder = stage / f"OpenTravel_2.0_{label}_{name}_Compiler_Output"
                build_log = launch(jars, project, work, folder, flags)
                if name == "JSON":
                    # Legacy CLI always also generates XML and SOAP for this flag combination.
                    for duplicate in ["schemas", "services"]:
                        if (folder / duplicate).is_dir():
                            shutil.rmtree(folder / duplicate)
                (stage / f"compiler-{name.lower()}.log").write_text(build_log, encoding="utf-8")
        xml = stage / f"OpenTravel_2.0_{label}_XML_Compiler_Output"
        json = stage / f"OpenTravel_2.0_{label}_JSON_Compiler_Output"
        annotations = documented_members(workspace, libraries, notes)
        for file in artifact_files(stage):
            if file.suffix == ".xsd":
                xsd_repair(file, [])
            elif file.name.endswith(".schema.json") or file.suffix in {".swagger", ".openapi"}:
                repair_json(file, stage, annotations)
        occurrence_evidence = enforce_bounds(stage, bounds)
        fixtures = compatibility_fixtures(stage, notes)
        (stage / "example-manifest.json").write_bytes(json_bytes(fixtures))
        notes_html(stage, notes, fixtures, "Changes linked to this release scope. The generated legacy "
                   "object and API examples are illustrative; the assigned examples are validated.",
                   "change-records.html" if overview else "release-notes.html")
        version_chart(stage, workspace, selected, libraries)
        xml_docs = generated_docs(xml, workspace, libraries, xml / "schemas")
        for key in libraries:
            lib = Path(key).stem
            path = json / "documentation" / lib / "library-frame.html"
            docs = xml / "documentation" / lib / "library-summary.html"
            html_file(path, lib, f"<p>{link('Library documentation', relative(path, docs))}</p>")
        json_docs = json / "documentation" / "index.html"
        docs_link = link("Browse models", relative(json_docs, xml_docs))
        html_file(json_docs, "JSON model documentation", f"<p>{docs_link}</p>")
        documentation(stage, "OpenTravel " + label + " source candidate",
                      [(xml / "schemas", [], list((xml / "schemas").glob("*.xsd"))),
                       (json / "json", list((json / "json").glob("*.schema.json")), [])])
        index = stage / "index.html"
        extra = [("Model documentation", xml_docs), ("Library version chart", stage / "library-versions.csv")]
        if overview:
            readme = publish_overview(stage, json / "json", overview, label, bool(notes))
            extra.append(("Publication README", readme))
        if reference:
            extra.append(("Comparison with the reference", stage / "comparison.json"))
        for profile in ("openapi", "swagger"):
            links = list(json.glob(f"{profile}/**/v*/*.{profile}"))
            if links:
                doc = stage / f"{profile}-index.html"
                html_file(doc, profile + " API contracts", "<ul>" + "".join(
                    f"<li>{link(file.stem, relative(doc, file))}</li>" for file in sorted(links)) + "</ul>")
                extra.append((profile + " APIs", doc))
        index.write_text(index.read_text().replace("</ul></main>", "".join(
            f"<li>{link(title, relative(index, file))}</li>" for title, file in extra) + "</ul></main>"))
        upgrade_openapi_exports(stage)
        if reference:
            comparison = compare_publications(reference, stage)
            (stage / "comparison.json").write_bytes(json_bytes(comparison))
        else:
            comparison = None
        quality = inspect(stage, require_current_openapi=True)
        (stage / "quality.json").write_bytes(json_bytes(quality))
        edition = {"release": label, "selected_libraries": selected,
                   "dependency_libraries": sorted(set(libraries) - set(selected)),
                   "excluded_local_edits": excluded,
                   "editable_source": {key: workspace.digest(key) for key in libraries},
                   "external_engine": {p.name: sha256(p.read_bytes()).hexdigest() for p in jars},
                   "engine_flags": flags_by_profile, "release_note_records": notes}
        if occurrence_evidence:
            edition["explicit_occurrence_limits"] = occurrence_evidence
        if overview:
            edition["editorial_overview"] = {overview.name: sha256(overview.read_bytes()).hexdigest()}
        manifest(stage, edition, "source publication")
    return quality, comparison, excluded
