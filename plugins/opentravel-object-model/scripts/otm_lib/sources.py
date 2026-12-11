"""Pinned release acquisition and file access for read-only local analysis."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote, urlsplit

from lxml import etree


REPO = "OpenTravel/opentravel-specifications"
REVISION = "f9c57e388244bb15b490427b04fff4143d9b1f45"
RELEASE_PATH = "object-model/OTA2.0/releases/OTA2.0_2020A_ObjectSuite"
RELEASE_TREE = "ab97640937a992e0abec47905214624a2bcc6211"
PUBLIC_RELEASE = "2020A"
XSD = "{http://www.w3.org/2001/XMLSchema}"
WSDL = "{http://schemas.xmlsoap.org/wsdl/}"


class Problem(Exception):
    def __init__(self, status, message, **details):
        super().__init__(message)
        self.status = status
        self.details = details


def decode_json(text):
    def constant(value):
        raise ValueError(f"Invalid JSON constant: {value}")
    return json.loads(text, parse_constant=constant)


def xml(path, *, resolver=None):
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    if resolver is not None:
        parser.resolvers.add(resolver)
    document = etree.parse(str(path), parser)
    if document.docinfo.doctype:
        raise ValueError("DTD declarations are unsupported.")
    return document


def local(node):
    return etree.QName(node).localname if isinstance(node.tag, str) else ""


def children(node, name):
    return [item for item in node if local(item) == name]


def text(node, name):
    return next(((item.text or "").strip() for item in children(node, name)), "")


def qname(element, name):
    prefix, colon, member = (name or "").partition(":")
    if colon and prefix not in element.nsmap:
        raise Problem("incomplete", f"Unknown namespace prefix {prefix}.")
    return (element.nsmap.get(prefix if colon else None, ""), member if colon else prefix)


def suffix(path):
    name = path.name.lower()
    if name.endswith(".schema.json"):
        return "json-schema"
    if name.endswith((".swagger", ".openapi")):
        return "rest"
    if name.endswith(".json"):
        try:
            doc = decode_json(path.read_bytes())
        except (OSError, ValueError):
            return ""
        if isinstance(doc, dict) and ("openapi" in doc or "swagger" in doc):
            return "rest"
        if isinstance(doc, dict) and ("$schema" in doc or "$defs" in doc or "definitions" in doc):
            return "json-schema"
    return {".otm": "otm", ".xsd": "xsd", ".wsdl": "wsdl"}.get(path.suffix.lower(), "")


def cache():
    configured = os.getenv("OTM_CACHE_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(os.getenv("XDG_CACHE_HOME", Path.home() / ".cache")).expanduser().resolve() / "opentravel-otm"


def pinned_folder():
    return cache() / f"{PUBLIC_RELEASE}-{REVISION}"


def github(endpoint, *args):
    try:
        result = subprocess.run(["gh", "api", f"repos/{REPO}/{endpoint}", *args],
                                capture_output=True, check=True, timeout=90)
        return result.stdout
    except FileNotFoundError as exc:
        raise Problem("source-unavailable", "Install gh to fetch 2020A, or supply an extracted publication.") from exc
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise Problem("source-unavailable", f"GitHub could not supply the pinned release: {endpoint}") from exc


def fetch():
    target = pinned_folder()
    if target.is_dir():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    listing = decode_json(github(f"git/trees/{RELEASE_TREE}?recursive=1"))
    if listing.get("truncated") or listing.get("sha") != RELEASE_TREE:
        raise Problem("source-unavailable", "Could not read the complete 2020A release tree.")

    def allowed(entry):
        return entry["type"] == "blob" and entry["mode"] == "100644" and (
            entry["path"].lower().endswith((".json", ".xml", ".xsd", ".wsdl", ".swagger", ".openapi"))
        )

    def download(entry, stage):
        path = PurePosixPath(entry["path"])
        if path.is_absolute() or ".." in path.parts:
            raise Problem("source-unavailable", "The release contains an unsafe path.")
        name = quote(f"{RELEASE_PATH}/{path}", safe="/")
        data = github(f"contents/{name}?ref={REVISION}", "-H", "Accept: application/vnd.github.raw+json")
        digest = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if digest != entry["sha"]:
            raise Problem("source-unavailable", f"Integrity check failed for {path}.")
        file = stage / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)

    with TemporaryDirectory(prefix="otm-fetch-", dir=target.parent) as temporary:
        stage = Path(temporary) / "release"
        stage.mkdir()
        entries = [entry for entry in listing["tree"] if allowed(entry)]
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda entry: download(entry, stage), entries))
        try:
            stage.rename(target)
        except OSError:
            if not target.is_dir():
                raise
    return target


@dataclass(frozen=True)
class Source:
    root: Path
    kind: str
    release: str | None = None
    revision: str | None = None

    @classmethod
    def select(cls, args):
        authored = args.authored_root or os.getenv("OTM_AUTHORED_ROOT")
        publication = args.publication_root or os.getenv("OTM_PUBLICATION_ROOT")
        release = args.release or os.getenv("OTM_RELEASE")
        # An explicit release selects publication discovery unless the caller asks for authored data.
        contract = args.command in ("resolve", "validate")
        if args.source:
            kind = args.source
        elif contract or args.release or (args.publication_root and not args.authored_root):
            kind = "published"
        elif args.authored_root:
            kind = "authored"
        else:
            kind = "published" if release or not authored else "authored"
        if contract and kind != "published":
            raise Problem("invalid-input", "Contract resolution and validation require a publication.")
        if kind == "authored" and args.release:
            raise Problem("invalid-input", "Use a pinned authored checkout as the authored root. Release labels select publications.")
        # A one-off release selection must not silently reuse an environment root for a different release.
        if args.release and not args.publication_root and args.release != os.getenv("OTM_RELEASE"):
            publication = None
        root = authored if kind == "authored" else publication
        if not root and kind == "published" and release == PUBLIC_RELEASE:
            root = pinned_folder()
        if not root:
            raise Problem("source-unavailable", "Supply an authored or publication root, or fetch 2020A and select it with --release 2020A.")
        root = Path(root).expanduser().resolve()
        if not root.is_dir():
            raise Problem("source-unavailable", f"Source directory not found: {root}")
        revision = REVISION if root == pinned_folder() and kind == "published" else None
        if revision and release not in (None, PUBLIC_RELEASE):
            raise Problem("invalid-input", "This cached root is pinned to 2020A.")
        return cls(root, kind, (release or (PUBLIC_RELEASE if revision else None)) if kind == "published" else None, revision)

    def describe(self):
        return {"kind": self.kind, "root": str(self.root), "release": self.release, "revision": self.revision,
                "incremental": True if self.release == PUBLIC_RELEASE else None}

    def files(self):
        for path in sorted(self.root.rglob("*")):
            if path.is_file() and not path.is_symlink() and not any(
                part.startswith(".") for part in path.relative_to(self.root).parts
            ):
                if (path.suffix.lower() == ".otm") == (self.kind == "authored"):
                    yield path

    def relative(self, path):
        return path.relative_to(self.root).as_posix()

    def resolve_local(self, origin, reference):
        parts = urlsplit(reference)
        if parts.scheme not in ("", "file") or parts.netloc or parts.query:
            raise Problem("incomplete", f"Reference requires an unavailable local artifact: {reference}")
        path = unquote(parts.path)
        target = ((Path(path) if parts.scheme else origin.parent / path) if path else origin).resolve()
        if not target.is_relative_to(self.root):
            raise Problem("incomplete", f"Reference leaves the selected source: {reference}")
        if not target.is_file():
            raise Problem("incomplete", f"Reference target is missing: {self.relative(target)}")
        return target, unquote(parts.fragment)
