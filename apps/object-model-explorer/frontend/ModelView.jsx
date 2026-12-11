import { useEffect, useState } from "react";
import {
  byName, entityHref, entityTabs, filenameKey, fileTail, libraryHref, libraryTabs, relatedTabs,
  routeHref, schemaTabs, titleCase, versionsHref,
} from "./catalog.js";
import { Breadcrumbs, ItemLink, Message, MissingValue, PageHeader, Status, TablePanel, TableScroll, Tabs } from "./ViewComponents.jsx";

function CatalogView({ catalog, folder, library }) {
  const { model, parents, folderHref, namespaceByFolder } = catalog;
  const latest = new Map();
  for (const item of model.librariesByFolder.get(folder) || []) {
    const key = filenameKey(item.filename);
    const previous = latest.get(key);
    if (!previous || byName.compare(item.version, previous.version) > 0) latest.set(key, item);
  }
  const files = library
    ? [...model.versionsFor(library)].sort((a, b) => byName.compare(b.version, a.version))
    : [...latest.values()].sort((a, b) => byName.compare(a.name, b.name));
  const directories = library ? [] : parents.get(folder) || [];
  const directoryRows = directories.map((path) => [
    <ItemLink href={folderHref(path)} kind="folder">{fileTail(path)}</ItemLink>, "", "", "",
  ]);
  const libraryRows = files.map((item) => [
    <ItemLink href={libraryHref(item)} kind="library">{item.name}</ItemLink>,
    <span>
      <span className="version">{item.version}</span>
      {!library && <a className="secondary-link" href={versionsHref(item)}>All versions</a>}
    </span>,
    <Status>{item.status}</Status>,
    item.modified || <MissingValue />,
  ]);
  const trail = catalog.folderTrail(folder);
  if (library) trail.push(["All versions", versionsHref(library)]);
  return <>
    <Breadcrumbs catalog={catalog} parts={trail} />
    <PageHeader title={library ? "All versions of " + library.name : folder ? fileTail(folder) : "Root namespaces"}
      description={folder ? namespaceByFolder.get(folder) : "Browse OpenTravel libraries and their model entities."} />
    <TablePanel title={library ? "Available versions" : folder ? "Folder entries" : "Model catalog"}
      headers={["Name", "Version", "Status", "Last Modified"]} rows={[...directoryRows, ...libraryRows]}
      className="catalog-table" empty="No items in this namespace." filterLabel="Filter entries" />
  </>;
}

function PublishedCell({ record, catalog, context, type }) {
  const [text, links, colspan, header, marker] = record;
  const Cell = header ? "th" : "td";
  const severity = /warning/i.test(marker || "") ? "warning" : /error/i.test(marker || "") ? "error" : "";
  const raw = String(text ?? "");
  const parts = [];
  let offset = 0;
  for (const [label, address] of links || []) {
    if (!label) continue;
    const index = raw.indexOf(label, offset);
    if (index < 0) continue;
    const href = catalog.localHref(address, context, label, type);
    parts.push(raw.slice(offset, index), href ? <a key={index} href={href}>{label}</a> : label);
    offset = index + label.length;
  }
  parts.push(raw.slice(offset));
  return <Cell colSpan={colspan > 1 ? colspan : undefined} scope={header ? "col" : undefined}
    className={severity ? "with-marker" : undefined}>
    {severity && <span className={"severity severity-" + severity}>{titleCase(severity)}</span>}{parts}
  </Cell>;
}

function PublishedView({ record, label, catalog, context }) {
  const tables = record.tables.filter((rows) => rows.length);
  if (!tables.length) return <Message className="notice">{record.empty || "No entries for this view."}</Message>;
  return tables.map((rows, index) => {
    const header = rows[0].every((cell) => cell[3]);
    const title = rows[0].length === 1 && header ? rows[0][0][0] : label;
    const renderRow = (row, rowIndex) => <tr key={rowIndex}>{row.map((cell, column) =>
      <PublishedCell key={column} record={cell} catalog={catalog} context={context} type={row[1]?.[0]} />)}</tr>;
    return <section className="surface" key={index}>
      <TableScroll title={title || label + " " + (index + 1)}>
        <table className="published-table">
          {header && <thead>{renderRow(rows[0], 0)}</thead>}
          <tbody>{rows.slice(header ? 1 : 0).map(renderRow)}</tbody>
        </table>
      </TableScroll>
    </section>;
  });
}

