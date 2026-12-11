#!/usr/bin/env python3
"""Assemble the skills directories of plugins from the canonical skill definitions."""

import argparse
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def contents(directory):
    return {path.relative_to(directory): path.read_bytes()
            for path in directory.rglob("*") if path.is_file()}


def assembly():
    bundles = json.loads((ROOT / "skills/bundles.json").read_text())
    for plugin_name, skill_names in bundles.items():
        if not NAME.fullmatch(plugin_name) or len(skill_names) != len(set(skill_names)):
            raise ValueError(f"Invalid bundle in skills/bundles.json: {plugin_name}")
        plugin = ROOT / "plugins" / plugin_name
        if not (plugin / "plugin.json").is_file():
            raise ValueError(f"Bundle has no plugin.json: {plugin_name}")
        expected = {}
        for skill_name in skill_names:
            if not NAME.fullmatch(skill_name):
                raise ValueError(f"Invalid skill name: {skill_name}")
            canonical = ROOT / "skills" / skill_name
            if not (canonical / "SKILL.md").is_file():
                raise ValueError(f"Missing canonical SKILL.md for {skill_name}")
            expected.update({Path(skill_name) / path: data
                             for path, data in contents(canonical).items()})
        yield plugin / "skills", expected


def sync(check):
    dirty = False
    for directory, expected in list(assembly()):
        actual = contents(directory)
        stale = actual.keys() - expected.keys()
        changed = {path for path, data in expected.items() if actual.get(path) != data}
        if not (stale or changed):
            continue
        label = directory.relative_to(ROOT)
        if check:
            dirty = True
            for path in sorted(stale | changed):
                print(f"Out of sync: {label / path}")
            continue
        for path in sorted(stale):
            (directory / path).unlink()
        for path in sorted(changed):
            destination = directory / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(expected[path])
        for path in sorted(directory.rglob("*"), reverse=True):
            if path.is_dir() and not any(path.iterdir()):
                path.rmdir()
        print(f"Updated {label}")
    if dirty:
        print("Run python3 scripts/sync_plugin_skills.py to rebuild the plugin skills.")
    return int(dirty)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report drift without writing files.")
    args = parser.parse_args()
    return sync(args.check)


if __name__ == "__main__":
    raise SystemExit(main())
