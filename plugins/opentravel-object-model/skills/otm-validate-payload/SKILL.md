---
name: otm-validate-payload
description: "Validate an actual OpenTravel 2.0 JSON or XML request or response against a selected release, operation, binding, and media type. Use to diagnose invalid payloads or check fixtures. Report failing paths, expected constraints, missing schemas, and any SOAP envelope or body checks performed."
license: Apache-2.0
metadata:
  version: "0.1.0"
---

# Validate OpenTravel payload

Use when the user supplies payload bytes or a file. Run `validate "<operation>" --payload "<file>" --direction request|response --media-type "<media type>"`. Use `--status <code>` to clarify ambiguous HTTP responses. Keep supplied files intact. Report the actual validation scope and failing paths. Distinguish an invalid instance from an incomplete publication or an unsupported binding.

Use the installed plugin's shared `scripts/otm.py` with Python 3.11 or later and the dependencies in `requirements.txt`. Locate the plugin root from this skill's path, two directories above it. For a standalone export, use the skill directory as the plugin root. Read the plugin `README.md` when setting up a source.

The same selection applies across the four skills. Pass `--authored-root` for authored libraries, or `--publication-root` with `--release` for a published edition. Use `--library` separately to identify a library or artifact. If the user selects public 2020A and has no extracted copy, fetch the pinned edition with `fetch --release 2020A` before running the command. Keep provenance with the answer, and report missing or ambiguous evidence within the selected source.
