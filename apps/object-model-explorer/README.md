# OpenTravel Model Explorer

Explore OpenTravel model libraries and published XML and JSON schemas. The Explorer runs in the browser and loads model files from the source you select.

Originally developed by inHotel and contributed to OpenTravel Alliance. For commercial implementation and support, [contact inHotel](https://inhotel.io).

## Choose a model source

Open the [hosted Explorer](https://opentravel.github.io/opentravel-tools/explorer/) or open `frontend/browse.html` from a local checkout.

- **GitHub URL.** The Explorer starts with the [OpenTravel 2.0 2020A Object Suite](https://github.com/OpenTravel/OpenTravel-Specifications/tree/master/OTA2.0/OTA2.0_2020A_ObjectSuite). Paste a public GitHub repository or folder URL into **GitHub URL**, then select **Load GitHub source** to browse another source. Branches and tags resolve to one commit per load. A full commit SHA gives a repeatable source. A hosted Explorer link includes the selected GitHub source after you load it. If you reach GitHub’s public API rate limit, use a downloaded folder.
- **Open local folder.** Choose an extracted publication or a directory containing `.otm`, `.xsd`, or `.schema.json` files. Use a browser with folder-picker support. Local files are read in the browser and are never uploaded.

Authored OTM files provide object dictionaries, dependency references, and local validation. Published schema files provide a searchable declaration dictionary and the raw source. GitHub Pages serves the Explorer directly from the root of the `main` branch. The tooling repository and deployment carry no model snapshot.

## Build an offline model copy

For a shareable offline build with your chosen model already loaded, use Python 3.10 or newer. From the root of this repository, run:

```sh
python3 apps/object-model-explorer/build.py --repository /path/to/opentravelmodel.net
```

The builder reads versioned OTM libraries under the snapshot's namespace folders, such as `OTM/` and `Sandbox/`. It writes `index.html` and `console/` into the supplied directory, including the Explorer license and notice. Use a copy to preserve an existing build. Pass `--capture` if you have matching published view metadata to include.

## Test

Run the builder and static launcher checks from the repository root:

```sh
python3 -B -m unittest discover -s apps/object-model-explorer -p 'test_build.py'
```

Open `tests/model.html` in a JavaScript-enabled browser to run the model and source tests.
