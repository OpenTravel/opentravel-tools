import { useState } from "react";
import { api } from "./api.js";
import { Check, Dialog, Field } from "./components.jsx";
import { kindLabel, lines, pathLabel, serialize, xmlSelection } from "./model.js";

const starterKinds = [
  "CoreObject", "BusinessObject", "ChoiceObject", "Simple", "Enumeration_Closed",
  "Enumeration_Open", "ValueWithAttrs", "Resource",
];
const editableFields = {
  Element: ["type", "repeat", "mandatory"], Attribute: ["type", "referenceRepeat", "mandatory"],
  Indicator: ["publishAsElement", "mandatory"], Simple: ["type", "maxLength", "minLength", "pattern"],
  Value: ["literal", "label"], CoreObject: ["notExtendable"], BusinessObject: ["abstract"],
  Resource: ["basePath", "businessObjectRef", "abstract"],
};
const facetChildren = ["Element", "Attribute", "Indicator"];
const childKinds = {
  Summary: facetChildren, Detail: facetChildren, ID: facetChildren, Shared: facetChildren,
  Choice: facetChildren, Query: facetChildren, Custom: facetChildren, ContextualFacet: facetChildren,
  ExtensionPointFacet: facetChildren, ValueWithAttrs: ["Attribute", "Indicator"],
  Enumeration_Closed: ["Value"], Enumeration_Open: ["Value"], Aliases: ["Alias"],
};

function NewObject({ selection, saveXml, onClose }) {
  const [draft, setDraft] = useState(null);
  async function submit(values) {
    const xml = draft === null ? (await api("template", { query: {
      library: selection.library.path, name: values.get("name").trim(), kind: values.get("kind"),
    } })).xml : values.get("xml");
    try {
      await saveXml(xml, null);
    } catch (error) {
      setDraft(xml);
      throw error;
    }
  }
  return (
    <Dialog title="New object" submitLabel="Create object" onSubmit={submit} onClose={onClose}>
      {draft === null ? (
        <>
          <Field label="Name"><input name="name" placeholder="ObjectName" required /></Field>
          <Field label="Kind">
            <select name="kind">
              {starterKinds.map((kind) => <option key={kind} value={kind}>{kindLabel(kind)}</option>)}
            </select>
          </Field>
        </>
      ) : <Field label="OTM member XML">
        <textarea name="xml" className="xml-editor" defaultValue={draft} spellCheck={false} required />
      </Field>}
    </Dialog>
  );
}

function EditFields({ xml, path, saveXml, onClose }) {
  const { node } = xmlSelection(xml, path);
  const attributes = Array.from(new Set([...node.getAttributeNames(), ...(editableFields[node.localName] || [])]))
    .filter((name) => name !== "xmlns" && !name.startsWith("xmlns:"));
  async function submit(values) {
    const { document, node } = xmlSelection(xml, path);
    for (const name of attributes) {
      const value = values.get(name);
      if (value || node.hasAttribute(name)) node.setAttribute(name, value);
    }
    await saveXml(serialize(document));
  }
  return (
    <Dialog title={"Edit " + (node.getAttribute("name") || kindLabel(node.localName))}
      onClose={onClose} onSubmit={attributes.length ? submit : undefined} submitLabel="Validate and save">
      {attributes.length ? attributes.map((name) => (
        <Field key={name} label={kindLabel(name)}><input name={name} defaultValue={node.getAttribute(name) || ""} /></Field>
      )) : <p>Select an editable property or open Source XML.</p>}
    </Dialog>
  );
}

