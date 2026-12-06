"""CLI : ISBN, SQLite, BnF, Google Books et exports."""
from dotenv import load_dotenv

import argparse
import csv
import io
import json
import os
import re
from pathlib import Path
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


class InventoryError(Exception):
    pass


def normalize_isbn(value):
    value = value.replace('-', '').replace(' ', '').upper()
    if len(value) == 10 and value[:9].isdigit() and (value[-1].isdigit() or value[-1] == 'X'):
        digits = [int(c) if c != 'X' else 10 for c in value]
        if sum((10 - i) * n for i, n in enumerate(digits)) % 11:
            raise InventoryError('Clé ISBN-10 invalide')
        value = '978' + value[:9]
        value += str((-sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(value))) % 10)
    if len(value) != 13 or not value.isdigit() or not value.startswith(('978', '979')):
        raise InventoryError('Un ISBN-10 ou ISBN-13 de livre est attendu')
    if sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(value)) % 10:
        raise InventoryError('Clé ISBN-13 invalide')
    return value


def lookup_google(isbn):
    params = {'q': 'isbn:' + isbn}
    api_key = os.environ.get('GOOGLE_BOOKS_API_KEY', '').strip()
    if api_key:
        params['key'] = api_key
    url = 'https://www.googleapis.com/books/v1/volumes?' + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={'User-Agent': 'bdtheque-cli/0.1'})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.load(response)
        for item in data.get('items', []):
            info = item.get('volumeInfo', {})
            identifiers = []
            for identifier in info.get('industryIdentifiers', []):
                try:
                    identifiers.append(normalize_isbn(identifier.get('identifier', '')))
                except InventoryError:
                    pass
            if isbn in identifiers:
                return {'title': info.get('title', ''), 'authors': ', '.join(info.get('authors', [])),
                        'publisher': info.get('publisher', ''), 'published_date': info.get('publishedDate', ''),
                        'source': 'google-books'}
        return None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        message = str(exc)
        if api_key:
            message = message.replace(api_key, '[clé masquée]').replace(urllib.parse.quote_plus(api_key), '[clé masquée]')
        raise InventoryError(f'Recherche bibliographique indisponible : {message}') from exc


def bnf_authors(fields):
    """Prefer role-aware personal access points; fall back to responsibility text."""
    authors, seen = [], set()
    has_personal_names = False
    for field in fields:
        tag = field.get('tag')
        if tag not in ('700', '701', '702'):
            continue
        parts = {}
        for node in field.findall('./{*}subfield'):
            if node.text and node.text.strip():
                parts.setdefault(node.get('code'), []).append(node.text.strip())
        surname = ' '.join(parts.get('a', [])).strip(' ,;')
        if not surname:
            continue
        has_personal_names = True
        roles = set(parts.get('4', []))
        # 070: author; 440: illustrator. Secondary contributors require a role.
        if roles and not roles.intersection(('070', '440')):
            continue
        if not roles and tag == '702':
            continue
        given = ' '.join(parts.get('b', [])).strip(' ,;')
        name = ' '.join(part for part in (given, surname) if part)
        key = ' '.join(name.casefold().split())
        if key not in seen:
            authors.append(name)
            seen.add(key)
    if not has_personal_names:
        for field in fields:
            if field.get('tag') != '200':
                continue
            for node in field.findall('./{*}subfield'):
                if node.get('code') in ('f', 'g') and node.text and node.text.strip():
                    name = node.text.strip()
                    key = ' '.join(name.casefold().split())
                    if key not in seen:
                        authors.append(name)
                        seen.add(key)
    return ', '.join(authors)


def split_publication_dates(values):
    published, deposit = [], []
    for value in values:
        match = re.match(r'^D\.?\s*L\.?\s+(.+)$', value.strip(), re.IGNORECASE)
        (deposit if match else published).append(match.group(1).strip() if match else value)
    return ', '.join(published), ', '.join(deposit)


