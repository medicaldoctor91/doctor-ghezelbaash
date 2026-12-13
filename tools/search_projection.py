"""Lossless Reader search wire projection, with an independent Python decoder.

Schema 2 anchorGroups are [local_route, entries]. A string entry means
route#id; a one-item [id] entry means the bare route. Rows are
[anchor_index, text, heading_level, earlier_parent_row_indexes, lang?, alias?].
Null/omitted lang uses the document language; omitted alias is empty. The
representation changes no record, displayed breadcrumb, target, or identity.

Example: python tools/search_projection.py before.json --output compact.json
This tool never changes HTML, asset names, SRI, or the release manifest.
"""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ORIGIN = 'https://www.ghezelbaash.ir'
LANG = re.compile(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*')
ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]*')


def require(value):
    if not value:
        raise ValueError('Invalid Reader search projection')


def decode_search(data, origin=ORIGIN):
    """Validate schema 2 before expanding its dictionaries and references."""
    require(isinstance(data, dict) and data.get('schemaVersion') == 2)
    language = data.get('language')
    require(isinstance(language, str) and LANG.fullmatch(language))
    require(isinstance(data.get('sourceSignature'), str))
    groups, rows = data.get('anchorGroups'), data.get('records')
    require(isinstance(groups, list) and groups and isinstance(rows, list) and rows)
    anchors, references, routes, used = {}, [], set(), set()
    for group in groups:
        require(isinstance(group, list) and len(group) == 2)
        route, entries = group
        require(isinstance(route, str) and re.fullmatch(r'/[A-Za-z0-9._~/-]*', route) and not route.startswith('//'))
        url = urlsplit(route)
        require(not url.scheme and not url.netloc and not url.query and not url.fragment and
                route == url.path and
                not any(part in ('.', '..') for part in route.split('/')) and
                route not in routes)
        routes.add(route)
        require(isinstance(entries, list) and entries)
        for entry in entries:
            bare = isinstance(entry, list)
            require(not bare or len(entry) == 1)
            identifier = entry[0] if bare else entry
            require(isinstance(identifier, str) and ID.fullmatch(identifier) and identifier not in anchors)
            href = route if bare else route + '#' + identifier
            anchors[identifier] = href
            references.append((identifier, href))
    records = []
    for i, row in enumerate(rows):
        require(isinstance(row, list) and 4 <= len(row) <= 6)
        anchor, text, level, parents = row[:4]
        require(type(anchor) is int and 0 <= anchor < len(references) and anchor not in used)
        require(isinstance(text, str) and text and type(level) is int and 1 <= level <= 6)
        require(isinstance(parents, list) and all(type(p) is int and 0 <= p < i for p in parents))
        lang = row[4] if len(row) > 4 and row[4] is not None else language
        alias = row[5] if len(row) > 5 else ''
        require(isinstance(lang, str) and LANG.fullmatch(lang) and isinstance(alias, str))
        used.add(anchor)
        identifier, href = references[anchor]
        records.append(dict(id=identifier, href=href, text=text, level=level,
                            parents=[records[p]['text'] for p in parents], lang=lang, retrievalAlias=alias))
    identity = data.get('identity')
    require(isinstance(identity, dict) and isinstance(identity.get('identifiers'), list) and
            all(isinstance(value, str) for value in identity['identifiers']) and
            isinstance(identity.get('profiles'), dict))
    ids = {row['id'] for row in records}
    require(all(isinstance(value, str) and value in ids for value in identity['profiles'].values()))
    return dict(schemaVersion=1, sourceSignature=data['sourceSignature'], records=records,
                anchors=anchors, identity=identity)


def project_search(data):
    """Produce schema 2 only when its decoded meaning equals every input field."""
    require(data.get('schemaVersion') == 1)
    require(set(data) == {'schemaVersion', 'sourceSignature', 'records', 'anchors', 'identity'})
    records = data['records']
    require(records)
    buckets = {}
    for identifier, href in data['anchors'].items():
        route = urlsplit(href).path
        require(href in (route, route + '#' + identifier))
        buckets.setdefault(route, []).append([identifier] if href == route else identifier)
    groups = [[route, entries] for route, entries in buckets.items()]
    references = {entry if isinstance(entry, str) else entry[0]: i
                  for i, entry in enumerate(entry for _, entries in groups for entry in entries)}
    language = Counter(record['lang'] for record in records).most_common(1)[0][0]
    rows, earlier = [], {}
    for i, record in enumerate(records):
        require(set(record) == {'id', 'href', 'text', 'level', 'parents', 'lang', 'retrievalAlias'})
        require(data['anchors'].get(record['id']) == record['href'])
        require(all(parent in earlier for parent in record['parents']))
        row = [references[record['id']], record['text'], record['level'], [earlier[p] for p in record['parents']]]
        if record['lang'] != language or record['retrievalAlias']:
            row.append(record['lang'] if record['lang'] != language else None)
        if record['retrievalAlias']:
            row.append(record['retrievalAlias'])
        rows.append(row)
        earlier.setdefault(record['text'], i)
    result = dict(schemaVersion=2, sourceSignature=data['sourceSignature'], language=language,
                  anchorGroups=groups, records=rows, identity=data['identity'])
    require(decode_search(result) == data)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('input', type=Path)
    cli.add_argument('--output', type=Path)
    cli.add_argument('--receipt', type=Path)
    cli.add_argument('--decode', action='store_true')
    args = cli.parse_args()
    before = args.input.read_bytes()
    data = json.loads(before)
    result = decode_search(data) if args.decode else project_search(data)
    after = json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode()
    def measured(raw):
        return dict(raw_bytes=len(raw), gzip9_bytes=len(gzip.compress(raw, compresslevel=9, mtime=0)),
                    sha256=hashlib.sha256(raw).hexdigest())
    normalized = data if data['schemaVersion'] == 1 else result
    receipt = dict(input=str(args.input), output=str(args.output) if args.output else None,
                   before=measured(before), after=measured(after),
                   records=len(normalized['records']), anchors=len(normalized['anchors']),
                   every_record_and_anchor_exact=True,
                   source_signature_unchanged=data['sourceSignature'] == result['sourceSignature'])
    if args.output:
        args.output.write_bytes(after)
    if args.receipt:
        args.receipt.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(receipt, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
