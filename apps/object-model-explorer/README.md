# OpenTravel Model Explorer

Explore OpenTravel model libraries and published XML and JSON schemas. The Explorer runs in the browser and loads model files from the source you select.

See the Explorer’s [NOTICE](NOTICE.txt) for attribution.

See the [changelog](../../CHANGELOG.md) for release notes.

## Choose a model source

Open the [hosted Explorer](https://opentravel.github.io/opentravel-tools/explorer/).

- **OpenTravel.** Lists published release folders in [OpenTravel Specifications](https://github.com/OpenTravel/opentravel-specifications/tree/main/object-model/OTA2.0/releases). Choose a folder to browse its published schemas. The repository root is set by `OPEN_TRAVEL_MODEL_DEFAULT_REPOSITORY` in [`config.js`](frontend/config.js).
- **Custom URL.** Paste a public GitHub link to a repository, folder, or model file, then select the paper-plane button or press Enter. Branches and tags resolve to one commit per load. A full commit SHA gives a repeatable source. For a link using the old release path, use the [pre-migration revision](https://github.com/OpenTravel/opentravel-specifications/tree/28dcc880acf2d22a8a5e93d20174971080b6846c/OTA2.0). If you reach GitHub’s public API rate limit, use a downloaded folder.
- **Local folder.** Choose an extracted publication or a directory containing `.otm`, `.xsd`, or `.schema.json` files. Use a browser with folder-picker support. Local files are read in the browser and are never uploaded.

Use **Change model source** in the toolbar to choose another model after opening one. Refreshing the page opens the source picker.

Authored OTM files provide object dictionaries, dependency references, and local validation. Published schema files provide a searchable declaration dictionary and the raw source.

## Run the React app locally

Use Node.js 20.19 or later in the 20.x line, or 22.12 or later. From `apps/object-model-explorer/`, run:

```sh
npm ci
npm run dev
```

## Build an offline model copy

From `apps/object-model-explorer/`, run:

```sh
npm ci
npm run build:offline
python3 build.py --repository /path/to/opentravelmodel.net
```

The Python 3.10+ builder reads versioned OTM libraries under the snapshot's namespace folders, such as `OTM/` and `Sandbox/`. It writes `index.html` and `console/` into the supplied directory. Open the generated `index.html` from disk. After a refresh, select **Local folder** and **Open offline snapshot** to reopen its embedded model. Use a copy to preserve an existing build. Pass `--capture` if you have matching published view metadata.

The builder looks for the Vite offline bundle in `dist-offline/`. Pass `--frontend /path/to/dist-offline` to use an already-built bundle.

## Test and publish

From `apps/object-model-explorer/`, run:

```sh
npx playwright install chromium
npm test
python3 -B -m unittest discover -p 'test_build.py'
```

The **Object Model Explorer Pages** workflow builds and tests pull requests. With **GitHub Actions** selected as the Pages source, pushes to `main` publish the static site and keep the Explorer at `/explorer/`. The site contains the application and loads models from the selected source at runtime.

The footer links to the project license, notice, and changelog. The Pages and offline builds also include `THIRD-PARTY-LICENSES.txt`.