def lookup_bnf(isbn):
    params = {'version': '1.2', 'operation': 'searchRetrieve',
              'query': f'bib.fuzzyISBN all "{isbn}"',
              'recordSchema': 'unimarcXchange', 'maximumRecords': 10}
    request = urllib.request.Request('https://catalogue.bnf.fr/api/SRU?' +
                                     urllib.parse.urlencode(params),
                                     headers={'User-Agent': 'bdtheque-cli/0.1'})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            root = ET.parse(response).getroot()
        if root.find('.//{http://www.loc.gov/zing/srw/diagnostic/}diagnostic') is not None:
            raise InventoryError('Diagnostic SRU BnF')
        for record in root.findall('.//{*}record'):
            fields = record.findall('./{*}datafield')
            def values(tags, codes):
                return [node.text.strip() for field in fields if field.get('tag') in tags
                        for node in field.findall('./{*}subfield')
                        if node.get('code') in codes and node.text and node.text.strip()]
            identifiers = []
            for value in values(('010', '073'), ('a',)):
                try:
                    identifiers.append(normalize_isbn(value))
                except InventoryError:
                    pass
            if isbn not in identifiers:
                continue
            title = ' '.join(values(('200',), ('a', 'h', 'i', 'e')))
            if title:
                published, deposit = split_publication_dates(values(('210', '214'), ('d',)))
                return {'title': title,
                        'authors': bnf_authors(fields),
                        'publisher': ', '.join(values(('210', '214'), ('c',))),
                        'published_date': published, 'legal_deposit': deposit,
                        'source': 'bnf'}
        return None
    except (ET.ParseError, urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        raise InventoryError(f'BnF indisponible : {exc}') from exc


def lookup_openlibrary(isbn):
    key = 'ISBN:' + isbn
    params = urllib.parse.urlencode({'bibkeys': key, 'format': 'json', 'jscmd': 'data'})
    request = urllib.request.Request('https://openlibrary.org/api/books?' + params,
                                     headers={'User-Agent': 'bdtheque-cli/0.1'})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            info = json.load(response).get(key)
        if not info:
            return None
        identifiers = info.get('identifiers', {})
        matches = []
        for value in identifiers.get('isbn_10', []) + identifiers.get('isbn_13', []):
            try:
                matches.append(normalize_isbn(value))
            except InventoryError:
                pass
        if isbn not in matches:
            return None
        return {'title': info.get('title', ''),
                'authors': ', '.join(a['name'] for a in info.get('authors', []) if a.get('name')),
                'publisher': ', '.join(p['name'] for p in info.get('publishers', []) if p.get('name')),
                'published_date': info.get('publish_date', ''), 'source': 'open-library'}
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        raise InventoryError(f'Open Library indisponible : {exc}') from exc


METADATA_FIELDS = ('title', 'authors', 'publisher', 'published_date')


def lookup(isbn):
    errors, sources, metadata = [], [], {}
    for provider in (lookup_bnf, lookup_openlibrary, lookup_google):
        try:
            result = provider(isbn)
            if result:
                contributed = False
                for field in (*METADATA_FIELDS, 'legal_deposit'):
                    if not metadata.get(field) and result.get(field):
                        metadata[field] = result[field]
                        contributed = True
                if contributed:
                    sources.append(result['source'])
                if all(metadata.get(field) for field in METADATA_FIELDS):
                    break
        except InventoryError as exc:
            errors.append(str(exc))
    if metadata:
        metadata['source'] = ', '.join(sources)
        if errors:
            metadata['warning'] = ' ; '.join(errors)
        return metadata
    if errors:
        raise InventoryError(' ; '.join(errors))
    return None


def enrich(db, copy_id):
    row = get_copy(db, copy_id)
    if not row['isbn']:
        raise InventoryError('Cette fiche ne possède pas d’ISBN')
    metadata = lookup(row['isbn'])
    if not metadata:
        raise InventoryError('ISBN absent des sources bibliographiques')
    updates = {field: metadata[field] for field in
               (*METADATA_FIELDS, 'legal_deposit')
               if not row[field] and metadata.get(field)}
    if updates:
        with db:
            for field, value in updates.items():
                db.execute(f'UPDATE editions SET {field}=? WHERE id=?', (value, row['edition_id']))
            db.execute('UPDATE editions SET source=?, needs_review=1 WHERE id=?',
                       (metadata['source'], row['edition_id']))
    result = get_copy(db, copy_id)
    result['enriched_fields'] = list(updates)
    if metadata.get('warning'):
        result['warning'] = metadata['warning']
    return result


def connect(path):
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    version = db.execute('PRAGMA user_version').fetchone()[0]
    if version > 1:
        db.close()
        raise InventoryError('Version de base plus récente que ce CLI')
    db.executescript('''
        CREATE TABLE IF NOT EXISTS editions (
          id INTEGER PRIMARY KEY, isbn TEXT UNIQUE,
          title TEXT NOT NULL DEFAULT '', authors TEXT NOT NULL DEFAULT '',
          publisher TEXT NOT NULL DEFAULT '', published_date TEXT NOT NULL DEFAULT '',
          series TEXT NOT NULL DEFAULT '', volume TEXT NOT NULL DEFAULT '',
          source TEXT NOT NULL DEFAULT 'manual', needs_review INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS copies (
          id INTEGER PRIMARY KEY, edition_id INTEGER NOT NULL REFERENCES editions(id),
          location TEXT NOT NULL DEFAULT '', condition TEXT NOT NULL DEFAULT '',
          notes TEXT NOT NULL DEFAULT '', is_read INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
    ''')
    # Version 1 separates legal-deposit mentions without discarding their value.
    if version < 1:
        with db:
            db.execute('BEGIN')
            columns = {row['name'] for row in db.execute('PRAGMA table_info(editions)')}
            if 'legal_deposit' not in columns:
                db.execute("ALTER TABLE editions ADD COLUMN legal_deposit TEXT NOT NULL DEFAULT ''")
            for row in db.execute('SELECT id,published_date,legal_deposit FROM editions').fetchall():
                published, deposit = split_publication_dates([row['published_date']])
                if deposit:
                    combined = ', '.join(dict.fromkeys(v for v in (row['legal_deposit'], deposit) if v))
                    db.execute('UPDATE editions SET published_date=?,legal_deposit=? WHERE id=?',
                               (published, combined, row['id']))
            db.execute('PRAGMA user_version=1')
    return db


FIELDS = 'c.id, c.edition_id, e.isbn, e.title, e.authors, e.publisher, e.published_date, e.legal_deposit, e.series, e.volume, e.source, e.needs_review, c.location, c.condition, c.notes, c.is_read, c.created_at'


def get_copy(db, copy_id):
    row = db.execute(f'SELECT {FIELDS} FROM copies c JOIN editions e ON e.id=c.edition_id WHERE c.id=?', (copy_id,)).fetchone()
    if row is None:
        raise InventoryError(f'Exemplaire {copy_id} introuvable')
    return dict(row)


def add(db, args, isbn):
    existing = db.execute('SELECT id FROM editions WHERE isbn=?', (isbn,)).fetchone() if isbn else None
    if existing:
        copies = db.execute('SELECT id FROM copies WHERE edition_id=?', (existing['id'],)).fetchall()
        if copies and not args.allow_duplicate:
            raise InventoryError('Édition déjà présente (exemplaires : ' + ', '.join(str(r['id']) for r in copies) + '). Utilisez --allow-duplicate pour un autre exemplaire physique.')
    metadata = {}
    warning = None
    if not existing and isbn and not args.offline:
        try:
            metadata = lookup(isbn) or {}
            if not metadata:
                warning = 'ISBN absent des sources bibliographiques : fiche à compléter'
            elif metadata.get('warning'):
                warning = metadata['warning']
        except InventoryError as exc:
            warning = str(exc) + ' ; fiche conservée à compléter'
    with db:
        if existing:
            edition_id = existing['id']
        else:
            title = args.title or metadata.get('title', '')
            if not isbn and not title:
                raise InventoryError('--title est requis pour un album sans ISBN')
            edition_id = db.execute('INSERT INTO editions (isbn,title,authors,publisher,published_date,legal_deposit,series,volume,source) VALUES (?,?,?,?,?,?,?,?,?)',
                (isbn, title, args.authors or metadata.get('authors', ''), metadata.get('publisher', ''),
                 metadata.get('published_date', ''), metadata.get('legal_deposit', ''), args.series or '', args.volume or '', metadata.get('source', 'manual'))).lastrowid
        copy_id = db.execute('INSERT INTO copies (edition_id,location,condition,notes) VALUES (?,?,?,?)',
                             (edition_id, args.location, args.condition, args.notes)).lastrowid
    result = get_copy(db, copy_id)
    if warning:
        result['warning'] = warning
    return result


def parser():
    p = argparse.ArgumentParser(description='Inventorier ses BD physiques. Une douchette clavier suffit pour scan.')
    default_db = Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local/share'))) / 'bdtheque/inventory.sqlite3'
    p.add_argument('--db', default=os.environ.get('BDTHEQUE_DB', str(default_db)), help='Chemin SQLite (ou BDTHEQUE_DB)')
    p.add_argument('--json', action='store_true', help='Sortie JSON ; scan produit du JSONL')
    subs = p.add_subparsers(dest='command', required=True)
    lookup_p = subs.add_parser('lookup', help='Rechercher un ISBN sans ajouter de fiche')
    lookup_p.add_argument('isbn')
    for name in ('add', 'scan'):
        sub = subs.add_parser(name, help='Ajouter un album' if name == 'add' else 'Lire un ISBN par ligne jusqu’à EOF (Ctrl-D)')
        if name == 'add':
            sub.add_argument('isbn', nargs='?')
        sub.add_argument('--offline', action='store_true')
        sub.add_argument('--allow-duplicate', action='store_true')
        for field in ('title', 'authors', 'series', 'volume', 'location', 'condition', 'notes'):
            sub.add_argument('--' + field, default='')
    sub = subs.add_parser('list', help='Lister les exemplaires')
    for field in ('series', 'location', 'query'):
        sub.add_argument('--' + field)
    sub.add_argument('--needs-review', action='store_true')
    for name in ('show', 'edit', 'remove', 'enrich'):
        sub = subs.add_parser(name)
        sub.add_argument('id', type=int, help='Identifiant d’exemplaire')
        if name == 'edit':
            for field in ('title', 'authors', 'publisher', 'published-date', 'legal-deposit', 'series', 'volume', 'location', 'condition', 'notes'):
                sub.add_argument('--' + field)
            sub.add_argument('--read', choices=('yes', 'no'))
            sub.add_argument('--reviewed', action='store_true')
    sub = subs.add_parser('export', help='Exporter tous les exemplaires sur stdout')
    sub.add_argument('--format', choices=('csv', 'json'), default='csv')
    return p


def emit(value, as_json):
    if as_json or isinstance(value, dict):
        print(json.dumps(value, ensure_ascii=False, indent=None if as_json else 2))
    else:
        for row in value:
            print(f"{row['id']}\t{row['isbn'] or '-'}\t{row['title'] or '[À compléter]'}\t{row['series']} {row['volume']}\t{row['location']}")


def run(args):
    if args.command == 'lookup':
        result = lookup(normalize_isbn(args.isbn))
        if result is None:
            raise InventoryError('ISBN absent des sources bibliographiques')
        emit(result, args.json)
        return 0
    db = connect(args.db)
    try:
        if args.command == 'scan':
            errors = 0
            if sys.stdin.isatty():
                print('Scannez un ISBN par ligne. Ctrl-D pour terminer.', file=sys.stderr)
            for line in sys.stdin:
                if not line.strip():
                    continue
                try:
                    emit(add(db, args, normalize_isbn(line.strip())), args.json)
                except InventoryError as exc:
                    errors += 1
                    if args.json:
                        emit({'error': str(exc), 'input': line.strip()}, True)
                    else:
                        print(f'Erreur : {exc}', file=sys.stderr)
            return 1 if errors else 0
        if args.command == 'add':
            emit(add(db, args, normalize_isbn(args.isbn) if args.isbn else None), args.json)
        elif args.command == 'enrich':
            emit(enrich(db, args.id), args.json)
        elif args.command == 'show':
            emit(get_copy(db, args.id), args.json)
        elif args.command == 'edit':
            row = get_copy(db, args.id)
            with db:
                for field in ('title', 'authors', 'publisher', 'published_date', 'legal_deposit', 'series', 'volume'):
                    value = getattr(args, field)
                    if value is not None:
                        db.execute(f'UPDATE editions SET {field}=? WHERE id=?', (value, row['edition_id']))
                for field in ('location', 'condition', 'notes'):
                    value = getattr(args, field)
                    if value is not None:
                        db.execute(f'UPDATE copies SET {field}=? WHERE id=?', (value, args.id))
                if args.read is not None:
                    db.execute('UPDATE copies SET is_read=? WHERE id=?', (int(args.read == 'yes'), args.id))
                if args.reviewed:
                    db.execute('UPDATE editions SET needs_review=0 WHERE id=?', (row['edition_id'],))
            emit(get_copy(db, args.id), args.json)
        elif args.command == 'remove':
            row = get_copy(db, args.id)
            with db:
                db.execute('DELETE FROM copies WHERE id=?', (args.id,))
            emit({'removed': row['id']}, args.json)
        else:
            sql = f'SELECT {FIELDS} FROM copies c JOIN editions e ON e.id=c.edition_id WHERE 1=1'
            params = []
            if args.command == 'list':
                for field in ('series', 'location'):
                    value = getattr(args, field)
                    if value is not None:
                        sql += f' AND {"e" if field == "series" else "c"}.{field}=?'
                        params.append(value)
                if args.query:
                    sql += ' AND (instr(lower(e.title),lower(?))>0 OR instr(lower(e.authors),lower(?))>0 OR e.isbn=?)'
                    params.extend([args.query] * 3)
                if args.needs_review:
                    sql += ' AND e.needs_review=1'
            rows = [dict(r) for r in db.execute(sql + ' ORDER BY e.series,e.title,c.id', params)]
            if args.command == 'export' and args.format == 'csv':
                output = io.StringIO(newline='')
                writer = csv.DictWriter(output, fieldnames=[s.strip().split('.')[-1] for s in FIELDS.split(',')])
                writer.writeheader()
                writer.writerows(rows)
                print(output.getvalue(), end='')
            else:
                emit(rows, args.json or args.command == 'export')
        return 0
    finally:
        db.close()


def main(argv=None):
    load_dotenv(dotenv_path=Path.cwd() / '.env', override=False)
    args = parser().parse_args(argv)
    try:
        return run(args)
    except (InventoryError, sqlite3.Error, OSError) as exc:
        if args.json:
            print(json.dumps({'error': str(exc)}, ensure_ascii=False), file=sys.stderr)
        else:
            print(f'Erreur : {exc}', file=sys.stderr)
        return 1
