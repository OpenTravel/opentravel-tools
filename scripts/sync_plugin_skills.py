#!/usr/bin/env python3
"""Synchronize standalone skill notices and assemble plugin bundles."""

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
    skills = ROOT / "skills"
    bundles = json.loads((skills / "bundles.json").read_text())
    package = ROOT / "plugins/opentravel-object-model"
    attribution = {Path(name): (package / name).read_bytes() for name in ("LICENSE.txt", "NOTICE.txt")}
    otm_skills = {directory for directory in skills.glob("otm-*") if (directory / "SKILL.md").is_file()}
    for directory in sorted(otm_skills):
        yield directory, attribution, False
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
            canonical = skills / skill_name
            if not (canonical / "SKILL.md").is_file():
                raise ValueError(f"Missing canonical SKILL.md for {skill_name}")
            definition = contents(canonical)
            if canonical in otm_skills:
                definition.update(attribution)
            expected.update({Path(skill_name) / path: data for path, data in definition.items()})
        yield plugin / "skills", expected, True


def sync(check):
    dirty = False
    for directory, expected, prune in list(assembly()):
        actual = contents(directory)
        stale = actual.keys() - expected.keys() if prune else set()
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
        if prune:
            for path in sorted(directory.rglob("*"), reverse=True):
                if path.is_dir() and not any(path.iterdir()):
                    path.rmdir()
        print(f"Updated {label}")
    if dirty:
        print("Run python3 scripts/sync_plugin_skills.py to synchronize skill notices and bundles.")
    return int(dirty)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report drift without writing files.")
    args = parser.parse_args()
    return sync(args.check)


if __name__ == "__main__":
    raise SystemExit(main())
