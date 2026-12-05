import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from bdtheque.cli import main, normalize_isbn, InventoryError, lookup, lookup_bnf, lookup_google


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / 'inventory.db')
        self.addCleanup(self.tmp.cleanup)

    def call(self, *args, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), patch('sys.stdin', io.StringIO(stdin or '')):
            code = main(['--db', self.db, '--json', *args])
        return code, out.getvalue(), err.getvalue()

    def test_isbn(self):
        self.assertEqual(normalize_isbn('0-306-40615-2'), '9780306406157')
        for value in ('9780306406158', '1234567890128', 'oops'):
            with self.assertRaises(InventoryError):
                normalize_isbn(value)

    def test_duplicates_and_shared_edition(self):
        self.assertEqual(self.call('add', '9780306406157', '--offline')[0], 0)
        self.assertEqual(self.call('add', '0306406152', '--offline')[0], 1)
        self.assertEqual(self.call('add', '0306406152', '--offline', '--allow-duplicate', '--location', 'Salon')[0], 0)
        self.call('edit', '1', '--title', 'Titre corrigé', '--reviewed', '--location', 'Bureau')
        second = json.loads(self.call('show', '2')[1])
        self.assertEqual(second['title'], 'Titre corrigé')
        self.assertEqual(second['location'], 'Salon')
        self.assertEqual(second['needs_review'], 0)
        self.call('remove', '1')
        self.assertEqual(len(json.loads(self.call('list')[1])), 1)

    def test_scan_continues_after_invalid_and_duplicate(self):
        code, out, _ = self.call('scan', '--offline', stdin='invalid\n9780306406157\n9780306406157\n')
        self.assertEqual(code, 1)
        rows = [json.loads(line) for line in out.splitlines()]
        self.assertIn('error', rows[0])
        self.assertEqual(rows[1]['isbn'], '9780306406157')
        self.assertIn('error', rows[2])

    def test_network_failure_keeps_placeholder(self):
        with patch('bdtheque.cli.lookup', side_effect=InventoryError('API indisponible')):
            code, out, _ = self.call('add', '9780306406157')
        self.assertEqual(code, 0)
        self.assertIn('warning', json.loads(out))
        self.assertEqual(len(json.loads(self.call('list', '--needs-review')[1])), 1)

    def test_manual_and_export(self):
        self.assertEqual(self.call('add', '--offline')[0], 1)
        self.call('add', '--title', 'Album ancien', '--series', 'Série', '--location', 'Salon')
        self.assertEqual(len(json.loads(self.call('list', '--series', 'Série')[1])), 1)
        self.assertIn('Album ancien', self.call('export', '--format', 'csv')[1])
        self.assertEqual(len(json.loads(self.call('export', '--format', 'json')[1])), 1)

    def test_lookup_rejects_wrong_edition(self):
        response = io.StringIO(json.dumps({'items': [{'volumeInfo': {'title': 'Autre', 'industryIdentifiers': [{'identifier': '9783161484100'}]}}]}))
        with patch('urllib.request.urlopen', return_value=response):
            self.assertIsNone(lookup_google('9780306406157'))

    def test_bnf_isbn_and_fields(self):
        xml = '<root xmlns:m="info:lc/xmlns/marcxchange-v2"><m:record>'
        for tag, code, text in [('010', 'a', '0-306-40615-2'),
                                ('200', 'a', 'Titre BnF'), ('200', 'f', 'Auteur'),
                                ('210', 'c', 'Éditeur'), ('210', 'd', 'DL 2020')]:
            xml += f'<m:datafield tag="{tag}"><m:subfield code="{code}">{text}</m:subfield></m:datafield>'
        xml += '</m:record></root>'
        with patch('urllib.request.urlopen', return_value=io.StringIO(xml)):
            result = lookup_bnf('9780306406157')
        self.assertEqual(result['title'], 'Titre BnF')
        self.assertEqual(result['publisher'], 'Éditeur')
        with patch('urllib.request.urlopen', return_value=io.StringIO(xml)):
            self.assertIsNone(lookup_bnf('9783161484100'))

    def test_lookup_fallback(self):
        metadata = {'title': 'Secours', 'source': 'google-books'}
        with patch('bdtheque.cli.lookup_bnf', side_effect=InventoryError('HTTP 429')), \
             patch('bdtheque.cli.lookup_google', return_value=metadata):
            self.assertEqual(lookup('9780306406157'), metadata)
        with patch('bdtheque.cli.lookup_bnf', return_value=metadata), \
             patch('bdtheque.cli.lookup_google') as google:
            self.assertEqual(lookup('9780306406157'), metadata)
            google.assert_not_called()

    def test_enrich_preserves_fields_and_updates_shared_edition(self):
        self.call('add', '9780306406157', '--offline', '--title', 'Titre manuel', '--location', 'Salon')
        self.call('add', '9780306406157', '--offline', '--allow-duplicate')
        self.call('edit', '1', '--reviewed')
        with patch('bdtheque.cli.lookup', return_value={
                'title': 'Titre distant', 'authors': 'Auteur', 'source': 'bnf'}):
            code, out, _ = self.call('enrich', '1')
        self.assertEqual(code, 0)
        result = json.loads(out)
        self.assertEqual(result['title'], 'Titre manuel')
        self.assertEqual(result['enriched_fields'], ['authors'])
        self.assertEqual(result['location'], 'Salon')
        self.assertEqual(result['needs_review'], 1)
        self.assertEqual(json.loads(self.call('show', '2')[1])['authors'], 'Auteur')
        self.assertEqual(len(json.loads(self.call('list')[1])), 2)
        with patch('bdtheque.cli.lookup', side_effect=InventoryError('indisponible')):
            self.assertEqual(self.call('enrich', '1')[0], 1)
        self.assertEqual(json.loads(self.call('show', '1')[1])['authors'], 'Auteur')
        self.call('add', '--title', 'Sans ISBN')
        self.assertEqual(self.call('enrich', '3')[0], 1)


if __name__ == '__main__':
    unittest.main()
