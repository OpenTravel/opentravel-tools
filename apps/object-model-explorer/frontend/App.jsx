import { useEffect, useMemo, useRef, useState } from "react";
import { byName, createCatalog, explorePage, readRoute, resolveView, routeHref } from "./catalog.js";
import { OPEN_TRAVEL_MODEL_DEFAULT_REPOSITORY } from "./config.js";
import { buildModel } from "./model.js";
import { githubSource, localSource, openTravelFolders } from "./sources.js";
import ModelView from "./ModelView.jsx";
import SourcePicker from "./SourcePicker.jsx";
import { NamespaceTree } from "./ViewComponents.jsx";
import logo from "./opentravelogo.svg";

const appTitle = "OpenTravel Model Explorer";

function initialPage() {
  const url = new URL(location.href);
  const [navigation] = performance.getEntriesByType("navigation");
  const reload = navigation?.type === "reload";
  return {
    href: url.href, reload,
    embedded: reload ? undefined : globalThis.OTM_DATA,
    release: reload ? null : url.searchParams.get("release"),
    source: reload ? null : url.searchParams.get("source"),
  };
}

function sourceLocation({ githubAddress, release, hash = routeHref(explorePage) }) {
  const url = new URL(location.href);
  if (url.protocol !== "file:") {
    url.searchParams.delete("source");
    url.searchParams.delete("release");
    if (githubAddress) url.searchParams.set("source", githubAddress);
    if (release) url.searchParams.set("release", release);
  }
  url.hash = hash;
  history.replaceState(null, "", url);
  return url.href;
}

function modelSource(data, label, id) {
  return { data, catalog: createCatalog(data, buildModel(data)), label, id };
}

