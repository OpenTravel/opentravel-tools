---
name: otm-resolve-operation-contract
description: "Find the published contract for a known OpenTravel 2.0 REST action or SOAP operation. Use to look up the HTTP method and path or WSDL binding, media types, status codes, request and response schemas, and available examples for a selected release."
license: Apache-2.0
metadata:
  version: "0.1.0"
---

# Resolve OpenTravel contract

Use for a specific action or operation when the user needs its wire contract. Run `resolve "<operation ID or METHOD /path>"`. If there are several candidates, use `--library "<contract path>"`, `--binding rest|soap`, or `--soap-binding "<name>"`. Cite the exact edition, artifact, request and response locations, and available examples. Treat an abstract WSDL or a missing dependency as incomplete evidence.

Use the installed plugin's shared `scripts/otm.py` with Python 3.11 or later and the dependencies in `requirements.txt`. Locate the plugin root from this skill's path, two directories above it. For a standalone export, use the skill directory as the plugin root. Read the plugin `README.md` when setting up a source.

The same selection applies across the four skills. Pass `--authored-root` for authored libraries, or `--publication-root` with `--release` for a published edition. Use `--library` separately to identify a library or artifact. If the user selects public 2020A and has no extracted copy, fetch the pinned edition with `fetch --release 2020A` before running the command. Keep provenance with the answer, and report missing or ambiguous evidence within the selected source.
