import { useState } from "react";
import { api } from "./api.js";
import { Check, Dialog, Field } from "./components.jsx";
import { libraryFamily, lines, memberId } from "./model.js";
import { DiffCards } from "./Review.jsx";

function Compare({ selection, catalog, onClose }) {
  const [changes, setChanges] = useState(null);
  const { library, entity } = selection;
  const previous = catalog.filter((entry) => entry.path !== library.path && libraryFamily(entry) === libraryFamily(library));
  async function submit(values) {
    setChanges(null);
    const changes = await api("diff", { body: {
      library: library.path,
      previous: values.get("previous"),
      entity: values.has("only-entity") ? memberId(entity) : null,
      options: {
        ignore_docs: values.has("ignore-docs"),
        ignore_metadata: values.has("ignore-metadata"),
        ignore_versions: values.has("ignore-versions"),
      },
    } });
    setChanges(changes);
    return false;
  }
  return (
    <Dialog title="Compare versions" onSubmit={submit} submitLabel="Compare" onClose={onClose}>
      <Field label="Previous library">
        <select name="previous">
          <option value="">Original workspace version</option>
          {previous.map((entry) => <option key={entry.path} value={entry.path}>{entry.name} {entry.version}</option>)}
        </select>
      </Field>
      <div className="actions">
        <Check name="only-entity" disabled={!entity}>Selected object</Check>
        <Check name="ignore-docs">Ignore documentation</Check>
        <Check name="ignore-metadata">Ignore metadata</Check>
        <Check name="ignore-versions">Ignore versions</Check>
      </div>
      {changes && <div aria-live="polite">
        <p>{changes.length} changes</p>
        <DiffCards changes={changes.slice(0, 75)} />
        {changes.length > 75 && <p>Use the CLI diff command for the full report.</p>}
      </div>}
    </Dialog>
  );
}

function Export({ selection, capabilities, onClose }) {
  const [mode, setMode] = useState(selection?.entity ? "native" : "release");
  const [result, setResult] = useState(null);
  const [working, setWorking] = useState(false);
  async function submit(values) {
    setResult(null);
    setWorking(true);
    try {
      setResult(await api("export", { body: {
        library: selection?.library.path,
        entity: selection?.entity.name,
        profile: mode,
        name: values.get("folder").trim(),
        label: values.get("label")?.trim(),
        history: values.has("history"),
        branches: lines(values.get("branches") || ""),
      } }));
      return false;
    } finally {
      setWorking(false);
    }
  }
  return (
    <Dialog title="Export a model draft" onClose={onClose} onSubmit={submit} submitLabel="Export">
      <Field label="Profile">
        <select value={mode} onChange={(event) => setMode(event.target.value)}>
          <option value="native" disabled={!selection?.entity}>Python preview of selected object</option>
          <option value="release">Publication from editable source</option>
          {capabilities.compatibility && <option value="compatibility">Compatibility export from a prior publication</option>}
        </select>
      </Field>
      <Field label="New output folder name"><input name="folder" required placeholder="my-release" /></Field>
      {mode === "release" && (
        <>
          <Field label={capabilities.publicationProfile ? "Branches (optional)" : "Branches"}>
            <textarea name="branches" rows={3} placeholder="One relative branch path per line"
              required={!capabilities.publicationProfile} />
          </Field>
          {capabilities.publicationProfile && <p className="quiet">Leave branches empty to use the {capabilities.publicationProfile} release profile.</p>}
          <Field label="Release label (optional)"><input name="label" /></Field>
          <Check name="history">Include older versions in selected branches</Check>
        </>
      )}
      {working && <p role="status">Writing and validating the export. A full publication can take a few minutes.</p>}
      {result && (
        <div aria-live="polite" className="export-result">
          <p>Export written to</p>
          <pre>{result.directory}</pre>
          <p>Release gate {result.quality.release_gate}</p>
          {result.quality.excluded_local_edits?.length > 0 && (
            <p>{result.quality.excluded_local_edits.length} edited libraries were outside the export scope.</p>
          )}
          <ul>
            {Object.entries(result.quality.checks).map(([name, row]) => (
              <li key={name}>{name} · {row.checked} checked, {row.failed} failed</li>
            ))}
          </ul>
        </div>
      )}
    </Dialog>
  );
}

export function WorkspaceDialogs({
  dialog, selection, catalog, capabilities, onCreateLibrary, onFork, onRevert, onRemoveNote, onClose,
}) {
  switch (dialog.kind) {
    case "export": return <Export {...{ selection, capabilities, onClose }} />;
    case "compare": return <Compare {...{ selection, catalog, onClose }} />;
    case "new-library": return (
      <Dialog title="New library" onClose={onClose} onSubmit={onCreateLibrary} submitLabel="Create library">
        <Field label="Library path"><input name="path" required placeholder="OTM/MyLibrary_1_0_0.otm" /></Field>
        <Field label="Namespace"><input name="namespace" type="url" required placeholder="https://example.org/model/v1" /></Field>
        <Field label="Prefix"><input name="prefix" required placeholder="myLib-0100" /></Field>
        <Field label="First core object"><input name="name" required placeholder="InitialObject" /></Field>
      </Dialog>
    );
    case "fork": return (
      <Dialog title="Create a library version" onClose={onClose} onSubmit={onFork} submitLabel="Create version">
        <p>Create a draft with a new version and a link to the preceding library.</p>
        <Field label="Version"><input name="version" required placeholder="2.0.0" /></Field>
      </Dialog>
    );
    case "revert": return (
      <Dialog title="Revert local library edits?" onClose={onClose} onSubmit={onRevert} submitLabel="Revert library">
        <p>Remove the draft copy of {selection.library.name} {selection.library.version}.</p>
      </Dialog>
    );
    case "remove-note": return (
      <Dialog title="Remove this release note?" onClose={onClose} onSubmit={() => onRemoveNote(dialog.value)} submitLabel="Remove note">
        <p>{dialog.value.title}</p>
      </Dialog>
    );
    default: return null;
  }
}
