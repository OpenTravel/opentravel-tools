# OpenTravel Model Explorer

Explore OpenTravel model libraries and published XML and JSON schemas. The Explorer runs in the browser and loads model files from the source you select.

Originally developed by inHotel and contributed to OpenTravel Alliance. For commercial implementation and support, [contact inHotel](https://inhotel.io).

See the [changelog](../../CHANGELOG.md) for release notes.

## Choose a model source

Open the [hosted Explorer](https://opentravel.github.io/opentravel-tools/explorer/) or open `frontend/explore.html` from a local checkout.

- **OpenTravel.** Lists the immediate release folders in [OpenTravel Specifications](https://github.com/OpenTravel/OpenTravel-Specifications/tree/master/OTA2.0). Choose a folder to load its model. The repository root is set by `OPEN_TRAVEL_MODEL_DEFAULT_REPOSITORY` in [`config.js`](frontend/config.js).
- **Custom URL.** Paste a public GitHub link to a repository, folder, or model file, then select the paper-plane button or press Enter. Branches and tags resolve to one commit per load. A full commit SHA gives a repeatable source. If you reach GitHub’s public API rate limit, use a downloaded folder.
- **Local folder.** Choose an extracted publication or a directory containing `.otm`, `.xsd`, or `.schema.json` files. Use a browser with folder-picker support. Local files are read in the browser and are never uploaded.

Use **Change model source** in the toolbar to choose another model after opening one. Refreshing the page opens the source picker.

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