function Unavailable({ children }) {
  return <Message className="notice">The selected source contains no published {children} record for this item.</Message>;
}

function LibraryDictionary({ library }) {
  const rows = library.entities.map((entity) => [
    <ItemLink href={entityHref(entity)} kind="entity">{entity.name}</ItemLink>, titleCase(entity.type), entity.description,
  ]);
  return <TablePanel title="Library entities" headers={["Name", "Type", "Description"]} rows={rows}
    className="dictionary-table" empty="No entities are defined in this library." filterLabel="Filter entities" />;
}

function descriptionOf(node) {
  const documentation = [...node.children].find((child) => child.localName === "Documentation");
  if (!documentation) return "";
  return [...documentation.children].filter((child) => /Description|Implementer|Deprecation/.test(child.localName))
    .map((child) => child.textContent.trim()).filter(Boolean).join("\n");
}

function fieldValues(model, entity, node, ignored = []) {
  const fields = [...node.attributes].filter((attribute) => !ignored.includes(attribute.localName) && !attribute.name.startsWith("xmlns"));
  if (!fields.length) return null;
  return <ul className="field-list">{fields.map((attribute) => {
    const target = model.resolveReference(entity, attribute, node);
    return <li key={attribute.name}>
      <strong>{titleCase(attribute.localName)}</strong>{" "}
      {target ? <a href={entityHref(target)}>{attribute.value}</a> : attribute.value}
    </li>;
  })}</ul>;
}

function memberName(node) {
  for (const field of ["name", "Name", "literal", "id", "label", "actionId"]) {
    const value = node.getAttribute(field);
    if (value) return value;
  }
  return titleCase(node.localName);
}

function memberChildren(node) {
  return [...node.children].filter((child) => child.localName !== "Documentation");
}

function ChildDictionary({ model, entity, nodes, title, label }) {
  const rows = nodes.map((child) => {
    const name = memberName(child);
    const facet = entity.facets?.find((item) => item.element === child);
    return [
      facet ? <ItemLink href={entityHref(facet)} kind="entity">{name}</ItemLink> : name,
      titleCase(child.localName),
      fieldValues(model, entity, child, ["name", "Name", "label", "id", "literal", "actionId"]),
      descriptionOf(child) || (!child.childElementCount ? child.textContent.trim() : ""),
    ];
  });
  return <TablePanel title={title} label={label || title} headers={["Name", "Type", "Details", "Description"]}
    rows={rows} className="dictionary-table" />;
}

function MemberBranch({ model, entity, member, depth = 0 }) {
  const children = memberChildren(member);
  if (!children.length) return null;
  const title = memberName(member);
  const table = <ChildDictionary model={model} entity={entity} nodes={children} title={depth ? undefined : title} label={title} />;
  const descendants = children.map((node, index) => <MemberBranch key={index} model={model} entity={entity} member={node} depth={depth + 1} />);
  return depth ? <details className="member-branch member-details"><summary>{title}</summary>{table}{descendants}</details>
    : <div className="member-branch">{table}{descendants}</div>;
}

