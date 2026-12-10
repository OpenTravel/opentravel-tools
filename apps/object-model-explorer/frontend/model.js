(function (global) {
  'use strict';

  const xsdNamespace = 'http://www.w3.org/2001/XMLSchema';
  const builtInNamespace = 'http://www.opentravel.org/OTM/Common/v0';
  const builtInTypes = new Set([
    'Empty', 'String_EnumExtension', 'UTCDateTime', 'UTCDate', 'UTCTime',
    'LocalDateTime', 'LocalDate', 'LocalTime', 'ExtensionPoint', 'ExtensionPoint_Detail',
    'ExtensionPoint_Custom', 'ExtensionPoint_Query', 'ExtensionPoint_Update', 'ExtensionPoint_Choice'
  ]);
  const contextualTags = new Set(['Custom', 'Query', 'Update', 'Choice']);
  const facetNames = new Map([
    ['ID', 'ID'], ['Simple', 'Simple'], ['Summary', 'Summary'], ['Detail', 'Detail'],
    ['Shared', 'Shared'], ['Request', 'RQ'], ['Response', 'RS'], ['Notification', 'Notif']
  ]);
  const facetOwners = new Set(['BusinessObject', 'CoreObject', 'ChoiceObject', 'Operation']);
  const dictionaryTypes = new Map([
    ['Business Object', 'BusinessObject'], ['Choice Object', 'ChoiceObject'], ['Closed Enumeration', 'Enumeration_Closed'],
    ['Contextual Facet', 'ContextualFacet'], ['Core Object', 'CoreObject'], ['Extension Point Facet', 'ExtensionPointFacet'],
    ['Open Enumeration', 'Enumeration_Open'], ['REST Resource', 'Resource'], ['Simple', 'Simple'],
    ['SOAP Operation', 'Operation'], ['Value With Attributes', 'ValueWithAttrs']
  ]);
  const referenceFields = new Map([
    ['Extension', ['extends']], ['Element', ['type']], ['Attribute', ['type']],
    ['Simple', ['type']], ['ValueWithAttrs', ['type']], ['ContextualFacet', ['facetOwner']],
    ['Resource', ['businessObjectRef']], ['ResourceParentRef', ['parent']], ['ParamGroup', ['facetName']],
    ['ActionFacet', ['basePayload', 'referenceFacet']], ['ActionRequest', ['payloadType']],
    ['ActionResponse', ['payloadType']]
  ]);

  function children(element) {
    return Array.from(element?.children || []);
  }

  function textOf(element, tag) {
    return children(element).find(child => child.localName === tag)?.textContent.trim() || '';
  }

  function append(map, key, value) {
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(value);
  }

  function filename(path) {
    return path.split('/').pop();
  }

  function splitName(value) {
    const separator = value.indexOf(':');
    return separator === -1 ? ['', value] : [value.slice(0, separator), value.slice(separator + 1)];
  }

  function facetLabel(type, label) {
    return type === 'Query' || type === 'Update' ? `${type}_${label}` : label;
  }

  function dictionaryEntityUrl(address) {
    try {
      const url = new URL(address, 'https://www.opentravelmodel.net');
      if (/^https?:$/.test(url.protocol) && /^(www\.)?opentravelmodel\.net$/.test(url.hostname)
          && /^\/console\/entityDictionary\.html?$/.test(url.pathname)) return url;
    } catch {
      return null;
    }
    return null;
  }

  function routeNamespaceKey(namespace) {
    const match = /^https?:\/\/([^/]+)(.*)$/i.exec(namespace || '');
    return match ? match[1].toLowerCase() + match[2].replace(/\/$/, '') : namespace || '';
  }

  function buildModel(data) {
    const parser = new DOMParser();
    const libraryByPath = new Map();
    const libraryByKey = new Map();
    const librariesByFolder = new Map();
    const librariesByNamespace = new Map();
    const librariesByRouteNamespace = new Map();
    const versionGroups = new Map();
    const folders = new Set(data.folders || []);
    const order = new Intl.Collator('en', {numeric: true});

    const libraries = (data.libraries || []).map(record => {
      const document = record.schema ? null : parser.parseFromString(record.xml, 'application/xml');
      const root = document?.documentElement?.localName === 'Library' ? document.documentElement : null;
      const folder = record.path.split('/').slice(0, -1).join('/');
      const library = {
        ...record, document, root, folder,
        namespace: textOf(root, 'Namespace') || record.namespace || '',
        prefix: textOf(root, 'Prefix'), name: record.name || textOf(root, 'Name') || record.filename,
        views: data.views?.[record.path] || {}, entityViews: data.entityViews?.[record.path] || {},
        entities: [], entityByName: new Map(),
        imports: new Map(), includes: [], symbols: new Map(), findings: []
      };
      library.key = JSON.stringify([library.baseNamespace || folder, library.filename, library.version]);
      const filenameFamily = filename(library.path).replace(/_\d+_\d+_\d+(?=(?:_Trim)?\.)/i, '');
      library.versionKey = JSON.stringify([library.baseNamespace || folder, filenameFamily]);
      libraryByPath.set(library.path, library);
      libraryByKey.set(library.key, library);
      append(librariesByFolder, folder, library);
      append(librariesByNamespace, library.namespace, library);
      append(librariesByRouteNamespace, routeNamespaceKey(library.namespace), library);
      append(versionGroups, library.versionKey, library);
      folders.add(folder);
      if (!root && !record.schema) {
        library.findings.push({severity: 'error', source: library.path, message: 'The local file could not be parsed as an OTM Library.'});
      }
      return library;
    });
    for (const versions of versionGroups.values()) {
      versions.sort((a, b) => order.compare(b.version, a.version));
    }

    function libraryByHint(source, namespace, hint) {
      let path;
      try {
        const base = 'file:///' + (source.folder ? source.folder.split('/').map(encodeURIComponent).join('/') + '/' : '');
        path = decodeURIComponent(new URL(hint.replaceAll('\\', '/'), base).pathname).replace(/^\//, '');
      } catch {
        return null;
      }
      const candidates = librariesByNamespace.get(namespace) || [];
      const exact = candidates.find(candidate => candidate.path === path);
      if (exact) return exact;
      const matchingName = candidates.filter(candidate => filename(candidate.path) === filename(path));
      return matchingName.length === 1 ? matchingName[0] : null;
    }

    for (const library of libraries) {
      for (const element of children(library.root)) {
        if (element.localName === 'Import') {
          const prefix = element.getAttribute('prefix');
          const namespace = element.getAttribute('namespace');
          const fileHints = (element.getAttribute('fileHints') || '').trim().split(/\s+/).filter(Boolean);
          const targets = fileHints.map(hint => libraryByHint(library, namespace, hint)).filter(Boolean);
          library.imports.set(prefix, {prefix, namespace, fileHints, libraries: [...new Set(targets)], element});
        } else if (element.localName === 'Includes') {
          const hint = element.textContent.trim();
          library.includes.push({hint, library: libraryByHint(library, library.namespace, hint), element});
        }
      }
    }

    const entitiesByElement = new WeakMap();
    const contextualFacets = [];
    const extensionPointFacets = [];

    function addEntity(library, element, name, displayName, parent = null, hidden = false) {
      const type = element.localName;
      const entity = {
        id: JSON.stringify([library.path, name]), name, displayName, type, library, element, parent, hidden,
        description: textOf(children(element).find(child => child.localName === 'Documentation'), 'Description'),
        facets: [], findings: []
      };
      const previous = library.entityByName.get(name);
      if (previous) {
        const finding = {severity: 'warning', source: name, message: 'Multiple local model declarations share this entity name.'};
        library.findings.push(finding);
        previous.findings.push(finding);
        entity.findings.push(finding);
        entity.id = JSON.stringify([library.path, name, library.entities.length]);
      } else {
        library.entityByName.set(name, entity);
      }
      append(library.symbols, name, entity);
      entitiesByElement.set(element, entity);
      if (!hidden) library.entities.push(entity);
      if (parent) parent.facets.push(entity);

      const aliases = textOf(element, 'Aliases').split(/\s+/).filter(Boolean);
      entity.aliases = aliases;
      for (const alias of aliases) append(library.symbols, alias, entity);

      for (const child of children(element)) {
        const tag = child.localName;
        if (type === 'Service' && tag === 'Operation') {
          const label = child.getAttribute('Name') || child.getAttribute('name');
          if (label) addEntity(library, child, `${name}_${label}`, label, entity);
        } else if (facetOwners.has(type) && facetNames.has(tag)) {
          const facet = addEntity(library, child, `${name}_${facetNames.get(tag)}`, tag, entity, true);
          if (type === 'CoreObject') append(library.symbols, `${facet.name}_List`, facet);
        } else if (facetOwners.has(type) && contextualTags.has(tag)) {
          const label = child.getAttribute('label')?.trim() || child.getAttribute('context')?.trim();
          if (label) addEntity(library, child, `${name}_${facetLabel(tag, label)}`, label, entity);
        } else if (type === 'Resource' && tag === 'ActionFacet') {
          const label = child.getAttribute('label')?.trim();
          if (label) addEntity(library, child, `${name}_${label}`, label, entity, true);
        } else if (type === 'CoreObject' && tag === 'Roles') {
          addEntity(library, child, `Enum_${name}Role`, 'Roles', entity, true);
        }
      }
      return entity;
    }

    for (const library of libraries) {
      for (const element of children(library.root)) {
        const name = element.getAttribute('name')?.trim();
        if (!name && element.localName === 'ExtensionPointFacet') extensionPointFacets.push({library, element});
        if (!name) continue;
        if (element.localName === 'ContextualFacet') {
          contextualFacets.push({library, element, name});
        } else {
          addEntity(library, element, name, name);
        }
      }
    }

    const routeAliases = new Map();
    const isContextualFacet = entity => entity.type === 'ContextualFacet' || contextualTags.has(entity.type);

    function entityCandidates(name, namespace, {label, type} = {}) {
      if (!name || !namespace) return [];
      const libraries = librariesByNamespace.get(namespace) || librariesByRouteNamespace.get(routeNamespaceKey(namespace)) || [];
      const expectedType = dictionaryTypes.get(type);
      const matchesType = entity => entity && (!expectedType || entity.type === expectedType
        || (expectedType === 'ContextualFacet' && isContextualFacet(entity)));
      const exact = libraries.map(library => library.entityByName.get(name)).filter(matchesType);
      if (exact.length) return exact;
      const aliases = new Set();
      for (const library of libraries) {
        for (const entity of routeAliases.get(library).get(name) || []) {
          if (matchesType(entity)) aliases.add(entity);
        }
        // A published-only contextual facet still exposes its full repository identity in the dictionary.
        for (const entity of library.entities) {
          if (entity.publishedOnly && isContextualFacet(entity) && entity.name.endsWith(`_${name}`) && matchesType(entity)) {
            aliases.add(entity);
          }
        }
      }
      const matches = [...aliases];
      if (label && label !== name) {
        // Some field-type links combine the rendered owner name with a short contextual-facet name.
        const labelled = matches.filter(entity => entity.name === label || entity.name === `${label}_${name}`);
        if (labelled.length) return labelled;
      }
      return matches;
    }

    function resolveEntity(name, namespace, context, options) {
      const matches = entityCandidates(name, namespace, options);
      if (matches.length <= 1) return matches[0] || null;
      const contextLibrary = context?.library || context;
      const local = matches.filter(entity => entity.library === contextLibrary);
      if (local.length === 1) return local[0];
      if (contextLibrary) {
        const hinted = new Set(includesByLibrary.get(contextLibrary) || []);
        for (const imported of contextLibrary.imports.values()) {
          if (routeNamespaceKey(imported.namespace) === routeNamespaceKey(namespace)) {
            for (const explicit of imported.libraries) hinted.add(explicit);
          }
        }
        const qualified = matches.filter(entity => hinted.has(entity.library));
        if (qualified.length === 1) return qualified[0];
      }
      const captured = matches.filter(entity => entity.library.entityViews[name]?.['entityDictionary.html']?.tables?.length);
      return captured.length === 1 ? captured[0] : null;
    }

    function includedLibraries(library) {
      const visited = new Set([library]);
      const queue = [library];
      for (const source of queue) {
        for (const {library: target} of source.includes) {
          if (target && !visited.has(target)) {
            visited.add(target);
            queue.push(target);
          }
        }
      }
      return queue.slice(1);
    }

    const includesByLibrary = new Map(libraries.map(library => [library, includedLibraries(library)]));

    function symbolFrom(candidates, name, match) {
      const matches = new Set();
      for (const library of candidates) {
        for (const entity of library.symbols.get(name) || []) {
          if (match(entity)) matches.add(entity);
        }
      }
      return matches.size === 1 ? {target: matches.values().next().value, status: 'resolved'}
        : matches.size > 1 ? {target: null, status: 'ambiguous'} : null;
    }

    function lookup(library, value, element, match = () => true) {
      const [prefix, name] = splitName(value);
      const isLocal = !prefix || prefix === library.prefix;
      const imported = isLocal ? null : library.imports.get(prefix);
      const namespace = isLocal ? library.namespace
        : imported?.namespace || element?.lookupNamespaceURI(prefix) || (prefix === 'xsd' ? xsdNamespace : null);
      if (namespace === null) return {target: null, status: 'unknown-prefix'};
      if (namespace === xsdNamespace) return {target: null, status: 'built-in'};

      let result;
      if (isLocal) {
        result = symbolFrom([library], name, match) || symbolFrom(includesByLibrary.get(library), name, match);
      }
      if (!result) {
        const candidates = imported?.fileHints.length ? imported.libraries.flatMap(target => [target, ...includesByLibrary.get(target)])
          : (librariesByNamespace.get(namespace) || []);
        result = symbolFrom(candidates, name, match);
      }
      if (result) return result;
      if (namespace === builtInNamespace && builtInTypes.has(name)) return {target: null, status: 'built-in'};
      return {target: null, status: librariesByNamespace.has(namespace) ? 'unresolved' : 'external'};
    }

    function contextualOwner(entity) {
      return entity.type === 'BusinessObject' || entity.type === 'ChoiceObject'
        || entity.type === 'ContextualFacet' || contextualTags.has(entity.type);
    }

    // Standalone contextual facets may extend a facet defined later or in another library.
    while (contextualFacets.length) {
      const pending = contextualFacets.splice(0);
      for (const facet of pending) {
        const owner = facet.element.getAttribute('facetOwner')?.trim() || '';
        const {target} = lookup(facet.library, owner, facet.element, contextualOwner);
        if (target) {
          const type = facet.element.getAttribute('type');
          const label = target.type === 'ContextualFacet' || contextualTags.has(target.type) ? facet.name : facetLabel(type, facet.name);
          addEntity(facet.library, facet.element, `${target.name}_${label}`, facet.name, target);
        } else {
          contextualFacets.push(facet);
        }
      }
      if (contextualFacets.length === pending.length) break;
    }
    for (const {library, element, name} of contextualFacets) {
      const [, owner] = splitName(element.getAttribute('facetOwner') || 'UNKNOWN');
      addEntity(library, element, `${owner}_${facetLabel(element.getAttribute('type'), name)}`, name);
    }

    for (const {library, element} of extensionPointFacets) {
      const extension = children(element).find(child => child.localName === 'Extension');
      const baseName = extension?.getAttribute('extends')?.trim();
      if (!baseName) continue;
      const base = lookup(library, baseName, extension).target;
      const name = `ExtensionPoint_${base?.name || baseName}`;
      addEntity(library, element, name, name);
    }

    for (const library of libraries) {
      for (const rows of library.views['libraryDictionary.html']?.tables || []) {
        for (const [nameCell, typeCell, descriptionCell] of rows) {
          const type = dictionaryTypes.get(typeCell?.[0]);
          if (!type) continue;
          for (const [label, address] of nameCell?.[1] || []) {
            const url = dictionaryEntityUrl(address);
            const name = url?.searchParams.get('localName');
            if (!name || url.searchParams.get('namespace') !== library.namespace || library.entityByName.has(name)) continue;
            const alias = symbolFrom([library], name, entity => entity.type === type)?.target || null;
            const entity = {
              id: JSON.stringify([library.path, name]), name, displayName: label, type, library,
              element: alias?.element || null, aliasOf: alias, publishedOnly: !alias,
              parent: alias?.parent || null, facets: alias?.facets || [], findings: alias?.findings || [],
              description: descriptionCell?.[0] || alias?.description || ''
            };
            // Published-only entries stay outside the XML symbol table and dependency graph.
            library.entityByName.set(name, entity);
            library.entities.push(entity);
          }
        }
      }
    }

    for (const library of libraries) {
      const aliases = new Map();
      for (const entity of library.entities) {
        for (const name of entity.aliases || []) append(aliases, name, entity);
        if (entity.type === 'Operation' && entity.element) append(aliases, entity.displayName, entity);
        if (isContextualFacet(entity) && entity.element) {
          const type = entity.type === 'ContextualFacet' ? entity.element.getAttribute('type') : entity.type;
          append(aliases, facetLabel(type, entity.displayName), entity);
        }
      }
      routeAliases.set(library, aliases);
    }

    function identity(entity) {
      if (entity.type === 'Operation' && entity.parent) return `${entity.parent.name}.${entity.displayName}`;
      return entity.name;
    }

    function publishedFindings(view) {
      const table = view?.tables?.find(rows =>
        rows.some(row => row[0]?.[0] === 'Validation Source' && row[1]?.[0] === 'Message'));
      if (!table) return null;
      return table.filter(row => row[1]?.[0] && !row[0][3]).map(row => {
        const marker = row[0][4];
        const severity = marker === 'error' || marker === 'warning' ? marker : 'unknown';
        return {severity, source: row[0][0], message: row[1][0]};
      });
    }

    for (const library of libraries) {
      const findings = publishedFindings(library.views['libraryValidation.html']);
      if (!findings) continue;
      const names = new Map();
      for (const entity of library.entities) {
        const source = identity(entity);
        names.set(source, entity);
        names.set(entity.name, entity);
      }
      const rawFilename = filename(library.path);
      const byEntity = new Map();
      for (const finding of findings) {
        let source = finding.source.trim().replace(/\s+:$/, '');
        if (source.startsWith(rawFilename) && /^\s*:\s*/.test(source.slice(rawFilename.length))) {
          source = source.slice(rawFilename.length).replace(/^\s*:\s*/, '');
        }
        let entity = names.get(source);
        if (!entity) {
          const segments = /[./]/g;
          for (const delimiter of source.matchAll(segments)) {
            entity = names.get(source.slice(0, delimiter.index)) || entity;
          }
        }
        if (entity) append(byEntity, entity, finding);
      }
      library.publishedValidation = {findings, byEntity};
    }

    const direct = new Map();
    const incoming = new Map();
    const attributes = new WeakMap();

    function referenceLookup(source, attribute, value, element) {
      const library = source.library;
      if (attribute === 'referenceFacet' && !value.includes(':')) {
        const resource = source.type === 'Resource' ? source : source.parent;
        const businessObject = resource?.element.getAttribute('businessObjectRef');
        const owner = businessObject && lookup(library, businessObject.trim(), resource.element).target;
        if (owner) {
          const facet = owner.facets.find(facet => facet.name === `${owner.name}_${value}`);
          if (facet) return {target: facet, status: 'resolved'};
        }
        return {target: null, status: 'unresolved'};
      }
      const match = attribute === 'facetOwner' ? contextualOwner
        : attribute === 'businessObjectRef' ? entity => entity.type === 'BusinessObject'
          : attribute === 'parent' ? entity => entity.type === 'Resource' : undefined;
      const result = lookup(library, value, element, match);
      if (result.status === 'unresolved' && attribute === 'payloadType' && value.endsWith('_SubstitutionGroup')) {
        return lookup(library, value.slice(0, -'_SubstitutionGroup'.length), element, entity => entity.type === 'Resource');
      }
      return result;
    }

    function indexSubtree(element, scopes = [], outerSource = null) {
      const entity = entitiesByElement.get(element);
      const activeScopes = entity ? [...scopes, entity] : scopes;
      const source = entity && !entity.hidden ? entity : outerSource;
      if (source) {
        for (const field of referenceFields.get(element.localName) || []) {
          const attr = element.getAttributeNode(field);
          const value = attr?.value.trim();
          if (!value) continue;
          const {target, status} = referenceLookup(source, field, value, element);
          const ref = {source, target, sourceLibrary: source.library, targetLibrary: target?.library || null,
            attribute: field, value, element, status};
          attributes.set(attr, ref);
          for (const scope of activeScopes) append(direct, scope, ref);
          if (target) {
            append(incoming, target, ref);
            if (target.hidden && target.parent) append(incoming, target.parent, ref);
          }
          if (target && target.library !== source.library) {
            append(direct, source.library, ref);
            append(incoming, target.library, ref);
          }
          if (status === 'unknown-prefix') {
            const finding = {severity: 'warning', source: `${source.name} / ${field}`,
              message: `The reference ${value} uses an undeclared namespace prefix.`};
            for (const scope of activeScopes) scope.findings.push(finding);
            source.library.findings.push(finding);
          }
        }
      }
      for (const child of children(element)) indexSubtree(child, activeScopes, source);
    }

    function indexLibraryLink(sourceLibrary, targetLibrary, attribute, value, element) {
      const ref = {source: null, target: null, sourceLibrary, targetLibrary, attribute, value, element,
        status: targetLibrary ? 'resolved' : 'external'};
      append(direct, sourceLibrary, ref);
      if (targetLibrary) append(incoming, targetLibrary, ref);
    }

    for (const library of libraries) {
      if (library.root) indexSubtree(library.root);
      for (const imported of library.imports.values()) {
        const candidates = imported.fileHints.length ? imported.libraries : librariesByNamespace.get(imported.namespace) || [];
        const targets = (imported.fileHints.length || candidates.length === 1) ? candidates.filter(candidate => candidate !== library) : [];
        if (targets.length) {
          for (const target of targets) indexLibraryLink(library, target, 'Import', imported.namespace, imported.element);
        } else {
          indexLibraryLink(library, null, 'Import', imported.namespace, imported.element);
        }
      }
      for (const entry of library.includes) indexLibraryLink(library, entry.library, 'Includes', entry.hint, entry.element);
    }

    function referenceFor(entity, attributeOrValue, ownerElement) {
      if (attributeOrValue?.nodeType === 2) return attributes.get(attributeOrValue) || null;
      if (typeof attributeOrValue !== 'string' || !attributeOrValue.trim()) return null;
      const element = ownerElement || entity.element;
      const attribute = element?.getAttributeNode(attributeOrValue);
      if (attribute) return attributes.get(attribute) || null;
      return referenceLookup(entity, '', attributeOrValue.trim(), element);
    }

    function traverse(start, graph, getTarget) {
      start = start.aliasOf || start;
      const visited = new Set([start]);
      const queue = [{target: start, depth: 0}];
      const results = [];
      for (const item of queue) {
        for (const ref of graph.get(item.target) || []) {
          const target = getTarget(ref);
          if (!target || visited.has(target)) continue;
          visited.add(target);
          const depth = item.depth + 1;
          queue.push({target, depth});
          results.push({...ref, depth});
        }
      }
      return results;
    }

    function validationFor(record) {
      const library = record.library || record;
      const published = library.publishedValidation;
      const capturedEntity = record.library && publishedFindings(library.entityViews[record.name]?.['entityValidation.html']);
      if (capturedEntity) {
        return {source: 'published', available: true, findings: capturedEntity,
          summary: 'Published repository validation for this entity.'};
      }
      if (published) {
        const findings = record.library ? published.byEntity.get(record) || [] : published.findings;
        return {source: 'published', available: true, findings,
          summary: record.library ? 'Published repository findings matched by validation source.' : 'Published repository validation for this library version.'};
      }
      return {source: 'offline', available: false, findings: record.findings,
        summary: 'Published validation was unavailable. Local checks cover XML parsing, duplicate entity names, and undeclared reference prefixes.'};
    }

    return {
      folders: [...folders].sort(order.compare), libraries, libraryByPath, libraryByKey, librariesByFolder,
      versionsFor(record) {
        const library = typeof record === 'string' ? libraryByPath.get(record) : record;
        return versionGroups.get(library?.versionKey) || [];
      },
      entityCandidates,
      resolveEntity,
      referenceFor,
      resolveReference: (...args) => referenceFor(...args)?.target || null,
      directUses: record => direct.get(record.aliasOf || record) || [],
      whereUsed: record => incoming.get(record.aliasOf || record) || [],
      transitiveUses: record => traverse(record, direct, ref => record.library ? ref.target : ref.targetLibrary),
      indirectWhereUsed: record => traverse(record, incoming, ref => record.library ? ref.source : ref.sourceLibrary)
        .filter(ref => ref.depth > 1),
      validationFor
    };
  }

  global.OTMModel = {buildModel};
})(globalThis);
