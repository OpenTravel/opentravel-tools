import { useEffect, useRef, useState } from "react";
import { api, setWorkspaceToken } from "./api.js";
import { GitHubDialog } from "./GitHubDialog.jsx";
import { Catalog } from "./Catalog.jsx";
import { ObjectEditor } from "./ObjectEditor.jsx";
import { ObjectDialogs } from "./ObjectDialogs.jsx";
import { Review } from "./Review.jsx";
import { ReleasePreview } from "./ReleasePreview.jsx";
import { WorkspaceDialogs } from "./WorkspaceDialogs.jsx";
import { memberId, pathKey, xmlDocument } from "./model.js";
import logo from "./opentravelogo.svg";

const objectDialogs = new Set([
  "new-object", "edit-fields", "add-child", "type", "release-note", "delete-object", "remove-child",
]);

function editorNode(item, path) {
  let node = item?.tree;
  for (const step of path) {
    node = node?.children.find((child) => pathKey(child.key) === pathKey(step));
  }
  return node || item?.tree;
}

export default function App() {
  const [catalog, setCatalog] = useState([]);
  const [capabilities, setCapabilities] = useState({});
  const [initial, setInitial] = useState(true);
  const [selection, setSelection] = useState(null);
  const [loadingSelection, setLoadingSelection] = useState(false);
  const [saving, setSaving] = useState(false);
  const [path, setPath] = useState([]);
  const [tab, setTab] = useState("structure");
  const [view, setView] = useState("model");
  const [dialog, setDialog] = useState(null);
  const [revision, setRevision] = useState(0);
  const [notice, setNotice] = useState(null);
  const request = useRef(null);
  const inlineAction = useRef(false);
  const node = editorNode(selection?.item, path);
  const activePath = node === selection?.item?.tree ? [] : path;

  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    Promise.all([api("catalog", { signal }), api("workspace", { signal })])
      .then(([libraries, settings]) => {
        if (signal.aborted) return;
        setCatalog(libraries);
        setCapabilities(settings);
        setWorkspaceToken(settings.github?.token);
        setInitial(false);
      })
      .catch((error) => {
        if (signal.aborted) return;
        setNotice({ message: error.message, error: true });
        setInitial(false);
      });
    return () => {
      controller.abort();
      request.current?.abort();
    };
  }, []);

  async function select(library, entity = null, keepPath = false) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const signal = controller.signal;
    setLoadingSelection(true);
    try {
      const query = entity ? { library, entity: memberId(entity) } : { library };
      const { item, ...details } = await api("library", { query, signal });
      if (signal.aborted) return;
      setSelection({ library: details.library, details, item, entity });
      setPath(keepPath && editorNode(item, activePath) !== item?.tree ? activePath : []);
      if (!keepPath) setTab("structure");
    } catch (error) {
      if (!signal.aborted) throw error;
    } finally {
      if (request.current === controller) {
        request.current = null;
        setLoadingSelection(false);
      }
    }
  }

  function message(message) {
    setNotice({ message });
  }

  function navigate(library, entity) {
    if (inlineAction.current) return;
    select(library, entity).catch((error) => setNotice({ message: error.message, error: true }));
  }

  function jump(library, name, kind) {
    const entity = catalog.find((entry) => entry.path === library)?.members.find((member) =>
      member.name === name && member.kind === kind);
    navigate(library, entity);
  }

  async function refresh(library, entity, keepPath) {
    setCatalog(await api("catalog"));
    await select(library, entity, keepPath);
  }

  async function runInline(action) {
    if (inlineAction.current || request.current) return;
    inlineAction.current = true;
    setSaving(true);
    setNotice(null);
    try {
      await action();
    } catch (error) {
      setNotice({ message: error.message, error: true });
    } finally {
      inlineAction.current = false;
      setSaving(false);
    }
  }

  const library = selection?.library.path;
  const entity = selection?.entity;
  const digest = selection?.item?.digest;
  const target = entity ? { library, entity: memberId(entity), digest } : null;

  function annotate(description, references) {
    return runInline(async () => {
      await api("annotation", { body: { ...target, path: activePath, description, references } });
      await refresh(library, entity, true);
      message("Description saved to the local draft.");
    });
  }

  async function saveXml(xml, previous = entity) {
    const definition = xmlDocument(xml).documentElement;
    const name = definition.getAttribute("name");
    if (!name) throw new Error("The object requires a name.");
    await api("member", { body: {
      library,
      entity: previous ? memberId(previous) : null,
      digest: digest || selection.details.digest,
      xml,
    } });
    await refresh(library, { name, kind: definition.localName }, Boolean(previous));
    message("Model saved and validated.");
  }

  async function createLibrary(values) {
    const body = Object.fromEntries(Array.from(values, ([key, value]) => [key, value.trim()]));
    await api("library/create", { body });
    await refresh(body.path, { name: body.name, kind: "CoreObject" });
    message("Library created.");
  }

  async function fork(values) {
    const result = await api("fork", { body: { library, version: values.get("version").trim() } });
    await refresh(result.library, entity);
    message("Draft version created.");
  }

  async function revert() {
    await api("revert", { body: { library, digest: selection.details.digest } });
    const libraries = await api("catalog");
    setCatalog(libraries);
    if (libraries.some((entry) => entry.path === library)) await select(library);
    else setSelection(null);
    message("Library draft reverted.");
  }

  async function deleteObject() {
    await api("member/delete", { body: target });
    await refresh(library, null);
    message("Object deleted from the local draft.");
  }

  async function removeNote(note) {
    const { library, entity, title } = note;
    await api("note/delete", { body: { library, entity, title } });
    setRevision((revision) => revision + 1);
    message("Release note removed.");
  }

  const openDialog = (kind, value) => setDialog({ kind, value });
  const closeDialog = () => setDialog(null);
  const busy = saving || loadingSelection;
  const github = capabilities.github;
  const awaitingIssue = github && !github.issue;

  async function updateGitHub(state, opening) {
    setWorkspaceToken(state.token);
    setCapabilities((settings) => ({ ...settings, github: state }));
    if (opening) {
      setSelection(null);
      setPath([]);
      setView("model");
      setCatalog(await api("catalog"));
      message(`Opened specifications issue #${state.issue}.`);
    } else {
      if (library) await refresh(library, entity, true);
      else setCatalog(await api("catalog"));
      setRevision((value) => value + 1);
      message("Changes synced to the GitHub pull request.");
    }
  }

  return (
    <>
      <a className="skip-link" href="#main">Skip to workspace</a>
      <header className="masthead">
        <div className="brand">
          <img src={logo} alt="OpenTravel" className="brand-logo" />
          <span className="brand-name">Object Modeler</span>
        </div>
        <div className="masthead-actions">
          <nav className="workspace-nav" aria-label="Workspace views">
            <button aria-current={view === "model" || undefined} disabled={saving} onClick={() => setView("model")}>Model</button>
            <button aria-current={view === "review" || undefined} disabled={saving || awaitingIssue} onClick={() => setView("review")}>Review</button>
            {github && <button aria-current={view === "release-preview" || undefined} disabled={saving}
              onClick={() => setView("release-preview")}>Release preview</button>}
          </nav>
          {github && <button disabled={busy} onClick={() => openDialog("github-open")}>Open assigned issue…</button>}
          {github?.issue && <button disabled={busy} onClick={() => openDialog("github-sync")}>Sync to GitHub…</button>}
          <button className="primary" disabled={busy || initial || awaitingIssue} onClick={() => openDialog("export")}>Export…</button>
        </div>
      </header>
      {github?.issue && <div className="actions">
        <span>Specifications issue #{github.issue} · {github.branch}</span>
        {github.pr && <a href={github.pr} target="_blank" rel="noreferrer">Open pull request</a>}
      </div>}
      <div className="workspace" hidden={view !== "model"}>
        <Catalog {...{ catalog, selection }} loading={initial} disabled={saving || initial || awaitingIssue}
          onSelect={navigate} onCreate={() => openDialog("new-library")} />
        <main id={view === "model" ? "main" : undefined} className="object-workspace">
          <ObjectEditor {...{ selection, node, tab, busy }} path={activePath} onPath={setPath} onTab={setTab}
            onDialog={openDialog} onJump={jump} onAnnotate={annotate} onSaveXml={(xml) => runInline(() => saveXml(xml))}
            onValidate={() => runInline(async () => message((await api("validate", { body: { library } })).message))} />
        </main>
      </div>
      {view === "review" && <Review revision={revision} onRemove={(note) => openDialog("remove-note", note)} />}
      {view === "release-preview" && <ReleasePreview renderDraftNotes={(notes) => notes && (
        <section className="review-group">
          <h2>Draft release notes</h2>
          {notes.error ? <p role="alert" className="error">{notes.error}</p> : (
            <>
              {notes.metadata.warnings.length > 0 && (
                <ul>{notes.metadata.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
              )}
              <pre className="release-notes-markdown">{notes.markdown.split("\n")
                .filter((line) => !line.startsWith("<!-- OTA2 candidate ")).join("\n")}</pre>
            </>
          )}
        </section>
      )} />}
      {notice && (
        <div className={notice.error ? "notice notice-error" : "notice"}>
          <span role={notice.error ? "alert" : "status"}>{notice.message}</span>
          <button className="text-button" onClick={() => setNotice(null)} aria-label="Dismiss notification">Dismiss</button>
        </div>
      )}
      <footer className="footer">
        <a href="/LICENSE.txt" target="_blank" rel="noopener noreferrer">License</a>
        <a href="/NOTICE.txt" target="_blank" rel="noopener noreferrer">Notice</a>
        <a href="/CHANGELOG.md" target="_blank" rel="noopener noreferrer">Changelog</a>
      </footer>
      {dialog && (dialog.kind.startsWith("github-") ? (
        <GitHubDialog kind={dialog.kind} workspace={github} onResult={updateGitHub} onClose={closeDialog} />
      ) : objectDialogs.has(dialog.kind) ? (
        <ObjectDialogs {...{ dialog, selection, node, catalog, saveXml }} path={activePath}
          onSelect={navigate} onDelete={deleteObject} onMessage={message} onClose={closeDialog} />
      ) : (
        <WorkspaceDialogs {...{ dialog, selection, catalog, capabilities }} onCreateLibrary={createLibrary}
          onFork={fork} onRevert={revert} onRemoveNote={removeNote} onClose={closeDialog} />
      ))}
    </>
  );
}
