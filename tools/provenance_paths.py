"""Synchronize exact subject aliases for two published provenance namespaces.

Run python tools/provenance_paths.py dist --write after an approved provenance
edit. Review the allowlist change, then use the usual compression/seal checks.
References alone do not declare a subject. Unknown paths must stay unknown.
"""

import argparse
import json
from pathlib import Path
import re

PREFIX = 'https://www.ghezelbaash.ir/provenance.jsonld/'
FAMILIES = ('passage-', 'entity-intent/')
START = 'provenanceSubjects??=new Set('
END = ".split(' '));"


def subjects(value):
    if isinstance(value, list):
        for item in value:
            yield from subjects(item)
    elif isinstance(value, dict):
        iri = value.get('@id')
        if isinstance(iri, str) and iri.startswith(PREFIX) and any(
                k not in ('@id', '@context') for k in value):
            suffix = iri.removeprefix(PREFIX)
            if suffix.startswith(FAMILIES):
                if not re.fullmatch(r'[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*', suffix):
                    raise ValueError(f'Unsupported provenance alias {suffix!r}')
                yield suffix
        for key, child in value.items():
            if key != '@context':
                yield from subjects(child)


def updated(root):
    suffixes = sorted(set(subjects(json.loads((root / 'provenance.jsonld').read_bytes())['@graph'])))
    if not all(any(s.startswith(f) for s in suffixes) for f in FAMILIES):
        raise ValueError('Missing provenance subjects, check the document and its context')
    code = (root / '_worker.js').read_text(encoding='utf-8')
    if code.count(START) != 1:
        raise ValueError('Missing or ambiguous provenance registry')
    pre, tail = code.split(START)
    existing, boundary, post = tail.partition(END)
    if not boundary or not isinstance(json.loads(existing), str):
        raise ValueError('Invalid provenance registry')
    return pre + START + json.dumps(' '.join(suffixes)) + END + post


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dist', type=Path, nargs='?', default=Path('dist'))
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    file = args.dist / '_worker.js'
    data = updated(args.dist)
    if file.read_text(encoding='utf-8') != data:
        if not args.write:
            parser.exit(1, 'Stale provenance aliases. Review tools/provenance_paths.py dist --write.\n')
        file.write_text(data, encoding='utf-8')
    print('Provenance aliases match their registered subjects.')
