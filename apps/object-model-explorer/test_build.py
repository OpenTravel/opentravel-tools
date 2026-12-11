import json
import tempfile
import unittest
from pathlib import Path

from build import OFFLINE_SHELL, build, prepare_data, read_capture


BROWSE = 'https://www.opentravelmodel.net/console/browse.html'
BASE = 'http%3A%2F%2Fwww.opentravel.org%2FOTM%2FCommon'
DICTIONARY = f'https://www.opentravelmodel.net/console/libraryDictionary.html?baseNamespace={BASE}'
XML = '''<Library xmlns="urn:otm"><VersionScheme>OTA2</VersionScheme><Status>Draft</Status>
<Namespace>http://www.opentravel.org/OTM/Common/v6</Namespace><Name>Common</Name></Library>'''


class OfflineBuildTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'repository'
        self.namespace = self.root / 'OTM' / 'Common'
        self.namespace.mkdir(parents=True)
        (self.root / 'sigtravel').mkdir()
        self.filename = 'Common_6_0_0.otm'
        self.file = self.namespace / self.filename
        self.file.write_text(XML, encoding='utf-8')
        self.library_url = f'{DICTIONARY}&filename={self.filename}&version=6.0.0'

    def test_authoritative_listing_fields_and_empty_namespace(self):
        capture = {f'{BROWSE}?baseNamespace={BASE}': [[self.library_url, 'Common', None, 'Final', '14-Oct-2026']]}
        data = prepare_data(self.root, capture)
        self.assertIn('sigtravel', data['folders'])
        self.assertEqual(data['libraries'][0]['status'], 'Final')
        self.assertEqual(data['libraries'][0]['modified'], '14-Oct-2026')
        self.assertEqual(data['libraries'][0]['version'], '6.0.0')

    def test_local_download_time_is_never_published_as_modified(self):
        library = prepare_data(self.root, {})['libraries'][0]
        self.assertEqual(library['xml'], XML)
        self.assertEqual(library['status'], 'Draft')
        self.assertIsNone(library['modified'])

    def test_capture_keeps_validation_and_disregards_other_hosts(self):
        validation_url = self.library_url.replace('libraryDictionary', 'libraryValidation')
        warning = ['Missing reference', None, 1, False, 'warning']
        snapshot = {'title': 'Library: Common (6.0.0)', 'tables': [[[warning]]]}
        data = prepare_data(self.root, {validation_url: snapshot, validation_url.replace('www.opentravelmodel.net', 'example.com'): {}})
        self.assertEqual(data['views'], {f'OTM/Common/{self.filename}': {'libraryValidation.html': snapshot}})

    def test_direct_file_entry_points_and_rebuild_preserve_model_files(self):
        frontend = Path(self.temp.name) / 'frontend'
        frontend.mkdir()
        for name in ('explorer.js', 'browser.css'):
            (frontend / name).write_text(name, encoding='utf-8')
        logo = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 265 83"/>'
        (frontend / 'favicon.svg').write_bytes(logo)
        (frontend / 'THIRD-PARTY-LICENSES.txt').write_text('Vendor license', encoding='utf-8')
        tool_root = Path(__file__).resolve().parent
        tools_root = tool_root.parents[1]
        license_files = (tools_root / 'LICENSE.txt', tool_root / 'NOTICE.txt')
        for source in license_files:
            (frontend / source.name).write_bytes(source.read_bytes())
        (frontend / 'CHANGELOG.txt').write_bytes((tools_root / 'CHANGELOG.md').read_bytes())
        snapshot_license = self.root / 'LICENSE'
        snapshot_license.write_text('Model snapshot license', encoding='utf-8')
        build(self.root, {}, frontend)
        build(self.root, {}, frontend)
        self.assertTrue((self.root / 'index.html').is_file())
        console = self.root / 'console'
        self.assertIn('console/explore.html', (self.root / 'index.html').read_text())
        for name in ('explore.html', 'browse.html', 'libraryDictionary.html'):
            self.assertEqual((console / name).read_bytes(), OFFLINE_SHELL)
        self.assertIn('src="explorer.js"', (console / 'explore.html').read_text())
        self.assertNotIn('type="module"', (console / 'explore.html').read_text())
        self.assertEqual((console / 'favicon.svg').read_bytes(), logo)
        self.assertEqual((console / 'THIRD-PARTY-LICENSES.txt').read_text(), 'Vendor license')
        self.assertEqual((console / 'CHANGELOG.txt').read_bytes(), (tools_root / 'CHANGELOG.md').read_bytes())
        for source in license_files:
            self.assertEqual((console / source.name).read_bytes(), source.read_bytes())
        self.assertEqual(snapshot_license.read_text(encoding='utf-8'), 'Model snapshot license')
        self.assertIn('"filename":"Common_6_0_0.otm"', (console / 'model-data.js').read_text())
        self.assertEqual(self.file.read_text(), XML)

    def test_pages_launcher_serves_only_the_application(self):
        root = Path(__file__).resolve().parents[2]
        self.assertIn('href="explorer/"', (root / 'index.html').read_text())
        app = Path(__file__).resolve().parent
        self.assertIn('location.replace("explore.html" + location.search + location.hash)', (app / 'index.html').read_text())
        shell = (app / 'explore.html').read_text()
        self.assertIn('type="module" src="./frontend/main.jsx"', shell)
        self.assertNotIn('model-data.js', shell)
        self.assertFalse((app / 'published-views.jsonl.gz').exists())

    def test_capture_reads_one_record_per_line(self):
        source = Path(self.temp.name) / 'capture.jsonl'
        source.write_text(json.dumps([BROWSE, []]) + '\n', encoding='utf-8')
        self.assertEqual(read_capture(source), {BROWSE: []})


if __name__ == '__main__':
    unittest.main()
