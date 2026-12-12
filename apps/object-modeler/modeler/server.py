"""Local browser interface for an OpenTravel editing workspace."""
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from mimetypes import guess_type
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from lxml import etree as ET

from .compile import compile_preview
from .editorial import overview_source
from .model import (NCNAME, TOOL, compare, json_bytes, local, member, named,
                    render_tree, tag, text, validate)
from .publication import compatibility_export
from .review import patch
from .release import DEFAULT_COMPILER, build_release
from .scope import profile

DIST = TOOL / "dist"
STATIC_FILE = re.compile(r"/(?:assets/[A-Za-z0-9_.-]+|LICENSE\.txt|NOTICE\.txt|CHANGELOG\.md)")


def usage(workspace, key, entity):
    root = workspace.read(key)
    target = named(member(root, entity))
    target_ns = text(root, "Namespace")
    result = []
    for library in workspace.catalog():
        source = workspace.read(library["path"])
        prefixes = {node.get("prefix") for node in source.findall("{*}Import")
                    if node.get("namespace") == target_ns}
        if library["namespace"] == target_ns:
            prefixes.add(text(source, "Prefix"))
        candidates = {prefix + ":" + target for prefix in prefixes if prefix}
        if library["path"] == key:
            candidates.add(target)
        if not candidates:
            continue
        counts = Counter()
        for node in source.iter():
            if not isinstance(node.tag, str):
                continue
            properties = [k for k, value in node.attrib.items() if k not in {"name", "literal"}
                          and (value in candidates or value.rsplit("/", 1)[0] in candidates)]
            if properties:
                owner = node
                while owner.getparent() is not None and owner.getparent() != source:
                    owner = owner.getparent()
                for prop in properties:
                    counts[(named(owner), local(owner), named(node) or local(node), prop)] += 1
        result.extend({"library": library["path"], "entity": entity, "kind": kind,
                       "field": field, "attribute": attribute, "count": count}
                      for (entity, kind, field, attribute), count in counts.items())
    return result


def new_member_xml(root, kind, name):
    if not NCNAME.fullmatch(name):
        raise ValueError("Use an XML name such as MyObject")
    template = {
        "CoreObject": [("Aliases", {}), ("Simple", {"type": "ota2:Empty"}), ("Summary", {}),
                       ("Detail", {})],
        "BusinessObject": [("Aliases", {}), ("ID", {}), ("Summary", {}), ("Detail", {})],
        "ChoiceObject": [("Aliases", {}), ("Shared", {})],
        "Simple": [],
        "Enumeration_Closed": [("Value", {"literal": "Example", "label": ""})],
        "Enumeration_Open": [("Value", {"literal": "Example", "label": ""})],
        "ValueWithAttrs": [],
        "Resource": [],
    }
    if kind not in template:
        raise ValueError(f"No starter template for {kind}")
    node = ET.Element(tag(root, kind), nsmap=root.nsmap, name=name)
    def xtype(namespace):
        return next((item.get("prefix") for item in root.findall("{*}Import")
                     if item.get("namespace") == namespace and item.get("prefix")), None)
    if kind in {"Simple", "ValueWithAttrs"}:
        node.set("type", (xtype("http://www.w3.org/2001/XMLSchema") or "xsd") + ":string")
    if kind == "Resource":
        node.set("abstract", "false")
        node.set("firstClass", "true")
        node.set("basePath", "/" + name)
    for name, attrs in template[kind]:
        if name == "Simple":
            base = xtype("http://www.opentravel.org/OTM/Common/v0")
            if base:
                attrs = {"type": base + ":Empty"}
        ET.SubElement(node, tag(root, name), **attrs)
    ET.indent(node, space="    ")
    return ET.tostring(node, encoding="unicode")


def member_payload(root, entity, digest):
    node = member(root, entity)
    return {"tree": render_tree(node), "xml": ET.tostring(node, encoding="unicode", with_tail=False),
            "digest": digest}


