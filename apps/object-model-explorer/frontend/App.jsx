import { useEffect, useMemo, useRef, useState } from "react";
import { byName, createCatalog, explorePage, readRoute, resolveView, routeHref } from "./catalog.js";
import { OPEN_TRAVEL_MODEL_ROOT } from "./config.js";
import { buildModel } from "./model.js";
import { githubSource, localSource, openTravelReleases } from "./sources.js";
import ModelView from "./ModelView.jsx";
import SourcePicker from "./SourcePicker.jsx";
import { NamespaceTree } from "./ViewComponents.jsx";
import logo from "./opentravelogo.svg";

const appTitle = "OpenTravel Model Explorer";

const landing = { kind: "landing" };
const offlineSnapshot = { kind: "offline" };

function linkedSource(url) {
  const release = url.searchParams.get("release");
  const address = url.searchParams.get("source");
  if (release) return { kind: "opentravel", value: release };
  if (address) return { kind: "custom", value: address };
  return null;
}

function sameSource(first, second) {
  return first?.kind === second?.kind && first?.value === second?.value;
}

function initialPage() {
  const url = new URL(location.href);
  const [navigation] = performance.getEntriesByType("navigation");
  const reload = navigation?.type === "reload";
  const embedded = globalThis.OTM_DATA;
  const source = reload ? landing : embedded ? offlineSnapshot : linkedSource(url) || landing;
  return { href: url.href, reload, embedded, source };
}

function sourceLocation(source, { hash = routeHref(explorePage), push = false } = {}) {
  const url = new URL(location.href);
  if (url.protocol !== "file:") {
    url.searchParams.delete("source");
    url.searchParams.delete("release");
    if (source.kind === "custom") url.searchParams.set("source", source.value);
    if (source.kind === "opentravel") url.searchParams.set("release", source.value);
  }
  url.hash = hash;
  history[push ? "pushState" : "replaceState"]({ explorerSource: source }, "", url);
  return url.href;
}

function modelSource(data, label, id, source) {
  return { data, catalog: createCatalog(data, buildModel(data)), label, id, source };
}

