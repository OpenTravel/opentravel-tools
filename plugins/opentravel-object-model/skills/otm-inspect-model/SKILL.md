---
name: otm-inspect-model
description: "Inspect a known OpenTravel 2.0 object, facet, or code list in a selected release. Use to explain field types, requiredness, cardinality, inherited members, or enumeration values. Resolve versioned imports and cite the declaration behind each constraint."
license: Apache-2.0
metadata:
  version: "0.1.0"
---

# Inspect OpenTravel

Use for a known object, facet, or enumeration. Run `inspect "<declaration>" --library "<name@version or path>"`. If the declaration is ambiguous, use the user's context or present the candidates. Read authored fields, inherited members, and import targets from the result. For published-mode results, explain the constraints visible in the selected schema or WSDL and identify missing authored metadata.

Use the installed plugin's shared `scripts/otm.py` with Python 3.11 or later and the dependencies in `requirements.txt`. Locate the plugin root from this skill's path, two directories above it. For a standalone export, use the skill directory as the plugin root. Read the plugin `README.md` when setting up a source.

The same selection applies across the four skills. Pass `--authored-root` for authored libraries, or `--publication-root` with `--release` for a published edition. Use `--library` separately to identify a library or artifact. If the user selects public 2020A and has no extracted copy, fetch the pinned edition with `fetch --release 2020A` before running the command. Keep provenance with the answer, and report missing or ambiguous evidence within the selected source.
