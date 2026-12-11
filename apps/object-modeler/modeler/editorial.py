"""Render a release-profile overview with facts supplied by the emitted model."""
from html import escape
from pathlib import Path
import re

from .publication import html_file, link, relative
from .quality import load_json

FIELD = re.compile(r"\{\{([\w]+)\.([\w]+)\.([\w]+)(\|lower)?\}\}")


def overview_source(profile_path, profile):
    name = profile.get("release_overview")
    return Path(profile_path).parent / name if name else None


def publish_overview(root, json_dir, template, label, has_changes):
    """Generate a portable text README and the main release-notes page."""
    contents = template.read_text(encoding="utf-8")

    def emitted_description(match):
        schema, definition, field, lowered = match.groups()
        try:
            result = load_json(json_dir / (schema + ".schema.json"))["definitions"][definition][
                "properties"][field]["description"]
        except (OSError, KeyError) as exc:
            raise ValueError(f"Release overview refers to a missing description: {match[0]}") from exc
        if not isinstance(result, str) or not result.strip():
            raise ValueError(f"Release overview refers to an empty description: {match[0]}")
        result = " ".join(result.split())
        return result[0].lower() + result[1:] if lowered else result

    contents = FIELD.sub(emitted_description, contents)
    readme = root / f"OpenTravel_2.0_{label}_ReadMe.txt"
    readme.write_text(contents, encoding="utf-8")
    overview = root / "release-notes.html"
    title, _, body = contents.split("\n", 2)
    parts = []
    for block in body.strip().split("\n\n"):
        lines = block.splitlines()
        if len(lines) == 2 and re.fullmatch(r"-+", lines[1]):
            parts.append(f"<h2>{escape(lines[0])}</h2>")
        elif all(line.startswith("- ") for line in lines):
            items = "".join(f"<li>{escape(line[2:])}</li>" for line in lines)
            parts.append(f"<ul>{items}</ul>")
        else:
            parts.append(f"<p>{escape(block)}</p>")
    resources = [("Plain-text README", readme), ("Library version chart", root / "library-versions.csv"),
                 ("Assigned examples", root / "example-manifest.json")]
    if has_changes:
        resources.append(("Linked change records and usage examples", root / "change-records.html"))
    parts.append("<ul>" + "".join(f"<li>{link(name, relative(overview, target))}</li>"
                                  for name, target in resources) + "</ul>")
    html_file(overview, title, "".join(parts))
    return readme