function EntityDictionary({ model, entity }) {
  const attributes = entity.element && fieldValues(model, entity, entity.element, ["name"]);
  const children = entity.element ? memberChildren(entity.element) : [];
  const linkedFacets = entity.element ? entity.facets.filter((facet) => !entity.element.contains(facet.element)) : [];
  return <>
    {entity.description && <section className="surface">
      <div className="surface-heading"><h2>Description</h2></div><Message>{entity.description}</Message>
    </section>}
    {!entity.element && <Message className="notice">The selected source contains the published dictionary entry. Authored entity XML is unavailable.</Message>}
    {entity.aliasOf && <Message className="notice">Alias of <a href={entityHref(entity.aliasOf)}>{entity.aliasOf.name}</a></Message>}
    {attributes && <TablePanel title="Definition" rows={[[titleCase(entity.type), attributes]]} className="property-table" />}
    {!!children.length && <ChildDictionary model={model} entity={entity} nodes={children}
      title={children.every((child) => child.localName === "Value") ? "Values" : "Members"} />}
    {children.map((child, index) => <MemberBranch key={index} model={model} entity={entity} member={child} />)}
    {!!linkedFacets.length && <TablePanel title="Contextual facets" headers={["Name", "Library", "Description"]}
      rows={linkedFacets.map((facet) => [
        <ItemLink href={entityHref(facet)} kind="entity">{facet.displayName || facet.name}</ItemLink>,
        <a href={libraryHref(facet.library)}>{facet.library.name}</a>, facet.description,
      ])} />}
    {entity.element && !entity.description && !attributes && !children.length && !linkedFacets.length &&
      <Message className="notice">No additional dictionary details are defined for this entity.</Message>}
  </>;
}

function SchemaDeclaration({ xml, content, children }) {
  const [opened, setOpened] = useState(false);
  return <details className="schema-entry" onToggle={(event) => { if (event.currentTarget.open) setOpened(true); }}>
    <summary>{children}</summary>
    {opened && <pre><code>{xml ? new XMLSerializer().serializeToString(content) : JSON.stringify(content, null, 2)}</code></pre>}
  </details>;
}

function SchemaDictionary({ library }) {
  const schema = library.schema;
  const xml = library.format === "xsd";
  const declarations = xml
    ? [...schema.children].filter((node) => node.hasAttribute("name")).map((node) => ({
      name: node.getAttribute("name"), type: titleCase(node.localName),
      description: [...node.children].find((child) => child.localName === "annotation")?.textContent.trim(), content: node,
    }))
    : Object.entries(schema.$defs || schema.definitions || { [library.name]: schema }).map(([name, definition]) => ({
      name, type: definition?.["x-otm-entity"]?.EntityType || definition?.type || "",
      description: definition?.description, content: definition,
    }));
  const rows = declarations.map(({ name, type, description, content }) => [
    <SchemaDeclaration xml={xml} content={content}>{name}</SchemaDeclaration>,
    Array.isArray(type) ? type.join(", ") : titleCase(type), typeof description === "string" ? description : "",
  ]);
  return <TablePanel title="Schema declarations" headers={["Name", "Type", "Description"]} rows={rows}
    className="dictionary-table" empty="No named declarations were found in this schema." filterLabel="Filter declarations" />;
}

function LibraryInfo({ library, catalog }) {
  const root = library.root;
  const fields = [
    [library.schema ? "Schema name" : "Library name", library.name],
    ["Namespace", <a href={catalog.folderHref(library.folder)}>{library.namespace || library.baseNamespace}</a>],
    ["Version", <span className="version">{library.version}</span>],
    ["Description", root && descriptionOf(root)],
    ["Filename", library.filename],
    ["Status", <Status>{library.status}</Status>],
    ["Last modified", library.modified],
  ];
  for (const child of root?.children || []) {
    if (["VersionScheme", "Prefix", "CrcValue"].includes(child.localName)) {
      fields.push([titleCase(child.localName), child.textContent.trim()]);
    }
  }
  return <TablePanel title="Library details" rows={fields.map(([label, value]) => [label, value || <MissingValue />])}
    className="property-table" />;
}

function RawContent({ library }) {
  const [download, setDownload] = useState("");
  useEffect(() => {
    const type = library.format === "json" ? "application/json" : "application/xml";
    const url = URL.createObjectURL(new Blob([library.xml], { type }));
    setDownload(url);
    return () => URL.revokeObjectURL(url);
  }, [library]);
  return <section className="surface">
    <div className="surface-heading">
      <h2>{library.filename}</h2>
      {download && <a className="action" href={download} download={library.filename}>Download file</a>}
    </div>
    <pre className="raw-content" tabIndex={0} aria-label="Raw content"><code>{library.xml}</code></pre>
  </section>;
}

