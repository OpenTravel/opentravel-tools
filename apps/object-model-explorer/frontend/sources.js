const namespaceRoot = "http://www.opentravel.org/";
const xmlSchema = "http://www.w3.org/2001/XMLSchema";
const versionedName = /_(\d+)_(\d+)_(\d+)(?:_Trim)?$/i;

function formatFor(path) {
  if (/\.otm$/i.test(path)) return "otm";
  if (/\.xsd$/i.test(path)) return "xsd";
  if (/\.schema\.json$/i.test(path)) return "json";
  return null;
}

function childText(element, tag) {
  return [...element.children].find((child) => child.localName === tag)?.textContent.trim() || "";
}

function firstText(...values) {
  return values.find((value) => typeof value === "string" && value.trim()) || "";
}

function recordFor(path, xml) {
  const format = formatFor(path);
  const filename = path.split("/").at(-1);
  const stem = filename.replace(/\.(?:otm|xsd|schema\.json)$/i, "");
  const version = stem.match(versionedName)?.slice(1).join(".") || "";
  const baseNamespace = namespaceRoot + path.split("/").slice(0, -1).join("/");
  const record = { path, filename, name: stem.replace(versionedName, ""), format, baseNamespace, version, xml };
  if (format === "json") {
    const schema = JSON.parse(xml);
    if (!schema || typeof schema !== "object" || Array.isArray(schema)) throw Error("Expected a JSON Schema.");
    const library = schema["x-otm-library"];
    return {
      ...record, schema, name: firstText(library?.LibraryName, schema.title, record.name),
      version: firstText(library?.LibraryVersion, version), namespace: firstText(schema.$id, schema.id),
    };
  }

  const root = new DOMParser().parseFromString(xml, "application/xml").documentElement;
  if (format === "xsd" && root.localName === "schema" && root.namespaceURI === xmlSchema) {
    return { ...record, schema: root, namespace: root.getAttribute("targetNamespace") || "" };
  }
  if (format === "otm" && root.localName === "Library") {
    return {
      ...record, name: childText(root, "Name") || record.name,
      namespace: childText(root, "Namespace"), status: childText(root, "Status"),
    };
  }
  throw Error("Expected a valid " + format.toUpperCase() + " document.");
}

async function buildSource(entries, read, signal) {
  if (!entries.length) throw Error("No .otm, .xsd, or .schema.json files were found in this source.");
  // Keep concurrent reads bounded for large model folders and GitHub releases.
  const libraries = [];
  const skipped = [];
  for (let offset = 0; offset < entries.length; offset += 10) {
    const batch = await Promise.all(entries.slice(offset, offset + 10).map(async (entry) => {
      signal.throwIfAborted();
      const text = await read(entry);
      signal.throwIfAborted();
      try {
        if (text !== null) return recordFor(entry.path, text);
      } catch {
        // A malformed document should stay visible in the skipped-file report.
      }
      skipped.push(entry.path);
      return null;
    }));
    libraries.push(...batch.filter(Boolean));
  }
  if (!libraries.length) throw Error("None of the " + entries.length + " model files could be read.");
  libraries.sort((left, right) => left.path.localeCompare(right.path, "en"));
  const folders = new Set();
  for (const library of libraries) {
    let parent = library.path;
    while (parent.includes("/")) {
      parent = parent.slice(0, parent.lastIndexOf("/"));
      folders.add(parent);
    }
  }
  return { libraries, folders: [...folders], skipped: skipped.sort() };
}

function localSource(files, signal) {
  const entries = Array.from(files, (file) => ({
    file, path: file.webkitRelativePath.split("/").slice(1).join("/") || file.name,
  })).filter(({ path }) => formatFor(path));
  return buildSource(entries, async ({ file }) => {
    try {
      return await file.text();
    } catch {
      signal.throwIfAborted();
      return null;
    }
  }, signal);
}

function parseGitHubUrl(address) {
  let url;
  try { url = new URL(address); } catch { /* report the accepted URL below */ }
  if (url?.origin !== "https://github.com" || url.username || url.password) {
    throw Error("Enter a public github.com URL for a repository, folder, or model file.");
  }
  const [owner, repo, kind, ...segments] = url.pathname.split("/").filter(Boolean).map(decodeURIComponent);
  if (!/^[\w-]+$/.test(owner || "") || !/^[\w.-]+$/.test(repo || "") ||
      ![undefined, "tree", "blob"].includes(kind) || (kind && !segments.length)) {
    throw Error("Enter a public github.com URL for a repository, folder, or model file.");
  }
  return { owner, repo: repo.replace(/\.git$/, ""), kind, segments };
}

