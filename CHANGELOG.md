# Changelog

## Unreleased

### OpenTravel Object Modeler

- Edit and validate OpenTravel 2.0 authoring libraries in a local React workspace backed by Python. Create draft versions, compare model changes, and download a Git patch for review.
- Record linked use cases and examples, preview individual objects as XML and JSON schemas, and build a publication from a configured release profile or selected model branches. [Modeler guide](apps/object-modeler/README.md)

- Export and validate OpenAPI 3.2.1 JSON API descriptions in both embedded and companion-schema layouts.

### OpenTravel Model Explorer

The initial Explorer release replaces the OpenTravel OTM Library Repository, which was hosted until December 2026 at [www.opentravelmodel.net](https://www.opentravelmodel.net/).

- Open an OpenTravel 2.0 release, paste a public GitHub link to a model source, or select a local model folder. The Explorer loads files from the selected source. Local files stay in the browser.
- Browse authored `.otm` libraries with object dictionaries, dependency references, and local validation findings.
- Search declarations in published XML and JSON schemas and download the original schema files.
- Launch the React Explorer from GitHub Pages or build a shareable offline copy from a local OTM snapshot. [Explorer guide](apps/object-model-explorer/README.md)
