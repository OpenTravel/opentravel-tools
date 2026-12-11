import { isValidElement, useState } from "react";
import { fileTail } from "./catalog.js";

export function Icon({ kind }) {
  return <span className={"icon icon-" + kind} aria-hidden="true" />;
}

export function ItemLink({ children, href, kind }) {
  return <a className="item-link" href={href}><Icon kind={kind} />{children}</a>;
}

export function Message({ children, className = "empty" }) {
  return <p className={className}>{children}</p>;
}

export function MissingValue() {
  return <span className="missing-value" title="No recorded value">—</span>;
}

export function Status({ children }) {
  return children
    ? <span className={"status status-" + String(children).toLowerCase().replace(/[^a-z]+/g, "-")}>{children}</span>
    : <MissingValue />;
}

export function Breadcrumbs({ catalog, parts }) {
  const trail = [["Catalog", catalog.folderHref("")], ...parts];
  return <nav className="breadcrumbs" aria-label="Breadcrumb">
    <ol>{trail.map(([label, href], index) => <li key={index}>
      {index === trail.length - 1 ? <span aria-current="page">{label}</span> : <a href={href}>{label}</a>}
    </li>)}</ol>
  </nav>;
}

export function PageHeader({ title, kicker, description, meta, action }) {
  return <div className="page-header">
    <div className="page-title">
      {kicker && <p className="page-kicker">{kicker}</p>}
      <h1>{title}</h1>
      {description && <p className="page-description">{description}</p>}
      {meta && <p className="page-meta">{meta}</p>}
    </div>
    {action}
  </div>;
}

export function Tabs({ tabs, current, href, label }) {
  return <nav className="view-tabs" aria-label={label}>
    {[...tabs].map(([page, title]) => <a key={page} href={href(page)} aria-current={page === current ? "page" : undefined}>{title}</a>)}
  </nav>;
}

export function TableScroll({ title, children }) {
  return <div className="table-scroll" tabIndex={0} role="region" aria-label={title || "Record details"}>{children}</div>;
}

function cellText(value) {
  if (Array.isArray(value)) return value.map(cellText).join(" ");
  if (isValidElement(value)) return cellText(value.props.children);
  return typeof value === "string" || typeof value === "number" ? String(value) : "";
}

export function TablePanel({ title, label = title, headers = [], rows = [], className, empty, filterLabel }) {
  const [filter, setFilter] = useState("");
  const needle = filter.trim().toLowerCase();
  const filterable = title && filterLabel && rows.length > 6;
  const matches = rows.map((cells) => !needle || cellText(cells).toLowerCase().includes(needle));
  const count = matches.filter(Boolean).length;
  const emptyText = !rows.length ? empty : count === 0 ? "No matching entries." : "";
  return <section className="surface">
    {title && <div className="surface-heading">
      <h2>{title}</h2>
      {filterable && <>
        <label className="filter">
          <span className="sr-only">{filterLabel}</span>
          <input type="search" placeholder={filterLabel} value={filter} onChange={(event) => setFilter(event.target.value)} />
        </label>
        <span className="sr-only" aria-live="polite">{needle && (count + (count === 1 ? " match" : " matches"))}</span>
      </>}
    </div>}
    <TableScroll title={label}>
      <table className={className}>
        {!!headers.length && <thead><tr>{headers.map((header) => <th scope="col" key={header}>{header}</th>)}</tr></thead>}
        <tbody>
          {rows.map((cells, index) => <tr key={index} hidden={!matches[index]}>
            {cells.map((cell, column) => <td key={column}>{cell}</td>)}
          </tr>)}
          {emptyText && <tr><td className="empty-cell" colSpan={headers.length || 1}>{emptyText}</td></tr>}
        </tbody>
      </table>
    </TableScroll>
  </section>;
}

export function NamespaceTree({ catalog, folder }) {
  const [toggled, setToggled] = useState(() => new Map());

  function listAt(parent, id, hidden) {
    return <ul id={id} hidden={hidden}>{(catalog.parents.get(parent) || []).map((child) => {
      const label = fileTail(child);
      const current = child === folder;
      const hasChildren = catalog.parents.has(child);
      const open = toggled.get(child) ?? (current || folder.startsWith(child + "/"));
      const descendantsId = "namespace-children-" + child;
      return <li key={child}>
        <div className={"tree-row" + (current ? " is-current" : "")}>
          {hasChildren ? <button type="button" className="tree-toggle" aria-label={"Toggle " + label + " namespaces"}
            aria-controls={descendantsId} aria-expanded={open}
            onClick={() => setToggled((previous) => new Map(previous).set(child, !open))} /> :
            <span className="tree-spacer" />}
          <a href={catalog.folderHref(child)} aria-current={current ? "location" : undefined}><Icon kind="folder" />{label}</a>
        </div>
        {hasChildren && listAt(child, descendantsId, !open)}
      </li>;
    })}</ul>;
  }

  return <nav id="namespace-tree" className="namespace-tree" aria-label="Namespaces">{listAt("")}</nav>;
}
