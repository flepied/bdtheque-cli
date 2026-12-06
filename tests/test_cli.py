import contextlib
import io
import json
import os
import sqlite3
import urllib.error
import urllib.parse
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from bdtheque.cli import main, normalize_isbn, InventoryError, lookup, lookup_bnf, lookup_google, lookup_openlibrary, connect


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

    def test_dotenv_loading_before_configuration_and_environment_priority(self):
        env_dir = Path(self.tmp.name)
        (env_dir / '.env').write_text('GOOGLE_BOOKS_API_KEY=file-key\nBDTHEQUE_DB=dotenv.db\n')
        for existing, expected in ((None, 'file-key'), ('shell-key', 'shell-key'), ('', '')):
            with patch.dict(os.environ, {}, clear=True), \
                 patch('bdtheque.cli.Path.cwd', return_value=env_dir), \
                 patch('bdtheque.cli.run', return_value=0) as run:
                if existing is not None:
                    os.environ['GOOGLE_BOOKS_API_KEY'] = existing
                self.assertEqual(main(['list']), 0)
                self.assertEqual(os.environ['GOOGLE_BOOKS_API_KEY'], expected)
                self.assertEqual(run.call_args.args[0].db, 'dotenv.db')
        (env_dir / '.env').unlink()
        with patch.dict(os.environ, {}, clear=True), \
             patch('bdtheque.cli.Path.cwd', return_value=env_dir), \
             patch('bdtheque.cli.run', return_value=0):
            self.assertEqual(main(['list']), 0)
            self.assertNotIn('GOOGLE_BOOKS_API_KEY', os.environ)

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

    def test_google_api_key_configuration_and_redaction(self):
        for key in ('test-secret', ''):
            with patch.dict('os.environ', {'GOOGLE_BOOKS_API_KEY': key}), \
                 patch('urllib.request.urlopen', return_value=io.StringIO('{"items": []}')) as request:
                self.assertIsNone(lookup_google('9780306406157'))
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(request.call_args.args[0].full_url).query)
                self.assertEqual(query.get('key'), [key] if key else None)
                self.assertEqual(query['q'], ['isbn:9780306406157'])
        with patch.dict('os.environ', {'GOOGLE_BOOKS_API_KEY': 'test-secret'}), \
             patch('urllib.request.urlopen', side_effect=urllib.error.URLError('https://example.org/?key=test-secret')):
            with self.assertRaises(InventoryError) as error:
                lookup_google('9780306406157')
            self.assertNotIn('test-secret', str(error.exception))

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
        self.assertEqual(result['published_date'], '')
        self.assertEqual(result['legal_deposit'], '2020')
        with patch('urllib.request.urlopen', return_value=io.StringIO(xml)):
            self.assertIsNone(lookup_bnf('9783161484100'))

    def test_bnf_personal_names_roles_and_deduplication(self):
        xml = """<root xmlns:m="info:lc/xmlns/marcxchange-v2"><m:record>
          <m:datafield tag="010"><m:subfield code="a">9780306406157</m:subfield></m:datafield>
          <m:datafield tag="200"><m:subfield code="a">Album</m:subfield>
            <m:subfield code="f">texte de Claude Ponti</m:subfield>
            <m:subfield code="g">traduit par Traduction</m:subfield></m:datafield>
          <m:datafield tag="700"><m:subfield code="a">Ponti,</m:subfield>
            <m:subfield code="b">Claude</m:subfield><m:subfield code="f">1948-....</m:subfield>
            <m:subfield code="4">070</m:subfield></m:datafield>
          <m:datafield tag="701"><m:subfield code="a">Ponti</m:subfield>
            <m:subfield code="b">Claude</m:subfield><m:subfield code="4">440</m:subfield></m:datafield>
          <m:datafield tag="701"><m:subfield code="a">Coauteur</m:subfield>
            <m:subfield code="b">Camille</m:subfield></m:datafield>
          <m:datafield tag="702"><m:subfield code="a">Dessin</m:subfield>
            <m:subfield code="b">Dominique</m:subfield><m:subfield code="4">730</m:subfield>
            <m:subfield code="4">440</m:subfield></m:datafield>
          <m:datafield tag="702"><m:subfield code="a">Traduction</m:subfield>
            <m:subfield code="4">730</m:subfield></m:datafield>
          <m:datafield tag="701"><m:subfield code="a">Préface</m:subfield>
            <m:subfield code="4">080</m:subfield></m:datafield>
          <m:datafield tag="702"><m:subfield code="a">Rôle inconnu</m:subfield></m:datafield>
        </m:record></root>"""
        with patch('urllib.request.urlopen', return_value=io.StringIO(xml)):
            result = lookup_bnf('9780306406157')
        self.assertEqual(result['authors'], 'Claude Ponti, Camille Coauteur, Dominique Dessin')

    def test_bnf_excluded_roles_do_not_return_via_responsibility(self):
        xml = """<root><record>
          <datafield tag="010"><subfield code="a">9780306406157</subfield></datafield>
          <datafield tag="200"><subfield code="a">Album</subfield>
            <subfield code="g">traduit par Camille</subfield></datafield>
          <datafield tag="702"><subfield code="a">Camille</subfield>
            <subfield code="4">730</subfield></datafield>
        </record></root>"""
        with patch('urllib.request.urlopen', return_value=io.StringIO(xml)):
            self.assertEqual(lookup_bnf('9780306406157')['authors'], '')

    def test_legacy_deposit_migration_is_idempotent(self):
        # Reproduce the original schema, before legal_deposit and user_version.
        with sqlite3.connect(self.db) as db:
            db.execute("""CREATE TABLE editions (
                id INTEGER PRIMARY KEY, isbn TEXT UNIQUE,
                title TEXT NOT NULL DEFAULT '', authors TEXT NOT NULL DEFAULT '',
                publisher TEXT NOT NULL DEFAULT '', published_date TEXT NOT NULL DEFAULT '',
                series TEXT NOT NULL DEFAULT '', volume TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'manual', needs_review INTEGER NOT NULL DEFAULT 1)""")
            db.execute("INSERT INTO editions (id,title,published_date) VALUES (1,'Album','DL 2025')")
            db.execute("INSERT INTO editions (id,title,published_date) VALUES (2,'Autre','2026-09-04')")
        db.close()
        for _ in range(2):
            db = connect(self.db)
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 1)
            row = db.execute('SELECT * FROM editions WHERE id=1').fetchone()
            self.assertEqual(row['published_date'], '')
            self.assertEqual(row['legal_deposit'], '2025')
            self.assertEqual(db.execute('SELECT published_date FROM editions WHERE id=2').fetchone()[0], '2026-09-04')
            db.close()

    def test_deposit_does_not_prevent_publication_lookup(self):
        with patch('bdtheque.cli.lookup_bnf', return_value={
                'title': 'Silent Jenny', 'authors': 'Mathieu Bablet', 'publisher': 'Rue de Sèvres',
                'published_date': '', 'legal_deposit': '2025', 'source': 'bnf'}), \
             patch('bdtheque.cli.lookup_openlibrary', return_value={
                'published_date': '2025-10-15', 'source': 'open-library'}), \
             patch('bdtheque.cli.lookup_google') as google:
            metadata = lookup('9782810208005')
        self.assertEqual(metadata['published_date'], '2025-10-15')
        self.assertEqual(metadata['legal_deposit'], '2025')
        google.assert_not_called()
        with patch('bdtheque.cli.lookup', return_value=metadata):
            result = json.loads(self.call('add', '9782810208005')[1])
        self.assertEqual(result['published_date'], '2025-10-15')
        self.assertEqual(result['legal_deposit'], '2025')
        self.call('edit', '1', '--published-date', '2025', '--legal-deposit', '2026')
        with patch('bdtheque.cli.lookup', return_value=metadata):
            result = json.loads(self.call('enrich', '1')[1])
        self.assertEqual(result['published_date'], '2025')
        self.assertEqual(result['legal_deposit'], '2026')
        self.assertIn('legal_deposit', self.call('export', '--format', 'csv')[1])

    def test_lookup_fallback(self):
        metadata = {'title': 'Secours', 'authors': 'Auteur', 'publisher': 'Éditeur',
                    'published_date': '2020', 'source': 'google-books'}
        with patch('bdtheque.cli.lookup_bnf', side_effect=InventoryError('HTTP 429')), \
             patch('bdtheque.cli.lookup_openlibrary', return_value=None), \
             patch('bdtheque.cli.lookup_google', return_value=metadata):
            result = lookup('9780306406157')
            self.assertEqual(result['title'], metadata['title'])
            self.assertIn('HTTP 429', result['warning'])
        with patch('bdtheque.cli.lookup_bnf', return_value=metadata), \
             patch('bdtheque.cli.lookup_google') as google:
            self.assertEqual(lookup('9780306406157'), metadata)
            google.assert_not_called()

    def test_lookup_merges_partial_sources_without_overwriting(self):
        with patch('bdtheque.cli.lookup_bnf', return_value={'title': 'Nanbanjin', 'source': 'bnf'}), \
             patch('bdtheque.cli.lookup_openlibrary', return_value={'title': 'Autre titre', 'authors': 'Auteur', 'source': 'open-library'}), \
             patch('bdtheque.cli.lookup_google', side_effect=InventoryError('HTTP 429')):
            result = lookup('9782808500487')
        self.assertEqual(result['title'], 'Nanbanjin')
        self.assertEqual(result['authors'], 'Auteur')
        self.assertEqual(result['source'], 'bnf, open-library')
        self.assertIn('429', result['warning'])

    def test_openlibrary_checks_isbn(self):
        info = {'title': 'Titre', 'identifiers': {'isbn_10': ['0306406152']},
                'authors': [{'name': 'Auteur'}], 'publishers': [{'name': 'Éditeur'}]}
        key = 'ISBN:9780306406157'
        with patch('urllib.request.urlopen', return_value=io.StringIO(json.dumps({key: info}))):
            self.assertEqual(lookup_openlibrary('9780306406157')['authors'], 'Auteur')
        info['identifiers'] = {'isbn_13': ['9783161484100']}
        with patch('urllib.request.urlopen', return_value=io.StringIO(json.dumps({key: info}))):
            self.assertIsNone(lookup_openlibrary('9780306406157'))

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
