import { useEffect, useState } from "react";
import { api } from "./api.js";
import { ReferenceLinks } from "./components.jsx";
import { pathLabel } from "./model.js";

function changeValue(value) {
  if (value === undefined || value === null) return "";
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

export function DiffCards({ changes }) {
  return changes.map((change, index) => (
    <article className="card" key={index}>
      <span className="badge">{change.impact}</span>
      <p>{pathLabel(change.path) || "Library"} · {change.field}</p>
      {("before" in change || "after" in change) && (
        <div className="diff-values">
          <div>Previous<pre>{changeValue(change.before)}</pre></div>
          <div>Current<pre>{changeValue(change.after)}</pre></div>
        </div>
      )}
    </article>
  ));
}

export function Review({ revision, onRemove }) {
  const [result, setResult] = useState({});
  useEffect(() => {
    const request = new AbortController();
    const signal = request.signal;
    Promise.all([api("changes", { signal }), api("notes", { signal })])
      .then(([changes, notes]) => setResult({ changes, notes, revision }))
      .catch((error) => {
        if (!signal.aborted) setResult({ error: error.message, revision });
      });
    return () => request.abort();
  }, [revision]);

  return (
    <main id="main" className="review">
      <div className="model-heading">
        <h1>Review changes</h1>
        <a className="button-link" href="/api/review.patch" download>Download Git patch</a>
      </div>
      {result.revision !== revision ? <p role="status" className="quiet">Preparing review…</p>
        : result.error ? <p role="alert" className="error">{result.error}</p>
        : (
          <>
            <p className="quiet">{result.changes.length} edited libraries · {result.notes.length} linked release notes</p>
            {result.changes.map((library) => (
              <section key={library.library} className="review-group">
                <h2>{library.library}</h2>
                {library.changes.length ? <DiffCards changes={library.changes.slice(0, 80)} />
                  : <p className="quiet">No semantic changes.</p>}
                {library.changes.length > 80 && <p className="quiet">The Git patch includes the full change.</p>}
              </section>
            ))}
            {result.notes.length > 0 && (
              <section className="review-group">
                <h2>Release notes</h2>
                {result.notes.map((note) => (
                  <article className="card" key={JSON.stringify([note.library, note.entity, note.title])}>
                    <h3>{note.title}</h3>
                    <p>{note.use_case}</p>
                    <ReferenceLinks urls={note.links} />
                    <p>{note.examples?.length || 0} examples</p>
                    <button onClick={() => onRemove(note)}>Remove release note…</button>
                  </article>
                ))}
              </section>
            )}
          </>
        )}
    </main>
  );
}
