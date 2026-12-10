import json
import tempfile
import unittest
from pathlib import Path

from build import build, prepare_data, read_capture
from build_pages import stage_model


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
        for name in ('browse.html', 'browser.css', 'browser.js', 'model.js'):
            (frontend / name).write_text(name, encoding='utf-8')
        logo = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 265 83"/>'
        (frontend / 'opentravelogo.svg').write_bytes(logo)
        snapshot_license = self.root / 'LICENSE'
        snapshot_license.write_text('Model snapshot license', encoding='utf-8')
        build(self.root, {}, frontend)
        build(self.root, {}, frontend)
        self.assertTrue((self.root / 'index.html').is_file())
        console = self.root / 'console'
        self.assertEqual((console / 'libraryDictionary.html').read_text(), 'browse.html')
        self.assertEqual((console / 'opentravelogo.svg').read_bytes(), logo)
        tools_root = Path(__file__).resolve().parents[2]
        for name in ('LICENSE', 'NOTICE'):
            self.assertEqual((console / f'{name}.txt').read_bytes(), (tools_root / name).read_bytes())
        self.assertEqual(snapshot_license.read_text(encoding='utf-8'), 'Model snapshot license')
        self.assertIn('"filename":"Common_6_0_0.otm"', (console / 'model-data.js').read_text())
        self.assertEqual(self.file.read_text(), XML)

    def test_pages_staging_keeps_final_libraries_and_preserves_namespace_text(self):
        source = Path(self.temp.name) / "workgroup"
        source.mkdir()
        final_xml = XML.replace("Draft", "Final").replace("/OTM/Common/", "/OTM//Common/")
        (source / self.filename).write_text(final_xml, encoding="utf-8")
        (source / "Common_6_1_0.otm").write_text(XML, encoding="utf-8")
        output = Path(self.temp.name) / "site"
        stage_model(source, output)
        published = output / "OTM" / "Common" / self.filename
        self.assertEqual(published.read_text(), final_xml)
        self.assertEqual(list(output.rglob("*.otm")), [published])

    def test_capture_reads_one_record_per_line(self):
        source = Path(self.temp.name) / 'capture.jsonl'
        source.write_text(json.dumps([BROWSE, []]) + '\n', encoding='utf-8')
        self.assertEqual(read_capture(source), {BROWSE: []})


if __name__ == '__main__':
    unittest.main()
