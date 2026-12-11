#!/usr/bin/env python3
"""Build the offline OpenTravel Model Explorer from a local OTM tree and optional view capture."""

import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path
import re
import tempfile
from urllib.parse import parse_qs, unquote, urlsplit
import xml.etree.ElementTree as ET


TOOL_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOL_DIR.parent.parent
DEFAULT_REPOSITORY = REPO_ROOT / 'opentravelmodel.net'
ROOT_NAMESPACES = ('sigtravel', 'Sandbox', 'OTM', 'M2C')
NAMESPACE_PREFIX = 'http://www.opentravel.org/'
PUBLISHED_HOST = 'www.opentravelmodel.net'
VERSION_SUFFIX = re.compile(r'_(\d+)_(\d+)_(\d+)\.otm$', re.I)
LIBRARY_VIEWS = (
    'libraryDictionary.html', 'libraryUsage.html', 'libraryValidation.html',
    'libraryReleases.html', 'libraryAssemblies.html', 'libraryHistory.html',
    'libraryInfo.html', 'libraryRawContent.html',
)
ENTITY_VIEWS = ('entityDictionary.html', 'entityUsage.html', 'entityValidation.html')
RELATED_VIEWS = ('releaseView.html', 'releaseAssemblies.html', 'assemblyView.html')
EXPLORER_PAGE = 'explore.html'
ENTRY_PAGES = (EXPLORER_PAGE, 'browse.html', *LIBRARY_VIEWS, *ENTITY_VIEWS, *RELATED_VIEWS)


def read_capture(path):
    """Read a browser capture without using any remote connection."""
    if path is None or not path.exists():
        return {}
    reader = gzip.open if path.suffix == '.gz' else open
    with reader(path, 'rt', encoding='utf-8') as stream:
        return dict(json.loads(line) for line in stream if line.strip())


def published_route(url):
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.netloc != PUBLISHED_HOST:
        return None, {}
    if not parts.path.startswith('/console/'):
        return None, {}
    return parts.path.removeprefix('/console/'), dict(parse_qs(parts.query))


def parameter(query, name):
    return query.get(name, [''])[0]


def model_path(query):
    namespace = parameter(query, 'baseNamespace')
    filename = parameter(query, 'filename')
    if not namespace.startswith(NAMESPACE_PREFIX) or '/' in filename or not filename:
        return None
    return namespace.removeprefix(NAMESPACE_PREFIX).rstrip('/') + '/' + filename


def prepare_data(repository, capture):
    folders = []
    paths = []
    for name in ROOT_NAMESPACES:
        root = repository / name
        if not root.is_dir():
            continue
        folders.append(name)
        for child in root.rglob('*'):
            if child.is_dir():
                folders.append(child.relative_to(repository).as_posix())
            elif child.is_file() and child.suffix.lower() == '.otm':
                paths.append(child)

    listings = {}
    snapshots = []
    for url, content in capture.items():
        page, query = published_route(url)
        if page == 'browse.html':
            for item_url, name, _, status, modified in content:
                route, arguments = published_route(item_url)
                path = model_path(arguments)
                if route == 'libraryDictionary.html' and path:
                    listings[path] = (name, status, modified)
        elif page in ENTRY_PAGES:
            snapshots.append((url, page, query, content))

    libraries = []
    for path in sorted(paths):
        match = VERSION_SUFFIX.search(path.name)
        if not match:
            raise ValueError(f'Expected a versioned OTM filename: {path}')
        relative = path.relative_to(repository)
        xml = path.read_bytes().decode('utf-8')
        document = ET.fromstring(xml)
        if document.tag.rsplit('}', 1)[-1] != 'Library':
            raise ValueError(f'Expected an OTM library: {path}')
        name, status, modified = listings.get(relative.as_posix(), (None, None, None))
        libraries.append({
            'path': relative.as_posix(),
            'baseNamespace': NAMESPACE_PREFIX + relative.parent.as_posix(),
            'filename': path.name,
            'version': '.'.join(match.groups()),
            'name': name or document.findtext('{*}Name') or path.stem[:match.start()],
            'namespace': document.findtext('{*}Namespace'),
            'status': status or document.findtext('{*}Status'),
            'modified': modified or None,
            'xml': xml,
        })

    known = {library['path'] for library in libraries}
    by_namespace = defaultdict(list)
    for library in libraries:
        by_namespace[library['namespace']].append(library['path'])
    views = defaultdict(dict)
    entity_views = defaultdict(dict)
    related = {}
    for url, page, query, content in snapshots:
        if page in LIBRARY_VIEWS:
            path = model_path(query)
            if path in known:
                views[path][page] = content
        elif page in ENTITY_VIEWS:
            path = parameter(query, 'path')
            name = parameter(query, 'localName')
            candidates = by_namespace[parameter(query, 'namespace')]
            if not path and len(candidates) == 1:
                path = candidates[0]
            if path in candidates and name:
                entity_views[path].setdefault(name, {})[page] = content
        elif page in RELATED_VIEWS:
            related[page + '?' + urlsplit(url).query] = content

    return {'folders': folders, 'libraries': libraries, 'views': dict(views),
            'entityViews': dict(entity_views), 'related': related}


