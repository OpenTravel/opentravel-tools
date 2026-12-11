export const memberId = ({ kind, name }) => kind + ":" + name;
export const libraryFamily = (library) => library.path.replace(/_\d+_\d+_\d+\.otm$/, "");
export const libraryGroup = (library) => library.path.split("/").slice(0, -1);
export const kindLabel = (kind) => kind.replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2");
export const pathLabel = (path) => path.map(([kind, name]) => name || kindLabel(kind)).join(" / ");
export const pathKey = (path) => JSON.stringify(path);
export const lines = (value) => value.split("\n").map((line) => line.trim()).filter(Boolean);

export function flatten(root, path = []) {
  return root.children.flatMap((node) => {
    const next = [...path, node.key];
    return [{ node, path: next }, ...flatten(node, next)];
  });
}

export function cardinality(node) {
  if (!["Element", "Attribute", "Indicator"].includes(node.kind)) return "—";
  const { mandatory, repeat } = node.attributes;
  const minimum = ["true", "1"].includes(mandatory) ? 1 : 0;
  const maximum = repeat === "*" || Number(repeat) > 1 ? repeat : 1;
  return minimum + "…" + maximum;
}

export function xmlDocument(xml) {
  const document = new DOMParser().parseFromString(xml, "application/xml");
  if (document.querySelector("parsererror")) throw new Error("The XML is malformed.");
  return document;
}

export function xmlSelection(xml, path) {
  const document = xmlDocument(xml);
  let node = document.documentElement;
  const nameAttributes = ["name", "literal", "id", "context", "prefix"];
  for (const [kind, name, index] of path) {
    const matches = Array.from(node.children).filter((child) =>
      child.localName === kind &&
      (nameAttributes.map((key) => child.getAttribute(key)).find((value) => value !== null) ?? "") === name);
    node = matches[index];
    if (!node) throw new Error("Select a model field to edit.");
  }
  return { document, node };
}

export function serialize(document) {
  return new XMLSerializer().serializeToString(document);
}