export default function App() {
  const [initial] = useState(initialPage);
  const [active, setActive] = useState(() => initial.embedded ? modelSource(initial.embedded, "Local snapshot", 0) : null);
  const [picking, setPicking] = useState(!active);
  const [href, setHref] = useState(initial.href);
  const [mode, setMode] = useState(initial.embedded ? "local" : initial.release ? "opentravel" : initial.source ? "custom" : "");
  const [feedback, setFeedback] = useState({ text: "", error: false });
  const [skipped, setSkipped] = useState([]);
  const [release, setRelease] = useState("");
  const [address, setAddress] = useState(initial.source || "");
  const [folders, setFolders] = useState([]);
  const [retry, setRetry] = useState(false);
  const request = useRef(null);
  const generation = useRef(0);
  const main = useRef(null);
  const firstChoice = useRef(null);
  const route = useMemo(() => readRoute(new URL(href)), [href]);
  const view = useMemo(() => active && resolveView(active.catalog, route), [active, route]);
  const hasNamespaces = !picking && !!active?.catalog.parents.size;

  function report(text = "", error = false) {
    setFeedback({ text, error });
  }

  function startLoading(message) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    report(message);
    return controller;
  }

  function finishLoading(controller) {
    if (request.current === controller) request.current = null;
  }

  async function loadSource(load, label, { keepAddress = false, githubAddress, release: releaseName } = {}) {
    const controller = startLoading("Loading " + label + "…");
    try {
      const data = await load(controller.signal);
      if (controller.signal.aborted) return;
      const next = modelSource(data, releaseName || label, ++generation.current);
      if (!keepAddress) setHref(sourceLocation({ githubAddress, release: releaseName }));
      const count = data.libraries.length;
      report(count + (count === 1 ? " file" : " files") + " loaded from " + label + "."
        + (data.skipped.length ? " " + data.skipped.length + " unreadable." : ""));
      setSkipped(data.skipped);
      setActive(next);
      setPicking(false);
      if (!keepAddress) main.current?.focus();
    } catch (error) {
      if (!controller.signal.aborted) report(error.message || "Unable to read the selected model source.", true);
    } finally {
      finishLoading(controller);
    }
  }

  function loadAddress(value = address, keepAddress = false) {
    const githubAddress = value.trim();
    return loadSource((signal) => githubSource(githubAddress, signal), "GitHub", { keepAddress, githubAddress });
  }

  function loadRelease(folder, keepAddress = false) {
    setRelease(folder.name);
    return loadSource(folder.load, "OpenTravel", { keepAddress, release: folder.name });
  }

  async function listReleases(savedRelease) {
    const controller = startLoading("Loading OpenTravel releases…");
    setFolders([]);
    setRelease("");
    setRetry(false);
    try {
      const result = await openTravelFolders(OPEN_TRAVEL_MODEL_DEFAULT_REPOSITORY, controller.signal);
      if (controller.signal.aborted) return;
      setFolders(result.sort((a, b) => byName.compare(b.name, a.name)));
      report(result.length ? "" : "No release folders were found.");
      if (savedRelease) {
        const folder = result.find(({ name }) => name === savedRelease);
        if (folder) void loadRelease(folder, true);
        else report("The release in this link is unavailable. Choose a release folder.", true);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        report(error.message || "Unable to list OpenTravel releases.", true);
        setRetry(true);
      }
    } finally {
      finishLoading(controller);
    }
  }

  function chooseMode(value) {
    request.current?.abort();
    setMode(value);
    report();
    setSkipped([]);
    if (value === "opentravel") void listReleases();
  }

  function togglePicker() {
    if (picking) {
      if (request.current) {
        request.current.abort();
        report();
        if (mode === "opentravel" && !folders.length) setRetry(true);
      }
      setPicking(false);
    } else {
      setRelease("");
      setAddress("");
      report();
      setSkipped(active.data.skipped || []);
      setPicking(true);
      requestAnimationFrame(() => firstChoice.current?.focus());
    }
    window.scrollTo(0, 0);
  }

  useEffect(() => {
    if (initial.reload) setHref(sourceLocation({ hash: "" }));
    else if (initial.release) void listReleases(initial.release);
    else if (initial.source) void loadAddress(initial.source, true);
    return () => request.current?.abort();
  }, [initial]);

  useEffect(() => {
    const onHashChange = () => {
      setHref(location.href);
      if (!picking) main.current?.focus();
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, [picking]);

  useEffect(() => {
    document.title = !picking && view?.title ? view.title + " · " + appTitle : appTitle;
  }, [picking, view]);

  const sourceAction = picking ? "Return to model" : "Change model source";
  return <>
    <a className="skip-link" href="#main-content" onClick={(event) => {
      event.preventDefault();
      main.current?.focus();
    }}>Skip to content</a>
    <header className="masthead">
      <a className="brand" href={routeHref(explorePage)}>
        <img className="brand-logo" src={logo} alt="OpenTravel Alliance" width="265" height="83" />
        <span className="brand-name">Model Explorer</span>
      </a>
      <div className="masthead-actions">
        <span className="snapshot-label" id="snapshot-label" hidden={picking || !active}
          title={active?.data.revision ? "Git revision " + active.data.revision : undefined}>{active?.label}</span>
        <button type="button" id="change-source" className="source-trigger" aria-label={sourceAction}
          title={sourceAction} aria-controls="source-panel" aria-expanded={picking && !!active} hidden={!active} onClick={togglePicker}>
          <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" strokeWidth="1.7"
            strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M4 7h15m-4-4 4 4-4 4M20 17H5m4 4-4-4 4-4" />
          </svg>
        </button>
      </div>
    </header>
    <div className={"workspace" + (hasNamespaces ? " with-namespaces" : "")} id="workspace">
      <aside className="sidebar" id="namespace-sidebar" hidden={!hasNamespaces}>
        <details className="namespace-menu" open>
          <summary>Namespaces</summary>
          {active && <NamespaceTree key={active.id} catalog={active.catalog} folder={view.folder} />}
        </details>
      </aside>
      <main id="main-content" className={"main" + (picking ? " choosing-source" : "")} tabIndex={-1} ref={main}>
        <SourcePicker visible={picking} mode={mode} chooseMode={chooseMode} firstChoice={firstChoice}
          folders={folders} release={release} chooseRelease={(name) => {
            const folder = folders.find((item) => item.name === name);
            if (folder) void loadRelease(folder);
            else setRelease("");
          }} retry={retry} listReleases={listReleases}
          address={address} setAddress={setAddress} loadAddress={() => loadAddress()}
          loadFiles={(files) => loadSource((signal) => localSource(files, signal), "local folder")}
          feedback={feedback} skipped={skipped} />
        <div id="model-view" hidden={picking}>
          {active && <ModelView key={active.id + href} catalog={active.catalog} view={view} />}
        </div>
      </main>
    </div>
    <footer className="site-footer">
      <a href="LICENSE.txt" target="_blank" rel="noopener">License</a>
      <a href="NOTICE.txt" target="_blank" rel="noopener">Notice</a>
      <a href="CHANGELOG.txt" target="_blank" rel="noopener">Changelog</a>
    </footer>
  </>;
}
