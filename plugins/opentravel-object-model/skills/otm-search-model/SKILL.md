---
name: otm-search-model
description: "Find OpenTravel 2.0 objects, fields, facets, code lists, or operations by name or travel concept, such as room inventory or cancellation terms. Use when the right declaration is unclear. Return ranked matches with library versions, lifecycle status, and source locations."
license: Apache-2.0
metadata:
  version: "0.1.0"
---

# Search OpenTravel

Use when the target declaration is unknown or the user starts with a travel concept. Run the shared CLI's `search "<concept or name>"`. Follow the returned paths, versions and occurrence locations. Inspect a specific candidate when the user needs its effective shape. Use `--include-drafts` only when draft or experimental material is relevant. For an incremental publication, describe matches as coverage of that release.

Use the installed plugin's shared `scripts/otm.py` with Python 3.11 or later and the dependencies in `requirements.txt`. Locate the plugin root from this skill's path, two directories above it. For a standalone export, use the skill directory as the plugin root. Read the plugin `README.md` when setting up a source.

The same selection applies across the four skills. Pass `--authored-root` for authored libraries, or `--publication-root` with `--release` for a published edition. Use `--library` separately to identify a library or artifact. If the user selects public 2020A and has no extracted copy, fetch the pinned edition with `fetch --release 2020A` before running the command. Keep provenance with the answer, and report missing or ambiguous evidence within the selected source.
