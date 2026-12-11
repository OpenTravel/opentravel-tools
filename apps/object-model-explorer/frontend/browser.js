(() => {
  "use strict";

  const explorePage = "explore.html";
  const libraryTabs = new Map([
    ["libraryDictionary.html", "Dictionary"],
    ["libraryUsage.html", "Uses / Where-Used"],
    ["libraryValidation.html", "Errors & Warnings"],
    ["libraryReleases.html", "Releases"],
    ["libraryAssemblies.html", "Assemblies"],
    ["libraryHistory.html", "History"],
    ["libraryInfo.html", "General Info"],
    ["libraryRawContent.html", "Raw Content"],
  ]);
  const entityTabs = new Map([
    ["entityDictionary.html", "Dictionary"],
    ["entityUsage.html", "Where-Used"],
    ["entityValidation.html", "Errors & Warnings"],
  ]);
  const schemaTabs = new Map([
    ["libraryDictionary.html", "Dictionary"],
    ["libraryInfo.html", "General Info"],
    ["libraryRawContent.html", "Raw Content"],
  ]);
  const relatedTabs = new Map([
    ["releaseView.html", "Release"],
    ["releaseAssemblies.html", "Release Assemblies"],
    ["assemblyView.html", "Assembly"],
  ]);
  const publicationUrl = "https://opentravelmodel.net/console/";
  const defaultNamespace = "http://www.opentravel.org/";
  const pageMain = document.getElementById("main-content");
  const main = document.getElementById("model-view");
  const workspace = document.getElementById("workspace");
  const namespaceSidebar = document.getElementById("namespace-sidebar");
  const tree = document.getElementById("namespace-tree");
  const picker = document.getElementById("source-panel");
  const sourceTrigger = document.getElementById("change-source");
  const sourceOptions = [...picker.querySelectorAll('input[name="source-mode"]')];
  const sourcePanels = {
    opentravel: document.getElementById("opentravel-source"),
    custom: document.getElementById("github-source"),
    local: document.getElementById("local-source"),
  };
  const releases = document.getElementById("opentravel-release");
  const retryReleases = document.getElementById("retry-releases");
  const githubUrl = document.getElementById("github-url");
  const localFolder = document.getElementById("local-folder");
  const sourceStatus = document.getElementById("source-status");
  const skippedFiles = document.getElementById("source-skipped");
  const snapshotLabel = document.getElementById("snapshot-label");
  let data;
  let model;
  let loading;
  let rawUrl;
  let openTravelFolders = [];

  function element(tag, className, ...content) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.append(...content.filter((value) => value != null && value !== ""));
    return node;
  }

  function link(label, href, className) {
    const node = element("a", className, label);
    node.href = href;
    return node;
  }

  function icon(kind) {
    const node = element("span", "icon icon-" + kind);
    node.setAttribute("aria-hidden", "true");
    return node;
  }

  function message(text, className = "empty") {
    return element("p", className, text);
  }

  const parents = new Map();
  const folderByNamespace = new Map();
  const namespaceByFolder = new Map();
  const librariesByNamespace = new Map();
  const expanded = new Set();
  const collapsed = new Set();

  const byName = new Intl.Collator("en", { numeric: true, sensitivity: "base" });
  const rootOrder = ["sigtravel", "Sandbox", "OTM", "M2C"];
  const titleCase = (value) => String(value).replace(/[_-]+/g, " ").replace(
    /([a-z])([A-Z])/g, "$1 $2"
  ).replace(/^./, (letter) => letter.toUpperCase());
  const fileTail = (path) => path.split("/").at(-1);
  const folderParent = (path) => path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "";
  const cleanPage = (page) => {
    const normalized = page.replace(/\.htm$/, ".html");
    return normalized === "browse.html" ? explorePage : normalized;
  };
  const filenameKey = (filename) => filename.replace(/_\d+_\d+_\d+(?=(?:_Trim)?\.)/i, "");
  const namespaceKey = (namespace) => namespace.replace(/^https?:\/\/(?:www\.)?([^/]+)/i, (_, host) => host.toLowerCase()).replace(/\/$/, "");

  function routeHref(page, params = {}) {
    const query = new URLSearchParams(params).toString();
    return "#/" + page + (query ? "?" + query : "");
  }

  function folderHref(folder) {
    return folder ? routeHref(explorePage, { baseNamespace: namespaceByFolder.get(folder) }) : routeHref(explorePage);
  }

  function libraryHref(library, page = "libraryDictionary.html") {
    return routeHref(page, {
      baseNamespace: library.baseNamespace,
      filename: library.filename,
      version: library.version,
      path: library.path,
    });
  }

  function versionsHref(library) {
    return routeHref(explorePage, { baseNamespace: library.baseNamespace, filename: library.filename });
  }

  function entityHref(entity, page = "entityDictionary.html") {
    return routeHref(page, {
      namespace: entity.namespace || entity.library.namespace,
      localName: entity.name,
      path: entity.library.path,
    });
  }

  function readRoute(url) {
    if (url.hash.startsWith("#/")) {
      try {
        url = new URL(url.hash.slice(2), publicationUrl);
      } catch {
        return { page: "", params: new URLSearchParams() };
      }
    }
    return { page: cleanPage(fileTail(url.pathname)) || explorePage, params: url.searchParams };
  }

  const relatedViews = new Map();

  function relatedKey(page, params) {
    const query = new URLSearchParams(params);
    query.sort();
    return page + (query.size ? "?" + query : "") + query.toString();
  }

  function applySource(source) {
    const nextModel = window.OTMModel.buildModel(source);
    for (const index of [parents, folderByNamespace, namespaceByFolder, librariesByNamespace, expanded, collapsed, relatedViews]) {
      index.clear();
    }
    data = source;
    model = nextModel;
    for (const [address, view] of Object.entries(data.related || {})) {
      const route = readRoute(new URL(address, publicationUrl));
      relatedViews.set(relatedKey(route.page, route.params), view);
    }

    for (const folder of model.folders) {
      if (!folder) continue;
      const index = folder.lastIndexOf("/");
      const parent = index < 0 ? "" : folder.slice(0, index);
      if (!parents.has(parent)) parents.set(parent, []);
      parents.get(parent).push(folder);
      namespaceByFolder.set(folder, defaultNamespace + folder);
    }
    for (const [folder, children] of parents) {
      children.sort((a, b) => {
        const ai = rootOrder.indexOf(a);
        const bi = rootOrder.indexOf(b);
        if (!folder && (ai >= 0 || bi >= 0)) return (ai < 0 ? rootOrder.length : ai) - (bi < 0 ? rootOrder.length : bi);
        return byName.compare(fileTail(a), fileTail(b));
      });
    }

    function indexNamespace(namespace, library) {
      if (!namespace) return;
      const key = namespaceKey(namespace);
      if (!librariesByNamespace.has(key)) librariesByNamespace.set(key, []);
      librariesByNamespace.get(key).push(library);
    }

    for (const library of model.libraries) {
      if (library.baseNamespace) namespaceByFolder.set(library.folder, library.baseNamespace);
      indexNamespace(library.baseNamespace, library);
      if (namespaceKey(library.namespace || "") !== namespaceKey(library.baseNamespace || "")) {
        indexNamespace(library.namespace, library);
      }
    }
    for (const [folder, namespace] of namespaceByFolder) {
      folderByNamespace.set(namespaceKey(namespace), folder);
      folderByNamespace.set(namespaceKey(defaultNamespace + folder), folder);
    }
  }

  function matchingLibrary(params) {
    const path = params.get("path");
    if (path) return model.libraryByPath.get(path);
    const baseNamespace = params.get("baseNamespace");
    const filename = params.get("filename");
    const version = params.get("version");
    if (!baseNamespace || !filename) return undefined;
    const files = librariesByNamespace.get(namespaceKey(baseNamespace)) || [];
    return files.find((item) => item.filename === filename && (!version || item.version === version)) ||
      files.find((item) => filenameKey(item.filename) === filenameKey(filename) && (!version || item.version === version));
  }

  function matchingEntity(params, context, label = params.get("label"), type = params.get("type")) {
    const name = params.get("localName");
    const namespace = params.get("namespace");
    const path = params.get("path");
    if (!name) return undefined;
    if (path) return model.libraryByPath.get(path)?.entityByName.get(name);
    if (!namespace) return undefined;
    return model.resolveEntity(name, namespace, context, { label, type });
  }

  function matchingFolder(params) {
    const ns = params.get("baseNamespace");
    return ns && ns !== defaultNamespace ? folderByNamespace.get(namespaceKey(ns)) : "";
  }

  function localHref(address, context, label, type) {
    let url;
    try {
      url = new URL(address, publicationUrl);
    } catch {
      return undefined;
    }
    if (!["http:", "https:"].includes(url.protocol) || !["opentravelmodel.net", "www.opentravelmodel.net"].includes(url.hostname)) {
      return undefined;
    }
    if (!url.pathname.startsWith("/console/")) return undefined;
    const { page, params } = readRoute(url);
    if (page === explorePage) {
      if (params.has("filename")) {
        const library = matchingLibrary(params);
        return library && versionsHref(library);
      }
      const folder = matchingFolder(params);
      return folder === undefined ? undefined : folderHref(folder);
    }
    if (libraryTabs.has(page)) {
      const library = matchingLibrary(params);
      return library && libraryHref(library, page);
    }
    if (entityTabs.has(page)) {
      const namespace = params.get("namespace");
      const name = params.get("localName");
      if (!namespace || !name) return undefined;
      const local = page === "entityDictionary.html" && context?.namespace === namespace
        ? context.entityByName.get(name) : null;
      const entity = local || matchingEntity(params, context, label, type);
      if (entity) return entityHref(entity, page);
      return routeHref(page, { namespace, localName: name, label: label || name, type: type || "" });
    }
    return relatedViews.has(relatedKey(page, params)) ? routeHref(page, params) : undefined;
  }

  function folderTrail(folder) {
    const trail = [];
    while (folder) {
      trail.unshift([fileTail(folder), folderHref(folder)]);
      folder = folderParent(folder);
    }
    return trail;
  }

  function breadcrumbs(parts) {
    const nav = element("nav", "breadcrumbs");
    nav.setAttribute("aria-label", "Breadcrumb");
    const list = element("ol");
    nav.append(list);
    const entries = [["Catalog", folderHref("")], ...parts];
    entries.forEach(([label, href], index) => {
      const last = index === entries.length - 1;
      const value = last ? element("span", "", label) : link(label, href);
      if (last) value.setAttribute("aria-current", "page");
      list.append(element("li", "", value));
    });
    return nav;
  }

  function renderTree(folder) {
    function listAt(parent) {
      const list = element("ul");
      for (const child of parents.get(parent) || []) {
        const label = fileTail(child);
        const current = child === folder;
        const row = element("div", "tree-row" + (current ? " is-current" : ""));
        const anchor = link(label, folderHref(child));
        anchor.prepend(icon("folder"));
        if (current) anchor.setAttribute("aria-current", "location");
        const item = element("li", "", row);
        if (parents.has(child)) {
          const toggle = element("button", "tree-toggle");
          toggle.type = "button";
          toggle.setAttribute("aria-label", "Toggle " + label + " namespaces");
          const descendants = listAt(child);
          const activeBranch = current || folder.startsWith(child + "/");
          const open = expanded.has(child) || (activeBranch && !collapsed.has(child));
          const descendantsId = "namespace-children-" + child;
          descendants.id = descendantsId;
          toggle.setAttribute("aria-controls", descendantsId);
          descendants.hidden = !open;
          toggle.setAttribute("aria-expanded", String(open));
          toggle.addEventListener("click", () => {
            const next = descendants.hidden;
            descendants.hidden = !next;
            toggle.setAttribute("aria-expanded", String(next));
            if (next) {
              expanded.add(child);
              collapsed.delete(child);
            } else {
              collapsed.add(child);
              expanded.delete(child);
            }
          });
          row.append(toggle, anchor);
          item.append(descendants);
        } else {
          row.append(element("span", "tree-spacer"), anchor);
        }
        list.append(item);
      }
      return list;
    }
    tree.replaceChildren(listAt(""));
  }

  function pageHeader(title, { kicker, description, meta = [], action } = {}) {
    const details = element("div", "page-title",
      kicker && element("p", "page-kicker", kicker),
      element("h1", "", title),
      description && element("p", "page-description", description),
      meta.length ? element("p", "page-meta", ...meta) : null
    );
    return element("div", "page-header", details, action);
  }

  function tabsFor(tabs, current, href, label) {
    const nav = element("nav", "view-tabs");
    nav.setAttribute("aria-label", label);
    for (const [page, title] of tabs) {
      const tab = link(title, href(page));
      if (page === current) tab.setAttribute("aria-current", "page");
      nav.append(tab);
    }
    return nav;
  }

  function tablePanel({ title, label = title, headers = [], rows = [], className, empty, filterLabel }) {
    const section = element("section", "surface");
    const heading = title ? element("div", "surface-heading", element("h2", "", title)) : null;
    const table = element("table", className);
    if (headers.length) {
      const cells = headers.map((value) => {
        const header = element("th", "", value);
        header.scope = "col";
        return header;
      });
      table.append(element("thead", "", element("tr", "", ...cells)));
    }
    const body = element("tbody");
    const displayedRows = rows.map((cells) => element("tr", "", ...cells.map((cell) => element("td", "", cell))));
    body.append(...displayedRows);
    if (!rows.length && empty) {
      const cell = element("td", "empty-cell", empty);
      cell.colSpan = headers.length || 1;
      body.append(element("tr", "", cell));
    }
    if (rows.length > 6 && filterLabel && heading) {
      const input = element("input");
      input.type = "search";
      input.placeholder = filterLabel;
      const label = element("label", "filter", element("span", "sr-only", filterLabel), input);
      const allText = displayedRows.map((row) => row.textContent.toLowerCase());
      const noMatches = element("td", "empty-cell", "No matching entries.");
      noMatches.colSpan = headers.length || 1;
      const noMatchesRow = element("tr", "", noMatches);
      noMatchesRow.hidden = true;
      body.append(noMatchesRow);
      const live = element("span", "sr-only");
      live.setAttribute("aria-live", "polite");
      input.addEventListener("input", () => {
        const needle = input.value.trim().toLowerCase();
        let count = 0;
        displayedRows.forEach((row, index) => {
          row.hidden = !allText[index].includes(needle);
          if (!row.hidden) count++;
        });
        noMatchesRow.hidden = count !== 0;
        live.textContent = count + (count === 1 ? " match" : " matches");
      });
      heading.append(label, live);
    }
    table.append(body);
    section.append(...[heading, tableScroll(table, label)].filter(Boolean));
    return section;
  }

  function tableScroll(table, title) {
    const wrap = element("div", "table-scroll", table);
    wrap.tabIndex = 0;
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label", title || "Record details");
    return wrap;
  }

  function missingValue() {
    const span = element("span", "missing-value", "—");
    span.title = "No recorded value";
    return span;
  }

  function status(value) {
    if (!value) return missingValue();
    return element("span", "status status-" + String(value).toLowerCase().replace(/[^a-z]+/g, "-"), value);
  }

  function itemLink(name, href, kind) {
    const anchor = link(name, href, "item-link");
    anchor.prepend(icon(kind));
    return anchor;
  }

  function versionList(library) {
    return [...model.versionsFor(library)].sort((a, b) => byName.compare(b.version, a.version));
  }

  function catalogTable(folder, library) {
    const directories = library ? [] : parents.get(folder) || [];
    const latest = new Map();
    for (const item of model.librariesByFolder.get(folder) || []) {
      const key = filenameKey(item.filename);
      const previous = latest.get(key);
      if (!previous || byName.compare(item.version, previous.version) > 0) latest.set(key, item);
    }
    const files = library ? versionList(library) : [...latest.values()].sort((a, b) => byName.compare(a.name, b.name));
    const directoryRows = directories.map((path) => [itemLink(fileTail(path), folderHref(path), "folder"), "", "", ""]);
    const libraryRows = files.map((item) => {
      const version = element("span", "version", item.version);
      const versionCell = element("span", "", version);
      if (!library) versionCell.append(link("All versions", versionsHref(item), "secondary-link"));
      return [
        itemLink(item.name, libraryHref(item), "library"),
        versionCell,
        status(item.status),
        item.modified || missingValue(),
      ];
    });
    return tablePanel({
      title: library ? "Available versions" : folder ? "Folder entries" : "Model catalog",
      headers: ["Name", "Version", "Status", "Last Modified"],
      rows: [...directoryRows, ...libraryRows],
      className: "catalog-table",
      empty: "No items in this namespace.",
      filterLabel: "Filter entries",
    });
  }

  function showBrowse(params) {
    const folder = matchingFolder(params);
    const library = params.has("filename") ? matchingLibrary(params) : null;
    if (folder === undefined || (params.has("filename") && !library)) return missingPage();
    const trail = folderTrail(folder);
    if (library) trail.push(["All versions", versionsHref(library)]);
    main.append(breadcrumbs(trail), pageHeader(
      library ? "All versions of " + library.name : folder ? fileTail(folder) : "Root namespaces",
      { description: folder ? namespaceByFolder.get(folder) : "Browse OpenTravel libraries and their model entities." }
    ), catalogTable(folder, library));
    return folder;
  }

  function publishedCell([text, links, colspan, header, marker], context, type) {
    const cell = element(header ? "th" : "td");
    if (colspan > 1) cell.colSpan = colspan;
    if (header) cell.scope = "col";
    if (marker && /error|warning/i.test(marker)) {
      const severity = /warning/i.test(marker) ? "warning" : "error";
      cell.classList.add("with-marker");
      cell.append(element("span", "severity severity-" + severity, titleCase(severity)));
    }
    const raw = String(text ?? "");
    let offset = 0;
    for (const [label, address] of links || []) {
      if (!label) continue;
      const index = raw.indexOf(label, offset);
      if (index < 0) continue;
      const href = localHref(address, context, label, type);
      cell.append(raw.slice(offset, index), href ? link(label, href) : label);
      offset = index + label.length;
    }
    cell.append(raw.slice(offset));
    return cell;
  }

  function writePublished(view, label, context) {
    const tables = view.tables.filter((rows) => rows.length);
    if (!tables.length) {
      main.append(message(view.empty || "No entries for this view.", "notice"));
      return;
    }
    for (const [index, rows] of tables.entries()) {
      const table = element("table", "published-table");
      const body = element("tbody");
      rows.forEach((row, rowIndex) => {
        const type = row[1]?.[0];
        const tableRow = element("tr", "", ...row.map((cell) => publishedCell(cell, context, type)));
        if (rowIndex === 0 && row.every((cell) => cell[3])) table.append(element("thead", "", tableRow));
        else body.append(tableRow);
      });
      table.append(body);
      const tableName = rows[0].length === 1 && rows[0][0][3] ? rows[0][0][0] : label;
      main.append(element("section", "surface", tableScroll(table, tableName || label + " " + (index + 1))));
    }
  }

  function unavailable(title) {
    return message("The selected source contains no published " + title + " record for this item.", "notice");
  }

  function libraryDictionary(library) {
    const rows = library.entities.map((entity) => [
      itemLink(entity.name, entityHref(entity), "entity"),
      titleCase(entity.type),
      entity.description,
    ]);
    return tablePanel({
      title: "Library entities",
      headers: ["Name", "Type", "Description"],
      rows,
      className: "dictionary-table",
      empty: "No entities are defined in this library.",
      filterLabel: "Filter entities",
    });
  }

  function descriptionOf(node) {
    const documentation = [...node.children].find((child) => child.localName === "Documentation");
    if (!documentation) return "";
    const descriptions = [...documentation.children].filter((child) => /Description|Implementer|Deprecation/.test(child.localName));
    return descriptions.map((child) => child.textContent.trim()).filter(Boolean).join("\n");
  }

  function fieldValues(entity, node, ignored = []) {
    const values = element("ul", "field-list");
    for (const attr of node.attributes) {
      if (ignored.includes(attr.localName) || attr.name.startsWith("xmlns")) continue;
      const target = model.resolveReference(entity, attr, node);
      const value = target ? link(attr.value, entityHref(target)) : attr.value;
      values.append(element("li", "", element("strong", "", titleCase(attr.localName)), " ", value));
    }
    return values.childElementCount ? values : "";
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

  function childDictionary(entity, children, title, label) {
    const rows = children.map((child) => {
      const name = memberName(child);
      const facet = entity.facets?.find((item) => item.element === child);
      return [
        facet ? itemLink(name, entityHref(facet), "entity") : name,
        titleCase(child.localName),
        fieldValues(entity, child, ["name", "Name", "label", "id", "literal", "actionId"]),
        descriptionOf(child) || (!child.childElementCount ? child.textContent.trim() : ""),
      ];
    });
    return tablePanel({ title, label, headers: ["Name", "Type", "Details", "Description"], rows, className: "dictionary-table" });
  }

  function memberBranch(entity, member, depth = 0) {
    const children = memberChildren(member);
    if (!children.length) return null;
    const title = memberName(member);
    const table = childDictionary(entity, children, depth === 0 ? title : undefined, title);
    const descendants = children.flatMap((child) => memberBranch(entity, child, depth + 1) || []);
    if (!depth) return element("div", "member-branch", table, ...descendants);
    return element("details", "member-branch member-details",
      element("summary", "", title), table, ...descendants
    );
  }

  function entityDictionary(entity) {
    if (entity.description) {
      main.append(element("section", "surface", element("div", "surface-heading", element("h2", "", "Description")),
        message(entity.description)
      ));
    }
    if (!entity.element) {
      main.append(message("The selected source contains the published dictionary entry. Authored entity XML is unavailable.", "notice"));
      return;
    }
    if (entity.aliasOf) {
      main.append(element("p", "notice", "Alias of ", link(entity.aliasOf.name, entityHref(entity.aliasOf))));
    }
    const attributes = fieldValues(entity, entity.element, ["name"]);
    if (attributes) main.append(tablePanel({
      title: "Definition", rows: [[titleCase(entity.type), attributes]], className: "property-table",
    }));
    const children = memberChildren(entity.element);
    if (children.length) main.append(childDictionary(entity, children,
      children.every((child) => child.localName === "Value") ? "Values" : "Members"
    ));
    main.append(...children.flatMap((child) => memberBranch(entity, child) || []));
    const linkedFacets = entity.facets.filter((facet) => !entity.element.contains(facet.element));
    if (linkedFacets.length) {
      main.append(tablePanel({
        title: "Contextual facets",
        headers: ["Name", "Library", "Description"],
        rows: linkedFacets.map((facet) => [
          itemLink(facet.displayName || facet.name, entityHref(facet), "entity"),
          link(facet.library.name, libraryHref(facet.library)),
          facet.description,
        ]),
      }));
    }
    if (!entity.description && !attributes && !children.length && !linkedFacets.length) {
      main.append(message("No additional dictionary details are defined for this entity.", "notice"));
    }
  }

  function schemaDictionary(library) {
    const schema = library.schema;
    const xml = library.format === "xsd";
    const declarations = xml
      ? [...schema.children].filter((node) => node.hasAttribute("name")).map((node) => ({
        name: node.getAttribute("name"),
        type: titleCase(node.localName),
        description: [...node.children].find((child) => child.localName === "annotation")?.textContent.trim(),
        content: node,
      }))
      : Object.entries(schema.$defs || schema.definitions || { [library.name]: schema }).map(([name, definition]) => ({
        name,
        type: definition?.["x-otm-entity"]?.EntityType || definition?.type || "",
        description: definition?.description,
        content: definition,
      }));
    const rows = declarations.map(({ name, type, description, content }) => {
      const item = element("details", "schema-entry", element("summary", "", name));
      item.addEventListener("toggle", () => {
        if (item.open && item.childElementCount === 1) {
          const value = xml ? new XMLSerializer().serializeToString(content) : JSON.stringify(content, null, 2);
          item.append(element("pre", "", element("code", "", value)));
        }
      });
      return [item, Array.isArray(type) ? type.join(", ") : titleCase(type), description];
    });
    return tablePanel({
      title: "Schema declarations",
      headers: ["Name", "Type", "Description"],
      rows,
      className: "dictionary-table",
      empty: "No named declarations were found in this schema.",
      filterLabel: "Filter declarations",
    });
  }

  function libraryInfo(library) {
    const root = library.root;
    const fields = [
      [library.schema ? "Schema name" : "Library name", library.name],
      ["Namespace", link(library.namespace || library.baseNamespace, folderHref(library.folder))],
      ["Version", element("span", "version", library.version)],
      ["Description", root && descriptionOf(root)],
      ["Filename", library.filename],
      ["Status", status(library.status)],
      ["Last modified", library.modified],
    ];
    if (root) {
      for (const child of root.children) {
        if (["VersionScheme", "Prefix", "CrcValue"].includes(child.localName)) {
          fields.push([titleCase(child.localName), child.textContent.trim()]);
        }
      }
    }
    main.append(tablePanel({
      title: "Library details",
      rows: fields.map(([label, value]) => [label, value || missingValue()]),
      className: "property-table",
    }));
  }

  function rawContent(library) {
    const type = library.format === "json" ? "application/json" : "application/xml";
    rawUrl = URL.createObjectURL(new Blob([library.xml], { type }));
    const download = link("Download file", rawUrl, "action");
    download.download = library.filename;
    const title = element("div", "surface-heading", element("h2", "", library.filename), download);
    const code = element("pre", "raw-content", element("code", "", library.xml));
    code.tabIndex = 0;
    code.setAttribute("aria-label", "Raw content");
    main.append(element("section", "surface", title, code));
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
        itemLink(library.name, libraryHref(library), "library"),
        library.namespace,
      ] : [
        itemLink(entity.name, entityHref(entity), "entity"),
        link(library.name, libraryHref(library)),
        ref.value || "",
      ]);
    }
    return rows;
  }

  function usage(item) {
    const libraryOnly = !item.library;
    const headers = libraryOnly ? ["Library", "Namespace"] : ["Entity", "Library", "Reference"];
    const sections = [
      ["Direct where-used", model.whereUsed(item), "source"],
      ["Indirect where-used", model.indirectWhereUsed(item), "source"],
    ];
    if (libraryOnly) sections.unshift(["Direct references", model.directUses(item), "target"]);
    const localScope = message("These references were calculated from the OTM files in the selected source.", "notice");
    main.append(localScope);
    for (const [title, references, direction] of sections) {
      main.append(tablePanel({
        title, headers, rows: referenceRows(references, direction, libraryOnly), empty: "No references in the local files.",
      }));
    }
  }

  function validation(item) {
    const report = model.validationFor(item);
    if (report.source !== "published") main.append(unavailable("validation"));
    if (!report.findings.length) {
      if (report.available) main.append(message("No findings for this item in the captured library validation.", "notice"));
      return;
    }
    main.append(tablePanel({
      title: report.source === "published" ? "Validation findings" : "Local checks",
      headers: ["Severity", "Validation Source", "Message"],
      rows: report.findings.map((finding) => [
        element("span", "severity severity-" + finding.severity, titleCase(finding.severity)),
        finding.source,
        finding.message,
      ]),
    }));
  }

  function showLibrary(page, library) {
    const tabs = library.schema ? schemaTabs : libraryTabs;
    const version = element("span", "version", library.version);
    const trail = [...folderTrail(library.folder), [library.name, libraryHref(library)]];
    const namespace = link(library.namespace || library.baseNamespace, folderHref(library.folder));
    const meta = [version, namespace];
    if (library.status) meta.push(status(library.status));
    main.append(
      breadcrumbs(trail),
      pageHeader(library.name, { kicker: library.schema ? (library.format === "json" ? "JSON Schema" : "XML Schema") : "Library", meta, action: link("All versions", versionsHref(library), "action") }),
      tabsFor(tabs, page, (tab) => libraryHref(library, tab), "Library views")
    );
    const published = library.views?.[page] || data.views?.[library.path]?.[page];
    document.title = library.name + " · " + (tabs.get(page) || "Model") + " · OpenTravel Model Explorer";
    if (page === "libraryRawContent.html") rawContent(library);
    else if (library.schema) {
      if (page === "libraryInfo.html") libraryInfo(library);
      else main.append(schemaDictionary(library));
    } else if (published) {
      writePublished(published, libraryTabs.get(page), library);
      if (page === "libraryUsage.html" && !published.tables.length) usage(library);
    }
    else if (page === "libraryDictionary.html") main.append(libraryDictionary(library));
    else if (page === "libraryUsage.html") usage(library);
    else if (page === "libraryValidation.html") validation(library);
    else if (page === "libraryInfo.html") libraryInfo(library);
    else main.append(unavailable(libraryTabs.get(page).toLowerCase()));
    return library.folder;
  }

  function showEntity(page, entity) {
    const library = entity.library;
    const trail = [...folderTrail(library.folder), [library.name, libraryHref(library)]];
    if (entity.parent) trail.push([entity.parent.name, entityHref(entity.parent)]);
    trail.push([entity.name, entityHref(entity)]);
    const namespace = link(library.namespace || library.baseNamespace, folderHref(library.folder));
    main.append(
      breadcrumbs(trail),
      pageHeader(entity.name, {
        kicker: titleCase(entity.type),
        meta: [link(library.name, libraryHref(library)), element("span", "version", library.version), namespace],
      }),
      tabsFor(entityTabs, page, (tab) => entityHref(entity, tab), "Entity views")
    );
    document.title = entity.name + " · " + entityTabs.get(page) + " · OpenTravel Model Explorer";
    const published = data.entityViews?.[library.path]?.[entity.name]?.[page];
    if (published) {
      writePublished(published, entityTabs.get(page), library);
      if (page === "entityUsage.html" && !published.tables.length && !entity.publishedOnly) usage(entity);
    }
    else if (page === "entityDictionary.html") entityDictionary(entity);
    else if (page === "entityUsage.html") {
      if (entity.publishedOnly) main.append(unavailable("where-used"));
      else usage(entity);
    }
    else validation(entity);
    return library.folder;
  }

  function showUnresolvedEntity(page, params) {
    const namespace = params.get("namespace");
    const name = params.get("localName");
    if (!namespace || !name) return missingPage();
    const libraries = (librariesByNamespace.get(namespaceKey(namespace)) || [])
      .filter((library) => namespaceKey(library.namespace || "") === namespaceKey(namespace));
    const folder = libraries[0]?.folder || "";
    const title = params.get("label") || name;
    main.append(
      breadcrumbs([...folderTrail(folder), [title]]),
      pageHeader(title, { kicker: params.get("type"), description: namespace }),
      tabsFor(entityTabs, page, (tab) => routeHref(tab, params), "Entity views"),
      message("This entity reference has no unique definition in the selected source.", "notice")
    );
    const candidates = model.entityCandidates(name, namespace, {
      label: params.get("label"), type: params.get("type"),
    });
    if (candidates.length) main.append(tablePanel({
      title: "Matching local entities",
      headers: ["Name", "Library", "Version"],
      rows: candidates.map((entity) => [
        itemLink(entity.name, entityHref(entity, page), "entity"),
        link(entity.library.name, libraryHref(entity.library)),
        entity.library.version,
      ]),
    }));
    else if (libraries.length) main.append(tablePanel({
      title: "Libraries in this namespace",
      headers: ["Name", "Version"],
      rows: libraries.map((library) => [itemLink(library.name, libraryHref(library), "library"), library.version]),
    }));
    document.title = title + " · " + entityTabs.get(page) + " · OpenTravel Model Explorer";
    return folder;
  }

  function showRelated(page, params) {
    const view = relatedViews.get(relatedKey(page, params));
    if (!view) return missingPage();
    const title = view.title || params.get("filename") || relatedTabs.get(page);
    const folder = matchingFolder(params) || "";
    main.append(breadcrumbs([...folderTrail(folder), [title]]), pageHeader(title, { kicker: relatedTabs.get(page) }));
    writePublished(view, relatedTabs.get(page) || title);
    document.title = title + " · OpenTravel Model Explorer";
    return folder;
  }

  function missingPage() {
    main.append(
      breadcrumbs([]),
      pageHeader("Record unavailable", { action: link("Browse namespaces", folderHref(""), "action") }),
      message("This address has no matching record in the selected model source.", "notice")
    );
    return "";
  }

  function render() {
    if (!model || main.hidden) return;
    if (rawUrl) {
      URL.revokeObjectURL(rawUrl);
      rawUrl = undefined;
    }
    const { page, params } = readRoute(new URL(location.href));
    main.replaceChildren();
    document.title = "OpenTravel Model Explorer";
    let folder;
    if (page === explorePage || page === "index.html") {
      folder = showBrowse(params);
    } else if (libraryTabs.has(page)) {
      const library = matchingLibrary(params);
      folder = library ? showLibrary(page, library) : missingPage();
    } else if (entityTabs.has(page)) {
      const entity = matchingEntity(params);
      folder = entity ? showEntity(page, entity) : showUnresolvedEntity(page, params);
    } else if (relatedTabs.has(page)) {
      folder = showRelated(page, params);
    } else {
      folder = missingPage();
    }
    if (data.skipped?.length) {
      main.prepend(message(data.skipped.length + " model files could not be read. Open the source picker for details.", "notice"));
    }
    if (!namespaceSidebar.hidden) renderTree(folder);
  }

  function showPicker(visible) {
    const hasNamespaces = !visible && model.folders.some(Boolean);
    picker.hidden = !visible;
    main.hidden = visible;
    namespaceSidebar.hidden = !hasNamespaces;
    workspace.classList.toggle("with-namespaces", hasNamespaces);
    pageMain.classList.toggle("choosing-source", visible);
    sourceTrigger.hidden = !model;
    snapshotLabel.hidden = visible;
    if (visible) {
      releases.value = "";
      githubUrl.value = "";
      sourceFeedback("");
      skippedFiles.hidden = !data.skipped?.length;
      document.title = "OpenTravel Model Explorer";
    }
    const label = visible ? "Return to model" : "Change model source";
    sourceTrigger.setAttribute("aria-label", label);
    sourceTrigger.title = label;
    sourceTrigger.setAttribute("aria-expanded", String(visible));
  }

  function sourceFeedback(text, error = false) {
    sourceStatus.dataset.error = String(error);
    sourceStatus.textContent = text;
  }

  function startLoading(message) {
    loading?.abort();
    loading = new AbortController();
    sourceFeedback(message);
    return loading;
  }

  function updateSourceAddress({ githubAddress, release, hash = folderHref("") }) {
    const url = new URL(location.href);
    if (url.protocol !== "file:") {
      url.searchParams.delete("source");
      url.searchParams.delete("release");
      if (githubAddress) url.searchParams.set("source", githubAddress);
      if (release) url.searchParams.set("release", release);
    }
    url.hash = hash;
    history.replaceState(null, "", url);
  }

  async function selectSource(load, label, { keepAddress = false, githubAddress, release } = {}) {
    const request = startLoading("Loading " + label + "…");
    try {
      const source = await load(request.signal);
      if (request.signal.aborted) return;
      applySource(source);
      if (!keepAddress) updateSourceAddress({ githubAddress, release });
      snapshotLabel.textContent = release || label;
      snapshotLabel.title = source.revision ? "Git revision " + source.revision : "";
      const count = source.libraries.length;
      sourceFeedback(count + (count === 1 ? " file" : " files") + " loaded from " + label + "."
        + (source.skipped.length ? " " + source.skipped.length + " unreadable." : ""));
      skippedFiles.hidden = !source.skipped.length;
      skippedFiles.querySelector("ul").replaceChildren(...source.skipped.map((file) => element("li", "", file)));
      showPicker(false);
      render();
      if (!keepAddress) pageMain.focus();
    } catch (error) {
      if (!request.signal.aborted) sourceFeedback(error.message || "Unable to read the selected model source.", true);
    } finally {
      if (loading === request) loading = undefined;
    }
  }

  function selectGitHub(keepAddress = false) {
    const address = githubUrl.value.trim();
    return selectSource((signal) => window.ExplorerSources.githubSource(address, signal), "GitHub",
      { keepAddress, githubAddress: address });
  }

  function selectRelease(name, keepAddress = false) {
    const folder = openTravelFolders.find((candidate) => candidate.name === name);
    if (folder) return selectSource(folder.load, "OpenTravel", { keepAddress, release: name });
  }

  async function listReleases(savedRelease) {
    const request = startLoading("Loading OpenTravel releases…");
    releases.disabled = true;
    releases.replaceChildren(new Option("Select a release", ""));
    retryReleases.hidden = true;
    try {
      const folders = await window.ExplorerSources.openTravelFolders(
        OPEN_TRAVEL_MODEL_DEFAULT_REPOSITORY, request.signal
      );
      if (request.signal.aborted) return;
      openTravelFolders = folders.sort((a, b) => byName.compare(b.name, a.name));
      releases.append(...openTravelFolders.map(({ name }) => new Option(name, name)));
      releases.disabled = !openTravelFolders.length;
      sourceFeedback(openTravelFolders.length ? "" : "No release folders were found.");
      if (savedRelease && openTravelFolders.some(({ name }) => name === savedRelease)) {
        releases.value = savedRelease;
        selectRelease(savedRelease, true);
      } else if (savedRelease) {
        sourceFeedback("The release in this link is unavailable. Choose a release folder.", true);
      }
    } catch (error) {
      if (!request.signal.aborted) {
        sourceFeedback(error.message || "Unable to list OpenTravel releases.", true);
        retryReleases.hidden = false;
      }
    } finally {
      if (loading === request) loading = undefined;
    }
  }

  function selectMode(mode, savedRelease) {
    loading?.abort();
    sourceFeedback("");
    skippedFiles.hidden = true;
    for (const option of sourceOptions) option.checked = option.value === mode;
    for (const [name, panel] of Object.entries(sourcePanels)) panel.hidden = name !== mode;
    if (mode === "opentravel") listReleases(savedRelease);
  }

  for (const option of sourceOptions) {
    option.addEventListener("change", () => selectMode(option.value));
  }
  releases.addEventListener("change", () => selectRelease(releases.value));
  retryReleases.addEventListener("click", () => listReleases());
  sourcePanels.custom.addEventListener("submit", (event) => {
    event.preventDefault();
    selectGitHub();
  });
  localFolder.addEventListener("change", () => {
    const files = [...localFolder.files];
    localFolder.value = "";
    if (files.length) selectSource((signal) => window.ExplorerSources.localSource(files, signal), "local folder");
  });
  sourceTrigger.addEventListener("click", () => {
    if (picker.hidden) {
      showPicker(true);
      (sourceOptions.find((option) => option.checked) || sourceOptions[0]).focus();
    } else {
      if (loading) {
        loading.abort();
        sourceFeedback("");
        if (releases.disabled && !sourcePanels.opentravel.hidden) retryReleases.hidden = false;
      }
      showPicker(false);
      render();
    }
    window.scrollTo(0, 0);
  });

  document.querySelector(".skip-link").addEventListener("click", (event) => {
    event.preventDefault();
    pageMain.focus();
  });
  window.addEventListener("hashchange", () => {
    render();
    if (!main.hidden) pageMain.focus();
    window.scrollTo(0, 0);
  });

  const params = new URLSearchParams(location.search);
  const [navigation] = performance.getEntriesByType("navigation");
  if (navigation?.type === "reload") {
    selectMode();
    githubUrl.value = "";
    updateSourceAddress({ hash: "" });
  } else if (window.OTM_DATA) {
    selectMode("local");
    applySource(window.OTM_DATA);
    snapshotLabel.textContent = "Local snapshot";
    showPicker(false);
    render();
  } else if (params.has("release")) {
    selectMode("opentravel", params.get("release"));
  } else if (params.has("source")) {
    selectMode("custom");
    githubUrl.value = params.get("source");
    selectGitHub(true);
  }
})();
