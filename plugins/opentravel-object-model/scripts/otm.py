"""OpenTravel model discovery, contract resolution, and payload checks."""

import argparse
import json

from lxml import etree

from otm_lib.catalog import Catalog
from otm_lib.contracts import contract
from otm_lib.sources import Problem, PUBLIC_RELEASE, REVISION, Source, fetch
from otm_lib.validate import validate


def main():
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--authored-root", help="Directory with authored .otm libraries (OTM_AUTHORED_ROOT).")
    shared.add_argument("--publication-root", help="Extracted publication directory (OTM_PUBLICATION_ROOT).")
    shared.add_argument("--release", help="Publication identifier (OTM_RELEASE). 2020A can be fetched.")
    shared.add_argument("--source", choices=("authored", "published"), help="Select the evidence source for discovery.")
    shared.add_argument("--library", help="Library name, name@version, filename, or exact source-relative path.")

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    get = commands.add_parser("fetch", help="Download the pinned public incremental publication using gh.")
    get.add_argument("--release", choices=(PUBLIC_RELEASE,), required=True)
    discovery = commands.add_parser("search", parents=[shared])
    discovery.add_argument("query")
    discovery.add_argument("--limit", type=int, choices=range(1, 101), metavar="1–100", default=12)
    discovery.add_argument("--include-drafts", action="store_true")
    inspect = commands.add_parser("inspect", parents=[shared])
    inspect.add_argument("name")
    for name in ("resolve", "validate"):
        command = commands.add_parser(name, parents=[shared])
        command.add_argument("operation", help="Operation ID/name, or an HTTP method and path.")
        command.add_argument("--binding", choices=("rest", "soap"))
        command.add_argument("--soap-binding", help="WSDL binding name when multiple SOAP bindings are available.")
        if name == "validate":
            command.add_argument("--payload", required=True)
            command.add_argument("--direction", choices=("request", "response"), required=True)
            command.add_argument("--media-type", required=True)
            command.add_argument("--status", help="Select an HTTP response status.")
    args = parser.parse_args()
    source = None
    try:
        if args.command == "fetch":
            result = {"publication_root": str(fetch()), "release": args.release, "revision": REVISION}
        else:
            source = Source.select(args)
            catalog = Catalog(source)
            if not catalog.libraries:
                raise Problem("incomplete" if catalog.warnings else "source-unavailable",
                              "The root contains no readable libraries or publication artifacts.",
                              warnings=catalog.warnings)
            if args.command == "search":
                matches = catalog.search(args.query, args.library, args.limit, args.include_drafts)
                result = {"matches": matches}
            elif args.command == "inspect":
                result = catalog.inspect(args.name, args.library)
            elif args.command == "resolve":
                result = contract(catalog, args)[2]
            else:
                result = validate(catalog, args)
            result["warnings"] = catalog.warnings
        status = "invalid" if result.get("errors") else "ok"
    except Problem as exc:
        status, result = exc.status, {"message": str(exc), **exc.details}
    except (OSError, ValueError, etree.XMLSyntaxError) as exc:
        status, result = "incomplete", {"message": str(exc)}
    if source:
        result["source"] = source.describe()
    print(json.dumps({"status": status, **result}, ensure_ascii=False, indent=2))
    return 0 if status == "ok" else (1 if status == "invalid" else 2)


if __name__ == "__main__":
    raise SystemExit(main())
