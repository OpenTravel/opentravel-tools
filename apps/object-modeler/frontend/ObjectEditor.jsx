import { useEffect, useState } from "react";
import { api } from "./api.js";
import { Field, ReferenceLinks, Table } from "./components.jsx";
import {
  cardinality, flatten, kindLabel, libraryGroup, lines, memberId, pathKey, pathLabel,
} from "./model.js";

const tabs = [
  ["structure", "Structure"], ["annotation", "Annotations"], ["usage", "Where used"], ["xml", "Source XML"],
];

function Structure({ item, path, onPath, onDialog, busy }) {
  const fields = flatten(item.tree);
  return (
    <>
      <div className="actions">
        <button onClick={() => onPath([])}>Object properties</button>
        <button disabled={busy} onClick={() => onDialog("edit-fields")}>Edit model fields…</button>
        <button disabled={busy} onClick={() => onDialog("add-child")}>Add child…</button>
        {path.length > 0 && <button disabled={busy} onClick={() => onDialog("remove-child")}>Remove selected child…</button>}
      </div>
      {fields.length ? (
        <Table headings={["Object / field", "Kind", "Type", "Cardinality"]}>
          {fields.map(({ node, path: rowPath }) => {
            const key = pathKey(rowPath);
            const type = node.attributes.type || node.attributes.extends || node.attributes.baseType;
            const selected = key === pathKey(path);
            return (
              <tr key={key} className={selected ? "selected-row" : undefined}>
                <td>
                  <button className={"text-button indent-" + Math.min(7, rowPath.length - 1)}
                    aria-pressed={selected} onClick={() => onPath(rowPath)}>
                    {node.name || kindLabel(node.kind)}
                  </button>
                </td>
                <td>{kindLabel(node.kind)}</td>
                <td>{type ? <button className="text-button" onClick={() => onDialog("type", type)}>{type}</button> : "—"}</td>
                <td className="cardinality">{cardinality(node)}</td>
              </tr>
            );
          })}
        </Table>
      ) : <p className="quiet">This object has no child fields.</p>}
    </>
  );
}

function Annotation({ item, node, path, onPath, onSave, onDialog, busy }) {
  const fields = [{ path: [] }, ...flatten(item.tree)];
  return (
    <form className="editor-form" onSubmit={(event) => {
      event.preventDefault();
      const values = new FormData(event.currentTarget);
      onSave(values.get("description"), lines(values.get("references")));
    }}>
      <Field label="Apply to">
        <select value={pathKey(path)} onChange={(event) => onPath(JSON.parse(event.target.value))}>
          {fields.map(({ path }) => (
            <option value={pathKey(path)} key={pathKey(path)}>{pathLabel(path) || "Object description"}</option>
          ))}
        </select>
      </Field>
      <Field label="Description">
        <textarea name="description" required rows={5} defaultValue={node.description} />
      </Field>
      <Field label="References">
        <textarea name="references" rows={3} defaultValue={node.references.join("\n")}
          placeholder="One HTTP or HTTPS link per line" />
      </Field>
      <div className="actions">
        <button type="submit" className="primary" disabled={busy}>Save annotation</button>
        <button type="button" disabled={busy} onClick={() => onDialog("release-note")}>Log release note…</button>
      </div>
    </form>
  );
}

function Usage({ library, entity, onJump }) {
  const [result, setResult] = useState({});
  useEffect(() => {
    const request = new AbortController();
    api("usage", { query: { library, entity }, signal: request.signal })
      .then((rows) => setResult({ rows }))
      .catch((error) => {
        if (!request.signal.aborted) setResult({ error: error.message });
      });
    return () => request.abort();
  }, [library, entity]);

  if (result.error) return <p className="error" role="alert">{result.error}</p>;
  if (!result.rows) return <p className="quiet" role="status">Looking for references…</p>;
  if (!result.rows.length) return <p className="quiet">No references found in the local model tree.</p>;
  return (
    <Table headings={["Library", "Object", "Field", "Reference"]}>
      {result.rows.map((row, index) => (
        <tr key={index}>
          <td>{row.library.split("/").at(-1)}</td>
          <td><button className="text-button" onClick={() => onJump(row.library, row.entity, row.kind)}>
            {row.entity || row.kind}
          </button></td>
          <td>{row.field}</td>
          <td>{row.attribute} × {row.count}</td>
        </tr>
      ))}
    </Table>
  );
}

