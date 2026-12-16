# OpenTravel Model Explorer

Explore OpenTravel model libraries and published XML and JSON schemas. The Explorer runs in the browser and loads model files from the source you select.

See the Explorer’s [NOTICE](NOTICE.txt) for attribution.

See the [changelog](../../CHANGELOG.md) for release notes.

## Use the Explorer

[Open the hosted Explorer](https://opentravel.github.io/opentravel-tools/explorer/) and follow the [User Guide](docs/user-guide.md) to browse a published schema or inspect an authored library.

The **OpenTravel** source lists published OTA 2.0 and OTA 1.0 releases, with the latest from each series at the top. Set `OPEN_TRAVEL_MODEL_ROOT` in [`config.js`](frontend/config.js) to change the [OpenTravel Specifications model root](https://github.com/OpenTravel/opentravel-specifications/tree/main/object-model).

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

The footer links to the User Guide, project license, notice, and changelog. The Pages and offline builds also include `THIRD-PARTY-LICENSES.txt`.
