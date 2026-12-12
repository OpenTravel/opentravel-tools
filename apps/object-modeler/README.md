# OpenTravel Object Modeler

OpenTravel Object Modeler is the local successor to DEx for editing OpenTravel 2.0 authoring libraries. Use it to create draft versions, compare changes, document use cases, and build publication candidates. It works from a local snapshot of the editable `.otm` libraries. Use a separately supplied snapshot for `--source`. The [specifications repository's source directory](https://github.com/OpenTravel/opentravel-specifications/tree/main/object-model/OTA2.0/source) is reserved for a future approved publication of the authored libraries.

## Run locally

You need Python 3.11 or later and Node.js 20.19+ on the 20.x line or 22.12+ on a later line. The Python workspace uses POSIX file locking and runs on macOS and Linux. Obtain an editable model snapshot and a checkout of the [OpenTravel compiler](https://github.com/OpenTravel/OTM-DE-Compiler) for its LibraryModel validation schemas.

From `apps/object-modeler`, run:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
npm ci
npm run build

compiler_source=/path/to/OTM-DE-Compiler
model_schemas="$compiler_source/schema-compiler/src/main/resources/ota2-context/schemas"

python -m modeler \
  --source /path/to/authoring-snapshot \
  --model-schemas "$model_schemas" \
  --work work/my-draft serve
```

Open [the local Modeler](http://127.0.0.1:8765/). Search **Libraries** for an object. Use **Structure** to edit fields, **Annotations** to add descriptions and references, **Where used** to find references, or **Source XML** to edit the complete object.

The server listens on loopback and serves the Vite build and Python API together. GitHub Pages serves the standalone Explorer. Keep the Modeler running locally for access to the editable source and draft workspace.

Drafts live in `--work`. Saving validates a draft library against its original LibraryModel format and leaves the source file intact, including libraries marked Final. **Create version** makes a new Draft version with a predecessor link. Use **Log release note** to record a use case, issue links, and optional JSON or XML examples. Keep `modeler-changes.json` with the draft when you move a change into the model repository.

See [source baselines and release branches](docs/source-baselines.md) for the GitHub edition workflow.

See [editing a GitHub model-change issue](docs/github-workspace.md) for the local sync workflow.

[Preview a release candidate](docs/github/release-preview.md) to inspect the integration branch or an individual pull request.

See [draft release notes](docs/release-notes.md) for preview and review.

## Review model changes

Use the [model change issue contract](docs/github/traceability.md) for issue-linked pull requests to the specifications repository.

Use **Review** to inspect edits and download a Git patch. The CLI can also write a proposed PR description and compare versions, projects, or model directories.

```sh
python -m modeler --source /path/to/authoring-snapshot --work work/my-draft \
  prepare-pr work/review
python -m modeler diff /path/to/previous.otm /path/to/current.otm
```

The review patch uses paths relative to the authored source root, such as `OTM/Common/...`. From the same baseline, run `git apply --check` before applying it. For a future specifications checkout with authored libraries under `object-model/OTA2.0/source/`, run this check from the checkout root and use the same directory prefix when applying the patch.

```sh
git apply --check --directory=object-model/OTA2.0/source /path/to/model.patch
```

## Export and validate

**Export** can preview a selected object as XML and JSON schemas. The Python preview supports simple types and a subset of object structures. Use a source publication for contextual and inherited facets, resource actions, and SOAP bindings.

A full publication requires Java 17 and an OpenTravel compiler distribution. Build the compiler with Maven using `sh build-compiler.sh /path/to/OTM-DE-Compiler` or give `--compiler-lib` to `serve` or `publish`. The **Publication from editable source** option accepts branch paths relative to the authoring snapshot and includes their dependencies.

To make a version-pinned profile available in the UI, pass `serve --profile /path/to/release-profile.json`. A profile contains an identifier and an explicit list of library paths. Optional compiler settings, occurrence limits, and a release overview are read by the publication builder. Example:

```json
{
  "id": "ExampleRelease",
  "libraries": ["OTM/example/ExampleLibrary_1_0_0.otm"]
}
```

The CLI supports the same scope selection. Use an output folder that does not yet exist.

```sh
python -m modeler --source /path/to/authoring-snapshot --work work/my-draft \
  publish exports/example-release --branch OTM/example --label ExampleRelease
python -m modeler check exports/example-release --independent-xml
```

Pass `serve --reference /path/to/previous-publication` to enable the compatibility export. For a published OTA 2.0 release in a specifications checkout, use the release folder under `object-model/OTA2.0/releases/` as that reference. It overlays supported annotation edits on that publication. Structural changes require a source publication. Browser exports default to `exports/`. Use `serve --exports /path/to/exports` to choose a different folder.

Source publications and compatibility exports write API descriptions as OpenAPI 3.2.1 JSON in the `openapi/` folders. Both the embedded `.defs.openapi` documents and the `.openapi` documents with companion schemas are supported. The companion schemas declare their own JSON Schema dialect. Swagger remains available for consumers of the older format.

Modeler validates OpenAPI 3.2 documents offline against the OpenAPI Initiative's published schema. Embedded Schema Objects use the OpenAPI base dialect. It also checks operation IDs, path parameters, and local references. If an API or a dependency fails validation, Modeler discards the staged export. [OpenAPI specification and schemas](https://spec.openapis.org/oas/)

The checker also validates XML, standalone JSON schemas, and assigned examples. `check --require-release --review /path/to/review.json` adds the release decision, including a 90/100 overall minimum and reviewer evidence for each manually reviewed area.

## DEx transition

Use the [DEx transition pilot](docs/dex-transition-pilot.md) to compare authoring and publication from both editor routes and record the results.

## Development checks

Use the LibraryModel schemas from the compiler checkout. The tests construct an example authoring model in a temporary directory.

```sh
export MODELER_TEST_SCHEMAS="$model_schemas"
python -B -m unittest discover -s tests
npx playwright install chromium
npm test
```

## License

The tool is licensed under the [Apache License 2.0](../../LICENSE.txt). See its [attribution notice](NOTICE.txt).