def write_atomic(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.' + path.name, delete=False) as stream:
        name = Path(stream.name)
        try:
            stream.write(content)
            stream.close()
            name.replace(path)
        finally:
            name.unlink(missing_ok=True)


OFFLINE_SHELL = b"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light">
  <title>OpenTravel Model Explorer</title>
  <link rel="icon" href="favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="browser.css">
  <script defer src="model-data.js"></script>
  <script defer src="explorer.js"></script>
</head>
<body>
  <div id="app"></div>
  <noscript><p>Enable JavaScript to browse a model source.</p></noscript>
</body>
</html>
"""


def build(repository, capture, frontend=TOOL_DIR / 'dist-offline'):
    data = prepare_data(repository, capture)
    if not data['libraries']:
        raise ValueError(f'No versioned OTM libraries found in {repository}')
    asset_names = ('browser.css', 'explorer.js', 'favicon.svg', 'LICENSE.txt', 'NOTICE.txt',
                   'CHANGELOG.txt', 'THIRD-PARTY-LICENSES.txt')
    if not all((frontend / name).is_file() for name in asset_names):
        raise ValueError(f'Offline frontend assets are missing in {frontend}. Run npm run build:offline.')
    assets = {name: (frontend / name).read_bytes() for name in asset_names}
    console = repository / 'console'
    console.mkdir(exist_ok=True)
    payload = json.dumps(data, ensure_ascii=True, separators=(',', ':'))
    write_atomic(console / 'model-data.js', ('globalThis.OTM_DATA = ' + payload + ';\n').encode())
    for name, content in assets.items():
        write_atomic(console / name, content)
    for name in ENTRY_PAGES:
        write_atomic(console / name, OFFLINE_SHELL)
    write_atomic(repository / 'index.html', b'''<!doctype html>
<html lang="en"><meta charset="utf-8"><title>OpenTravel Model Explorer</title>
<meta http-equiv="refresh" content="0; url=console/explore.html">
<a href="console/explore.html">Open OpenTravel Model Explorer</a></html>\n''')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', type=Path, default=DEFAULT_REPOSITORY)
    parser.add_argument('--capture', type=Path)
    parser.add_argument('--frontend', type=Path, default=TOOL_DIR / 'dist-offline',
                        help='directory containing the built offline frontend')
    args = parser.parse_args()
    if args.capture is not None and not args.capture.is_file():
        parser.error(f'Capture does not exist: {args.capture}')
    data = build(args.repository, read_capture(args.capture), args.frontend)
    print(f'Built {args.repository / "console" / EXPLORER_PAGE}')
    print(f'{len(data["folders"])} namespaces, {len(data["libraries"])} library versions, '
          f'{sum(len(views) for views in data["views"].values())} captured library views')


if __name__ == '__main__':
    main()