function Source({ item, onSave, onDialog, busy }) {
  return (
    <form className="editor-form" onSubmit={(event) => {
      event.preventDefault();
      onSave(new FormData(event.currentTarget).get("xml"));
    }}>
      <Field label="OTM member XML">
        <textarea className="xml-editor" name="xml" defaultValue={item.xml} spellCheck={false} required />
      </Field>
      <div className="actions">
        <button type="submit" className="primary" disabled={busy}>Validate and save XML</button>
        <button type="button" disabled={busy} onClick={() => onDialog("delete-object")}>Delete object…</button>
      </div>
    </form>
  );
}

function Inspector({ selection, node, path, onDialog, onValidate, onAnnotation, busy }) {
  if (!selection) return null;
  const { library, details } = selection;
  return (
    <aside className="inspector" aria-label="Library and selection details">
      <section className="inspector-section">
        <div className="section-heading">
          <h2>Library details</h2>
          {library.edited && <span className="badge">Local edits</span>}
        </div>
        <dl>
          <dt>Version</dt><dd>{library.version || "—"}</dd>
          <dt>Status</dt><dd>{library.status}</dd>
          <dt>Namespace</dt><dd>{library.namespace}</dd>
        </dl>
        <div className="inspector-actions">
          <button disabled={busy} onClick={onValidate}>Validate library</button>
          <button disabled={busy} onClick={() => onDialog("compare")}>Compare versions…</button>
          <button disabled={busy} onClick={() => onDialog("fork")}>Create version…</button>
          {library.edited && <button disabled={busy} onClick={() => onDialog("revert")}>Revert library draft…</button>}
        </div>
      </section>
      {node ? (
        <section className="inspector-section">
          <h2>Selection</h2>
          <p className="selected-name">{pathLabel(path) || node.name || kindLabel(node.kind)}</p>
          <p className="quiet">{node.description || "No description recorded."}</p>
          <ReferenceLinks urls={node.references} />
          <button className="text-button" onClick={onAnnotation}>Edit description</button>
        </section>
      ) : details.imports.length > 0 && (
        <section className="inspector-section">
          <h2>Imports</h2>
          <ul className="reference-list">
            {details.imports.map((item, index) => (
              <li key={index}>{item.prefix || "—"} · {item.namespace}</li>
            ))}
          </ul>
        </section>
      )}
    </aside>
  );
}

export function ObjectEditor({
  selection, node, path, tab, onTab, onPath, onDialog, onValidate, onAnnotate, onSaveXml, onJump, busy,
}) {
  const { library, entity, item } = selection || {};
  const objectKey = entity ? library.path + "/" + memberId(entity) : "";
  return (
    <>
      <section className="editor" aria-label="Object editor" aria-busy={busy}>
        <div className="model-heading">
          <div>
            <p className="breadcrumbs">{library ? [...libraryGroup(library), library.name + " " + library.version].join(" / ") : "Local workspace"}</p>
            {entity && <p className="kind-label">{kindLabel(entity.kind)}</p>}
            <h1>{entity?.name || library?.name || "Object Modeler"}</h1>
          </div>
          {library && <button disabled={busy} onClick={() => onDialog("new-object")}>New object</button>}
        </div>
        {item?.tree.description && <p className="object-description">{item.tree.description}</p>}
        {item ? (
          <>
            <nav className="tabs" aria-label="Object views">
              {tabs.map(([id, label]) => <button key={id} aria-current={tab === id || undefined}
                onClick={() => onTab(id)}>{label}</button>)}
            </nav>
            <div className="editor-panel">
              {tab === "structure" && <Structure {...{ item, path, onPath, onDialog, busy }} />}
              {tab === "annotation" && <Annotation key={objectKey + item.digest + pathKey(path)} {...{
                item, node, path, onPath, onDialog, busy, onSave: onAnnotate,
              }} />}
              {tab === "usage" && <Usage key={objectKey + item.digest} library={library.path}
                entity={memberId(entity)} onJump={onJump} />}
              {tab === "xml" && <Source key={objectKey + item.digest} {...{ item, onDialog, busy, onSave: onSaveXml }} />}
            </div>
          </>
        ) : <p className="quiet">{library ? "Select an object to view its structure." : "Select a library or find an object to begin."}</p>}
      </section>
      <Inspector {...{ selection, node, path, onDialog, onValidate, busy }} onAnnotation={() => onTab("annotation")} />
    </>
  );
}