function AddChild({ selection, path, saveXml, onClose }) {
  const xml = selection.item.xml;
  const { node } = xmlSelection(xml, path);
  const choices = childKinds[node.localName] || [];
  const [kind, setKind] = useState(choices[0] || "");
  const isTyped = ["Element", "Attribute"].includes(kind);
  const supportsRequired = facetChildren.includes(kind);
  const schemaPrefix = selection.details.imports.find((entry) => entry.namespace === "http://www.w3.org/2001/XMLSchema")?.prefix;
  async function submit(values) {
    const { document, node } = xmlSelection(xml, path);
    const child = document.createElementNS(node.namespaceURI, node.prefix ? node.prefix + ":" + kind : kind);
    child.setAttribute(kind === "Value" ? "literal" : "name", values.get("name").trim());
    if (kind === "Value") child.setAttribute("label", "");
    if (isTyped) child.setAttribute("type", values.get("type").trim());
    if (supportsRequired && values.has("required")) child.setAttribute("mandatory", "true");
    const rank = { Attribute: 1, Indicator: 2, Element: 3 };
    const next = Array.from(node.children).find((entry) => rank[entry.localName] > rank[kind]);
    node.insertBefore(child, next || null);
    await saveXml(serialize(document));
  }
  return (
    <Dialog title={"Add a child to " + (node.getAttribute("name") || kindLabel(node.localName))}
      onClose={onClose} onSubmit={choices.length ? submit : undefined} submitLabel="Validate and add">
      {choices.length ? (
        <>
          <Field label="Kind">
            <select value={kind} onChange={(event) => setKind(event.target.value)}>
              {choices.map((kind) => <option key={kind} value={kind}>{kindLabel(kind)}</option>)}
            </select>
          </Field>
          <Field label="Name or literal"><input name="name" required /></Field>
          {isTyped && <Field label="Assigned type"><input name="type" defaultValue={(schemaPrefix || "xsd") + ":string"} required /></Field>}
          {supportsRequired && <Check name="required">Required</Check>}
        </>
      ) : <p>Select a facet, enumeration or alias list to add a child.</p>}
    </Dialog>
  );
}

function TypeLookup({ selection, catalog, type, onSelect, onClose }) {
  const colon = type.indexOf(":");
  const own = selection.library.namespace;
  const namespace = colon === -1 ? own : selection.details.imports.find((entry) =>
    entry.prefix === type.slice(0, colon))?.namespace || own;
  const name = type.slice(colon + 1);
  const matches = catalog.filter((library) => library.namespace === namespace).flatMap((library) =>
    library.members.filter((entity) => entity.name === name).map((entity) => ({ library, entity })));
  return (
    <Dialog title={type} onClose={onClose}>
      {matches.length ? (
        <div className="actions">
          {matches.map(({ library, entity }) => (
            <button type="button" key={library.path + entity.kind} onClick={() => {
              onClose();
              onSelect(library.path, entity);
            }}>{library.name} {library.version} · {kindLabel(entity.kind)}</button>
          ))}
        </div>
      ) : <p>This type has no member in the local library index.</p>}
    </Dialog>
  );
}

function NoteForm({ selection, node, onClose, onMessage }) {
  async function submit(values) {
    const examples = values.get("examples").trim();
    await api("note", { body: {
      library: selection.library.path,
      entity: selection.entity.name,
      title: values.get("title").trim(),
      use_case: values.get("use-case").trim(),
      links: lines(values.get("links")),
      examples: examples ? JSON.parse(examples) : [],
    } });
    onMessage("Release note saved.");
  }
  return (
    <Dialog title="Add a release note" submitLabel="Save release note" onSubmit={submit} onClose={onClose}>
      <Field label="Change title"><input name="title" required /></Field>
      <Field label="Use case"><textarea name="use-case" rows={4} required /></Field>
      <Field label="Issue or use-case links"><textarea name="links" rows={3} defaultValue={node.references.join("\n")} required /></Field>
      <Field label="Examples as JSON (optional)">
        <textarea name="examples" className="mono" rows={4} placeholder={'[{"name":"example","value":{"Field":"Value"}}]'} />
      </Field>
    </Dialog>
  );
}

export function ObjectDialogs({ dialog, selection, path, node, catalog, saveXml, onSelect, onDelete, onMessage, onClose }) {
  const { kind, value } = dialog;
  const xml = selection.item?.xml;
  switch (kind) {
    case "new-object": return <NewObject {...{ selection, saveXml, onClose }} />;
    case "edit-fields": return <EditFields {...{ xml, path, saveXml, onClose }} />;
    case "add-child": return <AddChild {...{ selection, path, saveXml, onClose }} />;
    case "type": return <TypeLookup {...{ selection, catalog, onSelect, onClose }} type={value} />;
    case "release-note": return <NoteForm {...{ selection, node, onClose, onMessage }} />;
    case "delete-object": return (
      <Dialog title="Delete this object from the draft?" onClose={onClose} onSubmit={onDelete} submitLabel="Delete object">
        <p>Review references in Where used before deleting {selection.entity.name}.</p>
      </Dialog>
    );
    case "remove-child": return (
      <Dialog title="Remove the selected child?" onClose={onClose} submitLabel="Remove child" onSubmit={async () => {
        const { document, node } = xmlSelection(xml, path);
        node.remove();
        await saveXml(serialize(document));
      }}>
        <p>Remove {pathLabel(path)} from this draft.</p>
      </Dialog>
    );
    default: return null;
  }
}
