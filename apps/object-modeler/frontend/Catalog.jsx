import { useDeferredValue, useMemo, useState } from "react";
import { Check } from "./components.jsx";
import { kindLabel, libraryFamily, memberId } from "./model.js";

const byVersion = (a, b) => b.version.localeCompare(a.version, undefined, { numeric: true });
const sortLibraries = (a, b) => a.name.localeCompare(b.name) || byVersion(a, b) || a.path.localeCompare(b.path);
const sortMembers = (a, b) => a.name.localeCompare(b.name) || a.kind.localeCompare(b.kind);
const glyphs = {
  CoreObject: "CO", BusinessObject: "BO", ChoiceObject: "CH", Simple: "ST",
  ValueWithAttrs: "VA", Resource: "RE", Service: "SV",
};

function libraryResults(catalog, namespace, latest, selected, term) {
  const scope = catalog.filter((library) => !namespace || library.path.startsWith(namespace + "/"));
  let visible = scope;
  if (latest) {
    const newest = new Map();
    for (const library of [...scope].sort(byVersion)) {
      const family = libraryFamily(library);
      if (!newest.has(family)) newest.set(family, library);
    }
    visible = Array.from(newest.values());
    const active = scope.find((library) => library.path === selected);
    if (active && !visible.includes(active)) visible.push(active);
  }
  return visible.filter((library) => !term || library.path.toLowerCase().includes(term) ||
    library.members.some((member) => member.name.toLowerCase().includes(term))).sort(sortLibraries);
}

export function Catalog({ catalog, selection, loading, onSelect, onCreate, disabled }) {
  const [query, setQuery] = useState("");
  const [namespace, setNamespace] = useState("");
  const [latest, setLatest] = useState(true);
  const term = useDeferredValue(query.trim().toLowerCase());
  const selected = selection?.library.path;
  const namespaces = useMemo(() => Array.from(new Set(catalog.map((library) => library.path.split("/")[0])
    .filter((part) => !part.endsWith(".otm")))).sort(), [catalog]);
  const results = useMemo(() => libraryResults(catalog, namespace, latest, selected, term),
    [catalog, namespace, latest, selected, term]);

  return (
    <aside className="catalog" aria-label="Model catalog">
      <div className="catalog-controls">
        <div className="section-heading"><h2>Libraries</h2><span className="quiet">{results.length}</span></div>
        <input type="search" aria-label="Find a library or object" placeholder="Find a library or object"
          value={query} onChange={(event) => setQuery(event.target.value)} />
        <div className="catalog-filters">
          <select aria-label="Namespace filter" value={namespace} onChange={(event) => setNamespace(event.target.value)}>
            <option value="">All namespaces</option>
            {namespaces.map((name) => <option key={name}>{name}</option>)}
          </select>
          <Check checked={latest} onChange={(event) => setLatest(event.target.checked)}>Latest versions</Check>
        </div>
      </div>
      <div className="library-list">
        {loading && <p className="quiet">Loading libraries…</p>}
        {!loading && !results.length && <p className="quiet">{catalog.length
          ? "No matching libraries or objects." : "No libraries in this workspace yet."}</p>}
        <ul className="catalog-list">
          {results.map((library) => {
            const current = library.path === selected;
            const members = current || term ? library.members.filter((member) =>
              !term || library.name.toLowerCase().includes(term) || member.name.toLowerCase().includes(term))
              .sort(sortMembers) : [];
            return (
              <li key={library.path}>
                <button className="library-row" aria-current={current || undefined} disabled={disabled}
                  title={library.path} onClick={() => onSelect(library.path)}>
                  <span>{library.name}</span><span className="library-version">{library.version}
                    {library.edited && <span title="Local edits" aria-label="Local edits"> •</span>}
                  </span>
                </button>
                {members.length > 0 && (
                  <ul className="catalog-list members">
                    {members.map((entry) => {
                      const active = current && selection.entity && memberId(selection.entity) === memberId(entry);
                      const glyph = glyphs[entry.kind] || (entry.kind.startsWith("Enumeration") ? "EN" : "CF");
                      return (
                        <li key={memberId(entry)}>
                          <button className="member-row" aria-current={active || undefined} disabled={disabled}
                            title={kindLabel(entry.kind)} onClick={() => onSelect(library.path, entry)}>
                            <span className="kind-glyph" aria-hidden="true">{glyph}</span><span>{entry.name}</span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </li>
            );
          })}
        </ul>
      </div>
      <div className="catalog-footer">
        <span className="quiet">{catalog.length} library versions</span>
        <button className="text-button" disabled={disabled} onClick={onCreate}>New library</button>
      </div>
    </aside>
  );
}
