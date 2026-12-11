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

function relatedKey(page, params) {
  const query = new URLSearchParams(params);
  query.sort();
  return page + (query.size ? "?" + query : "") + query.toString();
}

export function createCatalog(data, model) {
  const parents = new Map();
  const folderByNamespace = new Map();
  const namespaceByFolder = new Map();
  const librariesByNamespace = new Map();
  const relatedViews = new Map();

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

  function folderHref(folder) {
    return folder ? routeHref(explorePage, { baseNamespace: namespaceByFolder.get(folder) }) : routeHref(explorePage);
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

  return {
    data, model, parents, namespaceByFolder, librariesByNamespace, relatedViews,
    folderHref, matchingLibrary, matchingEntity, matchingFolder, localHref, folderTrail,
  };
}

export {
  explorePage, libraryTabs, entityTabs, schemaTabs, relatedTabs, byName, titleCase, fileTail,
  filenameKey, namespaceKey, routeHref, libraryHref, versionsHref, entityHref, readRoute, relatedKey,
};

export function resolveView(catalog, { page, params }) {
  if (page === explorePage || page === "index.html") {
    const folder = catalog.matchingFolder(params);
    const library = params.has("filename") ? catalog.matchingLibrary(params) : null;
    if (folder !== undefined && (!params.has("filename") || library)) return { kind: "catalog", folder, library };
  } else if (libraryTabs.has(page)) {
    const library = catalog.matchingLibrary(params);
    if (library) return { kind: "library", page, folder: library.folder, library,
      title: library.name + " · " + ((library.schema ? schemaTabs : libraryTabs).get(page) || "Model") };
  } else if (entityTabs.has(page)) {
    const entity = catalog.matchingEntity(params);
    if (entity) return { kind: "entity", page, folder: entity.library.folder, entity, title: entity.name + " · " + entityTabs.get(page) };
    const namespace = params.get("namespace");
    const name = params.get("localName");
    if (namespace && name) {
      const libraries = (catalog.librariesByNamespace.get(namespaceKey(namespace)) || [])
        .filter((library) => namespaceKey(library.namespace || "") === namespaceKey(namespace));
      const label = params.get("label") || name;
      return { kind: "unresolved", folder: libraries[0]?.folder || "", namespace, name, libraries,
        page, params, label, title: label + " · " + entityTabs.get(page) };
    }
  } else if (relatedTabs.has(page)) {
    const record = catalog.relatedViews.get(relatedKey(page, params));
    if (record) return { kind: "related", page, folder: catalog.matchingFolder(params) || "", record,
      title: record.title || params.get("filename") || relatedTabs.get(page) };
  }
  return { kind: "missing", folder: "" };
}