def serve(workspace, port, *, reference=None, release_profile=None, compiler=DEFAULT_COMPILER,
          exports=TOOL / "exports", github=None, release_preview=None):
    if not (DIST / "index.html").is_file():
        raise ValueError("Run npm ci and npm run build before starting the editor")
    configured = profile(release_profile) if release_profile else None

    def export(workspace, data):
        selected = data.get("name", "")
        if not NCNAME.fullmatch(selected):
            raise ValueError("Choose a folder name with letters, numbers, dashes or underscores")
        path = exports / selected
        mode = data.get("profile")
        if mode == "compatibility" and reference is not None:
            _, result = compatibility_export(workspace, reference, path)
        elif mode == "release":
            branches = data.get("branches", [])
            overview = None
            options = {}
            limits = ()
            compare_to = None
            if branches:
                primary = ()
                label = data.get("label") or "branch"
            elif configured:
                primary = configured["libraries"]
                options = configured.get("compiler_options", {})
                limits = configured.get("explicit_occurrence_limits", ())
                label = data.get("label") or configured["id"]
                if label == configured["id"]:
                    overview = overview_source(release_profile, configured)
                    compare_to = reference
            else:
                raise ValueError("Enter a model branch or configure a publication profile")
            result, _, excluded = build_release(
                workspace, path, label, primary, None, compiler, compare_to, options, overview, limits,
                branches=branches, include_history=data.get("history", False),
            )
            result["excluded_local_edits"] = excluded
        elif mode == "native":
            result = compile_preview(workspace, [(data["library"], data["entity"])], path)
        else:
            raise ValueError("Choose an available export profile")
        return {"directory": str(path.resolve()), "quality": result}

    class Handler(BaseHTTPRequestHandler):
        def send_bytes(self, payload, content_type, status=200, attachment=False):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; "
                             "script-src 'self'; style-src 'self'; connect-src 'self'; "
                             "img-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            if attachment:
                self.send_header("Content-Disposition", 'attachment; filename="model-review.patch"')
            self.end_headers()
            self.wfile.write(payload)

        def reply(self, response, status=200):
            self.send_bytes(json_bytes(response), "application/json; charset=utf-8", status)

        def authorized(self, modifying=False):
            expected = f"127.0.0.1:{self.server.server_port}"
            origin = self.headers.get("Origin")
            if self.headers.get("Host") != expected or (modifying and origin != "http://" + expected):
                self.reply({"error": "Use the exact local URL displayed by the modeler"}, 403)
                return False
            return True

        def do_GET(self):
            if github is None:
                self.get(workspace)
            else:
                with github.lock:
                    self.get(github.workspace)

        def get(self, workspace):
            if not self.authorized():
                return
            request = urlsplit(self.path)
            args = {key: values[0] for key, values in parse_qs(request.query).items()}
            try:
                if request.path == "/api/catalog":
                    self.reply(workspace.catalog() if workspace else [])
                elif request.path == "/api/workspace":
                    state = {"publicationProfile": configured["id"] if configured else None,
                             "compatibility": reference is not None}
                    if github:
                        state["github"] = github.status()
                    self.reply(state)
                elif github and request.path == "/api/github/issues":
                    self.reply(github.assigned_issues())
                elif release_preview and request.path == "/api/release-preview":
                    self.reply(release_preview.read(args.get("pr")))
                elif release_preview and request.path == "/api/release-preview/artifact":
                    self.reply(release_preview.artifact(args["sha"], args["base"], args["path"]))
                elif workspace is None and request.path.startswith("/api/"):
                    self.reply({"error": "Open an assigned issue first"}, 409)
                elif request.path == "/api/library":
                    key = args["library"]
                    root, digest = workspace.snapshot(key)
                    entity = args.get("entity")
                    self.reply({"library": workspace.metadata(key, root), "digest": digest,
                                "imports": [dict(node.attrib) for node in root.findall("{*}Import")],
                                "item": member_payload(root, entity, digest) if entity else None})
                elif request.path == "/api/member":
                    key, entity = args["library"], args["entity"]
                    root, digest = workspace.snapshot(key)
                    self.reply(member_payload(root, entity, digest))
                elif request.path == "/api/template":
                    self.reply({"xml": new_member_xml(workspace.read(args["library"]),
                                                        args["kind"], args["name"])})
                elif request.path == "/api/usage":
                    self.reply(usage(workspace, args["library"], args["entity"]))
                elif request.path == "/api/notes":
                    self.reply(workspace.notes())
                elif request.path == "/api/review.patch":
                    self.send_bytes(patch(workspace), "text/plain; charset=utf-8", attachment=True)
                elif request.path == "/api/changes":
                    result = []
                    for key in workspace.edited():
                        try:
                            old = workspace.read(key, baseline=True)
                        except FileNotFoundError:
                            result.append({"library": key, "changes": [{"field": "new library", "path": [],
                                                                         "impact": "review"}]})
                        else:
                            result.append({"library": key, "changes": compare(old, workspace.read(key))})
                    self.reply(result)
                else:
                    relative = "index.html" if request.path == "/" else request.path.lstrip("/")
                    file = DIST / relative
                    if (request.path == "/" or STATIC_FILE.fullmatch(request.path)) and file.is_file():
                        content_type = guess_type(file)[0] or "application/octet-stream"
                        if file.suffix in {".txt", ".md"}:
                            content_type = "text/plain"
                        self.send_bytes(file.read_bytes(), content_type)
                    else:
                        self.reply({"error": "Page not found"}, 404)
            except (OSError, ValueError, KeyError, TypeError, ET.Error) as exc:
                self.reply({"error": str(exc)}, 400)

        def do_POST(self):
            if github is None:
                self.post(workspace)
            else:
                with github.lock:
                    self.post(github.workspace)

        def post(self, workspace):
            if not self.authorized(modifying=True):
                return
            try:
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("Expected a JSON request")
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size < 12_000_000:
                    raise ValueError("Request is empty or too large")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("Expected a JSON object")
                if github and self.path == "/api/github/open":
                    self.reply(github.open(data["issue"]))
                    return
                if github and (workspace is None or self.headers.get("X-Modeler-Workspace") != github.token):
                    self.reply({"error": "The issue workspace changed. Reload the Modeler to continue."}, 409)
                    return
                key = data.get("library")
                if github and self.path == "/api/github/sync":
                    self.reply(github.sync(data["summary"], data["compatibility"], data.get("evidence", [])))
                elif self.path == "/api/library/create":
                    workspace.create(data["path"], data["namespace"], data["prefix"], data["name"])
                    self.reply({"library": workspace.metadata(data["path"])})
                elif self.path == "/api/annotation":
                    workspace.annotate(key, data["entity"], data["path"], data["description"],
                                       data["references"], data["digest"])
                    self.reply({"digest": workspace.digest(key)})
                elif self.path == "/api/member":
                    workspace.replace_member(key, data.get("entity"), data["xml"], data["digest"])
                    self.reply({"digest": workspace.digest(key)})
                elif self.path == "/api/member/delete":
                    workspace.delete_member(key, data["entity"], data["digest"])
                    self.reply({"digest": workspace.digest(key)})
                elif self.path == "/api/revert":
                    workspace.revert(key, data["digest"])
                    self.reply({"library": key})
                elif self.path == "/api/fork":
                    self.reply({"library": workspace.fork(key, data["version"])})
                elif self.path == "/api/note/delete":
                    workspace.remove_note(key, data["entity"], data["title"])
                    self.reply({"notes": workspace.notes()})
                elif self.path == "/api/note":
                    workspace.add_note(data)
                    self.reply({"notes": workspace.notes()})
                elif self.path == "/api/validate":
                    validate(workspace.read(key), workspace.schemas)
                    self.reply({"message": "The library passes its OTM LibraryModel schema."})
                elif self.path == "/api/diff":
                    left, right = workspace.read(data.get("previous") or key,
                                                 baseline=not data.get("previous")), workspace.read(key)
                    if data.get("entity"):
                        left, right = member(left, data["entity"]), member(right, data["entity"])
                    self.reply(compare(left, right, **data.get("options", {})))
                elif self.path == "/api/export":
                    self.reply(export(workspace, data))
                else:
                    self.reply({"error": "Operation not found"}, 404)
            except (OSError, ValueError, KeyError, TypeError, AttributeError, ET.Error) as exc:
                self.reply({"error": str(exc)}, 400)

    class ModelerServer(ThreadingHTTPServer):
        daemon_threads = True

    with ModelerServer(("127.0.0.1", port), Handler) as server:
        print(f"OpenTravel Object Modeler at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