function referenceRows(references, direction, libraryOnly) {
  const seen = new Set();
  const rows = [];
  for (const ref of references) {
    const entity = ref[direction];
    const library = ref[direction + "Library"] || entity?.library;
    if (!library) continue;
    const key = library.path + (libraryOnly ? "" : "|" + (entity?.name || "") + "|" + ref.attribute + "|" + ref.value);
    if (seen.has(key)) continue;
    seen.add(key);
    rows.push(libraryOnly || !entity ? [
      <ItemLink href={libraryHref(library)} kind="library">{library.name}</ItemLink>, library.namespace,
    ] : [
      <ItemLink href={entityHref(entity)} kind="entity">{entity.name}</ItemLink>,
      <a href={libraryHref(library)}>{library.name}</a>, ref.value || "",
    ]);
  }
  return rows;
}

function Usage({ model, item }) {
  const libraryOnly = !item.library;
  const headers = libraryOnly ? ["Library", "Namespace"] : ["Entity", "Library", "Reference"];
  const sections = [
    ["Direct where-used", model.whereUsed(item), "source"],
    ["Indirect where-used", model.indirectWhereUsed(item), "source"],
  ];
  if (libraryOnly) sections.unshift(["Direct references", model.directUses(item), "target"]);
  return <>
    <Message className="notice">These references were calculated from the OTM files in the selected source.</Message>
    {sections.map(([title, references, direction]) => <TablePanel key={title} title={title} headers={headers}
      rows={referenceRows(references, direction, libraryOnly)} empty="No references in the local files." />)}
  </>;
}

function Validation({ model, item }) {
  const report = model.validationFor(item);
  return <>
    {report.source !== "published" && <Unavailable>validation</Unavailable>}
    {!report.findings.length && report.available &&
      <Message className="notice">No findings for this item in the captured library validation.</Message>}
    {!!report.findings.length && <TablePanel title={report.source === "published" ? "Validation findings" : "Local checks"}
      headers={["Severity", "Validation Source", "Message"]}
      rows={report.findings.map(({ severity, source, message }) => [
        <span className={"severity severity-" + severity}>{titleCase(severity)}</span>, source, message,
      ])} />}
  </>;
}

function LibraryBody({ catalog, library, page }) {
  if (page === "libraryRawContent.html") return <RawContent library={library} />;
  if (library.schema) {
    if (page === "libraryInfo.html") return <LibraryInfo library={library} catalog={catalog} />;
    return <SchemaDictionary library={library} />;
  }
  const published = library.views?.[page];
  if (published) return <>
    <PublishedView record={published} label={libraryTabs.get(page)} catalog={catalog} context={library} />
    {page === "libraryUsage.html" && !published.tables.length && <Usage model={catalog.model} item={library} />}
  </>;
  if (page === "libraryDictionary.html") return <LibraryDictionary library={library} />;
  if (page === "libraryUsage.html") return <Usage model={catalog.model} item={library} />;
  if (page === "libraryValidation.html") return <Validation model={catalog.model} item={library} />;
  if (page === "libraryInfo.html") return <LibraryInfo library={library} catalog={catalog} />;
  return <Unavailable>{libraryTabs.get(page).toLowerCase()}</Unavailable>;
}

function LibraryView({ catalog, library, page }) {
  return <>
    <Breadcrumbs catalog={catalog} parts={[...catalog.folderTrail(library.folder), [library.name, libraryHref(library)]]} />
    <PageHeader title={library.name}
      kicker={library.schema ? (library.format === "json" ? "JSON Schema" : "XML Schema") : "Library"}
      meta={<>
        <span className="version">{library.version}</span>
        <a href={catalog.folderHref(library.folder)}>{library.namespace || library.baseNamespace}</a>
        {library.status && <Status>{library.status}</Status>}
      </>}
      action={<a className="action" href={versionsHref(library)}>All versions</a>} />
    <Tabs tabs={library.schema ? schemaTabs : libraryTabs} current={page} href={(tab) => libraryHref(library, tab)} label="Library views" />
    <LibraryBody catalog={catalog} library={library} page={page} />
  </>;
}

