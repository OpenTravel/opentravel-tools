# OpenTravel Model Explorer

Explore OpenTravel model libraries, versions, object relationships, validation results, and raw OTM content. The generated site uses HTML, CSS, and JavaScript. Once built, it can be opened directly from disk without a server or sign-in.

Originally developed by inHotel and contributed to OpenTravel Alliance. For commercial implementation and support, [contact inHotel](https://inhotel.io).

## Build and open locally

You need Python 3.10 or newer and a downloaded OpenTravel model snapshot with versioned `.otm` files under the published namespace folders (`OTM/`, `Sandbox/`, `M2C/`, and `sigtravel/`, as available). From the root of this tools repository, run:

```sh
python3 apps/object-model-explorer/build.py --repository /path/to/opentravelmodel.net
```

The builder writes `index.html` and `console/` into the supplied snapshot directory. Use a copy if you want to preserve an existing Explorer build. Open the generated `index.html` in a JavaScript-enabled browser. Keep the model folders and `console/` together for raw downloads.

The bundled `published-views.jsonl.gz` contains metadata captured from the OpenTravel model repository on 25 November 2026. Use `--capture` to supply matching metadata for a different snapshot, or point it to an empty JSON Lines file to build from the model files alone. The Explorer uses the available OTM details and calculated references where captured views are unavailable. Some captured Uses / Where-Used, Releases, and Assemblies views show errors returned by the repository.

## Share a built Explorer

The generated directory can be served as a static site. For a browser launch link on GitHub, GitHub Pages can publish a build from a version-pinned model snapshot approved for the site's audience. Keep the generated pages, assets, and included model files together. The model data is included in the browser bundle. [GitHub Pages publishing options](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

A private GitHub repository can still have a public Pages site. For restricted content, use access-controlled Pages where the organization plan supports it. [GitHub Pages visibility](https://docs.github.com/en/pages/getting-started-with-github-pages/changing-the-visibility-of-your-github-pages-site)

The **Object Model Explorer Pages** workflow builds a preview from a pinned public workgroup snapshot. It includes only libraries marked Final and omits the local capture. Once the repository is eligible for Pages, select **GitHub Actions** as the source in **Settings → Pages**. Run the workflow on `main` from the **Actions** tab. Its deployment reports the site URL, with the Explorer at `/explorer/`.

For offline distribution, attach a ZIP of the built directory to a GitHub Release. Users extract the ZIP and open `index.html`. The build includes the Explorer’s `console/LICENSE.txt` and `console/NOTICE.txt` alongside the application files. [GitHub release assets](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository)

## Test

Run the builder tests from the root of this repository:

```sh
python3 -B -m unittest discover -s apps/object-model-explorer -p 'test_build.py'
```

Open `apps/object-model-explorer/tests/model.html` in a JavaScript-enabled browser to run the dependency-index tests.