const urlPath = (parts) => parts.map(encodeURIComponent).join("/");

async function get(address, signal, allowMissing = false) {
  const response = await fetch(address, { signal, credentials: "omit" });
  if (response.status === 404 && allowMissing) return null;
  if (response.status === 429 || (response.status === 403 && response.headers.get("x-ratelimit-remaining") === "0")) {
    throw Error("GitHub’s public API rate limit was reached. Try later or open a downloaded folder.");
  }
  if (!response.ok) throw Error("GitHub returned HTTP " + response.status + " for " + new URL(address).pathname + ".");
  return response;
}

async function githubJson(api, suffix, signal) {
  return (await get(api + suffix, signal)).json();
}

async function resolveGitHub(address, signal) {
  const { owner, repo, kind, segments } = parseGitHubUrl(address);
  const repository = urlPath([owner, repo]);
  const api = "https://api.github.com/repos/" + repository;
  const raw = "https://raw.githubusercontent.com/" + repository;
  const refParts = kind ? segments : [(await githubJson(api, "", signal)).default_branch];

  let commit;
  let relative;
  for (let length = 1; length <= refParts.length; length++) {
    const ref = refParts.slice(0, length).join("/");
    const response = await get(api + "/commits/" + encodeURIComponent(ref), signal, true);
    if (response) {
      commit = await response.json();
      relative = refParts.slice(length);
      break;
    }
  }
  if (!commit) throw Error("The GitHub branch, tag, or commit could not be found.");

  let tree = commit.commit.tree.sha;
  if (kind !== "blob") {
    for (const name of relative) {
      const listing = await githubJson(api, "/git/trees/" + tree, signal);
      const folder = listing.tree.find((entry) => entry.path === name && entry.type === "tree");
      if (!folder) throw Error("The selected folder was not found in the GitHub revision.");
      tree = folder.sha;
    }
  }
  return { api, raw, kind, relative, revision: commit.sha, tree };
}

async function readGitHubSource({ api, raw, kind, relative, revision, tree }, signal) {
  const read = async ({ path }) => {
    const filePath = kind === "blob" ? relative : [...relative, ...path.split("/")];
    const response = await get(raw + "/" + urlPath([revision, ...filePath]), signal, true);
    if (!response) return null;
    try {
      return await response.text();
    } catch {
      signal.throwIfAborted();
      return null;
    }
  };

  let entries;
  if (kind === "blob") {
    const path = relative.at(-1) || "";
    entries = formatFor(path) ? [{ path }] : [];
  } else {
    const listing = await githubJson(api, "/git/trees/" + tree + "?recursive=1", signal);
    if (listing.truncated) throw Error("This GitHub tree is too large to list. Select a subfolder or open a downloaded folder.");
    entries = listing.tree.filter(({ path, type, mode }) => type === "blob" && mode !== "120000" && formatFor(path));
  }

  const data = await buildSource(entries, read, signal);
  return { ...data, revision };
}

async function githubSource(address, signal) {
  return readGitHubSource(await resolveGitHub(address, signal), signal);
}

async function releaseSubfolders(source, signal) {
  const listing = await githubJson(source.api, "/git/trees/" + source.tree, signal);
  if (listing.truncated) throw Error("GitHub could not list all OpenTravel release folders.");
  return listing.tree.filter(({ type }) => type === "tree").map(({ path, sha }) => ({
    ...source, name: path, relative: [...source.relative, path], tree: sha,
  }));
}

async function openTravelReleases(address, signal) {
  const source = await resolveGitHub(address, signal);
  if (source.kind === "blob") throw Error("The OpenTravel source must point to a GitHub folder.");
  const families = await releaseSubfolders(source, signal);
  return Promise.all(["2.0", "1.0"].map(async (version) => {
    const family = families.find(({ name }) => name === `OTA${version}`);
    if (!family) throw Error(`GitHub could not find the OTA ${version} folder.`);
    const folders = await releaseSubfolders(family, signal);
    const root = folders.find(({ name }) => name === "releases");
    if (!root) throw Error(`GitHub could not find the OTA ${version} release folder.`);
    const releases = await releaseSubfolders(root, signal);
    return {
      version,
      releases: releases.map((release) => ({
        name: release.name,
        load: (loadSignal) => readGitHubSource(release, loadSignal),
      })),
    };
  }));
}

export { localSource, githubSource, openTravelReleases };