export default function App() {
  const [initial] = useState(initialPage);
  const [active, setActive] = useState(() => initial.source.kind === "offline"
    ? modelSource(initial.embedded, "Local snapshot", 0, offlineSnapshot) : null);
  const [picking, setPicking] = useState(!active);
  const [href, setHref] = useState(initial.href);
  const [mode, setMode] = useState(initial.source.kind === "offline" ? "local"
    : initial.source.kind === "landing" ? "" : initial.source.kind);
  const [feedback, setFeedback] = useState({ text: "", error: false });
  const [skipped, setSkipped] = useState([]);
  const [release, setRelease] = useState("");
  const [address, setAddress] = useState(initial.source.kind === "custom" ? initial.source.value : "");
  const [releaseGroups, setReleaseGroups] = useState([]);
  const [retry, setRetry] = useState(false);
  const request = useRef(null);
  const generation = useRef(0);
  const main = useRef(null);
  const selectedChoice = useRef(null);
  const currentEntry = useRef({ href: initial.href, source: initial.source });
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

  function selectEntry(href, source) {
    currentEntry.current = { href, source };
    setHref(href);
  }

  async function loadSource(load, label, { keepAddress = false, source } = {}) {
    const controller = startLoading("Loading " + label + "…");
    try {
      const data = await load(controller.signal);
      if (controller.signal.aborted) return;
      const id = ++generation.current;
      const selected = source || { kind: "local", value: id };
      const next = modelSource(data, selected.kind === "opentravel" ? selected.value : label, id, selected);
      if (keepAddress) {
        history.replaceState({ explorerSource: selected }, "", location.href);
        selectEntry(location.href, selected);
      } else {
        const hash = !active && location.hash.startsWith("#/") ? location.hash : undefined;
        const push = !!active && !sameSource(active.source, selected);
        selectEntry(sourceLocation(selected, { hash, push }), selected);
      }
      const count = data.libraries.length;
      const unreadable = data.skipped || [];
      report(count + (count === 1 ? " file" : " files") + " loaded from " + label + "."
        + (unreadable.length ? " " + unreadable.length + " unreadable." : ""));
      setSkipped(unreadable);
      setActive(next);
      setPicking(false);
      if (!keepAddress) main.current?.focus();
    } catch (error) {
      if (!controller.signal.aborted) {
        if (source?.kind === "opentravel") setRelease("");
        report(error.message || "Unable to read the selected model source.", true);
      }
    } finally {
      finishLoading(controller);
    }
  }

  function loadAddress(value = address, keepAddress = false) {
    const githubAddress = value.trim();
    return loadSource((signal) => githubSource(githubAddress, signal), "GitHub", {
      keepAddress, source: { kind: "custom", value: githubAddress },
    });
  }

  function loadRelease(folder, keepAddress = false) {
    setRelease(folder.name);
    return loadSource(folder.load, "OpenTravel", {
      keepAddress, source: { kind: "opentravel", value: folder.name },
    });
  }

  function loadOfflineSnapshot(keepAddress = false) {
    return loadSource(() => initial.embedded, "Local snapshot", { keepAddress, source: offlineSnapshot });
  }

  async function listReleases(savedRelease) {
    const controller = startLoading("Loading OpenTravel releases…");
    setReleaseGroups([]);
    setRelease("");
    setRetry(false);
    try {
      const groups = await openTravelReleases(OPEN_TRAVEL_MODEL_ROOT, controller.signal);
      if (controller.signal.aborted) return;
      const result = groups.filter(({ releases }) => releases.length);
      for (const { releases } of result) releases.sort((a, b) => byName.compare(b.name, a.name));
      setReleaseGroups(result);
      report(result.length ? "" : "No release folders were found.");
      if (savedRelease) {
        const folder = result.flatMap(({ releases }) => releases).find(({ name }) => name === savedRelease);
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
        if (mode === "opentravel" && !releaseGroups.length) setRetry(true);
      }
      setPicking(false);
    } else {
      setRelease("");
      setAddress("");
      report();
      setSkipped(active.data.skipped || []);
      setPicking(true);
      requestAnimationFrame(() => selectedChoice.current?.focus());
    }
    window.scrollTo(0, 0);
  }

  useEffect(() => {
    if (initial.reload) selectEntry(sourceLocation(landing, { hash: "" }), landing);
    else {
      history.replaceState({ explorerSource: initial.source }, "", location.href);
      if (initial.source.kind === "opentravel") void listReleases(initial.source.value);
      else if (initial.source.kind === "custom") void loadAddress(initial.source.value, true);
    }
    return () => request.current?.abort();
  }, [initial]);

  useEffect(() => {
    function onNavigation() {
      const url = new URL(location.href);
      const recorded = history.state?.explorerSource;
      // A new fragment navigation has no history state. Track the existing source on that entry.
      const source = linkedSource(url) || recorded || active?.source || landing;
      if (!recorded) history.replaceState({ explorerSource: source }, "", url);
      if (currentEntry.current.href === url.href && sameSource(currentEntry.current.source, source)) return;
      selectEntry(url.href, source);
      window.scrollTo(0, 0);

      request.current?.abort();
      if (active && sameSource(active.source, source)) {
        if (picking) {
          report();
          setPicking(false);
        }
        main.current?.focus();
        return;
      }

      setActive(null);
      setPicking(true);
      setSkipped([]);
      setRelease("");
      setAddress(source.kind === "custom" ? source.value : "");
      if (source.kind === "custom" || source.kind === "opentravel") {
        setMode(source.kind);
        if (source.kind === "custom") void loadAddress(source.value, true);
        else void listReleases(source.value);
      } else if (source.kind === "offline" && initial.embedded) {
        setMode("local");
        void loadOfflineSnapshot(true);
      } else {
        setMode(source.kind === "local" ? "local" : "");
        report(source.kind === "local" ? "Choose the local folder again to open this page." : "");
      }
    }
    window.addEventListener("popstate", onNavigation);
    window.addEventListener("hashchange", onNavigation);
    return () => {
      window.removeEventListener("popstate", onNavigation);
      window.removeEventListener("hashchange", onNavigation);
    };
  }, [active, initial, picking]);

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
        <span className="brand-name">Object Model Explorer</span>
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
        <SourcePicker visible={picking} mode={mode} chooseMode={chooseMode} selectedChoice={selectedChoice}
          releaseGroups={releaseGroups} release={release} chooseRelease={(name) => {
            const folder = releaseGroups.flatMap(({ releases }) => releases).find((item) => item.name === name);
            if (folder) void loadRelease(folder);
            else setRelease("");
          }} retry={retry} listReleases={listReleases}
          address={address} setAddress={setAddress} loadAddress={() => loadAddress()}
          loadFiles={(files) => loadSource((signal) => localSource(files, signal), "local folder")}
          openOfflineSnapshot={initial.embedded ? () => loadOfflineSnapshot() : undefined}
          feedback={feedback} skipped={skipped} />
        <div id="model-view" hidden={picking}>
          {active && <ModelView key={active.id + href} catalog={active.catalog} view={view} />}
        </div>
      </main>
    </div>
    <footer className="site-footer">
      <a href="https://github.com/OpenTravel/opentravel-tools/blob/main/apps/object-model-explorer/docs/user-guide.md" target="_blank" rel="noopener">User Guide</a>
      <a href="LICENSE.txt" target="_blank" rel="noopener">License</a>
      <a href="NOTICE.txt" target="_blank" rel="noopener">Notice</a>
      <a href="CHANGELOG.txt" target="_blank" rel="noopener">Changelog</a>
    </footer>
  </>;
}