function EntityBody({ catalog, entity, page }) {
  const library = entity.library;
  const published = catalog.data.entityViews?.[library.path]?.[entity.name]?.[page];
  if (published) return <>
    <PublishedView record={published} label={entityTabs.get(page)} catalog={catalog} context={library} />
    {page === "entityUsage.html" && !published.tables.length && !entity.publishedOnly && <Usage model={catalog.model} item={entity} />}
  </>;
  if (page === "entityDictionary.html") return <EntityDictionary model={catalog.model} entity={entity} />;
  if (page === "entityUsage.html") return entity.publishedOnly
    ? <Unavailable>where-used</Unavailable> : <Usage model={catalog.model} item={entity} />;
  return <Validation model={catalog.model} item={entity} />;
}

function EntityView({ catalog, entity, page }) {
  const library = entity.library;
  const trail = [...catalog.folderTrail(library.folder), [library.name, libraryHref(library)]];
  if (entity.parent) trail.push([entity.parent.name, entityHref(entity.parent)]);
  trail.push([entity.name, entityHref(entity)]);
  return <>
    <Breadcrumbs catalog={catalog} parts={trail} />
    <PageHeader title={entity.name} kicker={titleCase(entity.type)} meta={<>
      <a href={libraryHref(library)}>{library.name}</a><span className="version">{library.version}</span>
      <a href={catalog.folderHref(library.folder)}>{library.namespace || library.baseNamespace}</a>
    </>} />
    <Tabs tabs={entityTabs} current={page} href={(tab) => entityHref(entity, tab)} label="Entity views" />
    <EntityBody catalog={catalog} entity={entity} page={page} />
  </>;
}

function UnresolvedEntity({ catalog, view }) {
  const { folder, page, params, namespace, name, label, libraries } = view;
  const candidates = catalog.model.entityCandidates(name, namespace, { label: params.get("label"), type: params.get("type") });
  return <>
    <Breadcrumbs catalog={catalog} parts={[...catalog.folderTrail(folder), [label]]} />
    <PageHeader title={label} kicker={params.get("type")} description={namespace} />
    <Tabs tabs={entityTabs} current={page} href={(tab) => routeHref(tab, params)} label="Entity views" />
    <Message className="notice">This entity reference has no unique definition in the selected source.</Message>
    {candidates.length ? <TablePanel title="Matching local entities" headers={["Name", "Library", "Version"]}
      rows={candidates.map((entity) => [
        <ItemLink href={entityHref(entity, page)} kind="entity">{entity.name}</ItemLink>,
        <a href={libraryHref(entity.library)}>{entity.library.name}</a>, entity.library.version,
      ])} /> : !!libraries.length && <TablePanel title="Libraries in this namespace" headers={["Name", "Version"]}
      rows={libraries.map((library) => [<ItemLink href={libraryHref(library)} kind="library">{library.name}</ItemLink>, library.version])} />}
  </>;
}

export default function ModelView({ catalog, view }) {
  const { kind, page, folder, library, entity, title, record } = view;
  let content;
  if (kind === "catalog") content = <CatalogView catalog={catalog} folder={folder} library={library} />;
  else if (kind === "library") content = <LibraryView catalog={catalog} library={library} page={page} />;
  else if (kind === "entity") content = <EntityView catalog={catalog} entity={entity} page={page} />;
  else if (kind === "unresolved") content = <UnresolvedEntity catalog={catalog} view={view} />;
  else if (kind === "related") content = <>
    <Breadcrumbs catalog={catalog} parts={[...catalog.folderTrail(folder), [title]]} />
    <PageHeader title={title} kicker={relatedTabs.get(page)} />
    <PublishedView record={record} label={relatedTabs.get(page) || title} catalog={catalog} />
  </>;
  else content = <>
    <Breadcrumbs catalog={catalog} parts={[]} />
    <PageHeader title="Record unavailable" action={<a className="action" href={catalog.folderHref("")}>Browse namespaces</a>} />
    <Message className="notice">This address has no matching record in the selected model source.</Message>
  </>;
  const skipped = catalog.data.skipped?.length || 0;
  return <>
    {!!skipped && <Message className="notice">{skipped} model files could not be read. Open the source picker for details.</Message>}
    {content}
  </>;
}
