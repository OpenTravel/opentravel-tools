#!/usr/bin/env python3
"""Build a Pages preview from the pinned public OpenTravel workgroup data."""
import argparse
from pathlib import Path
import re
import shutil
import xml.etree.ElementTree as ET

from build import build, NAMESPACE_PREFIX, VERSION_SUFFIX


def stage_model(source, destination):
    """Copy Final libraries into the namespace layout expected by the explorer."""
    for library in sorted(source.glob("*.otm")):
        if library.is_symlink():
            continue
        root = ET.parse(library).getroot()
        if root.findtext("{*}Status") != "Final":
            continue
        namespace = root.findtext("{*}Namespace", "")
        prefix = NAMESPACE_PREFIX + "OTM/"
        folder, _, version = namespace.removeprefix(NAMESPACE_PREFIX).rpartition("/")
        parts = [part for part in folder.split("/") if part]
        if (not namespace.startswith(prefix) or not VERSION_SUFFIX.search(library.name)
                or not re.fullmatch(r"v\d+(?:[_\.]\d+)*", version)
                or any(part in {".", ".."} or not re.fullmatch(r"[\w.-]+", part) for part in parts)):
            raise ValueError(f"Unrecognized OTM library namespace or version: {library.name}")
        target = destination.joinpath(*parts, library.name)
        if target.exists():
            raise ValueError(f"Duplicate library path: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(library, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.revision):
        parser.error("--revision must be the full Git commit SHA")
    args.output.mkdir(parents=True)
    explorer = args.output / "explorer"
    stage_model(args.source, explorer)
    data = build(explorer, {})
    (args.output / "index.html").write_text(f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OpenTravel Tools</title>
<main>
  <h1>OpenTravel Tools</h1>
  <p><a href="explorer/">Open the Object Model Explorer</a></p>
  <p>This preview uses libraries marked Final in a pinned public OpenTravel workgroup snapshot.</p>
  <p><a href="https://github.com/OpenTravel/otm-workgroup-models/tree/{args.revision}">View the model source for this build</a></p>
</main>
</html>
""", encoding="utf-8")
    print(f"Built a Pages preview with {len(data['libraries'])} libraries")


if __name__ == "__main__":
    main()
