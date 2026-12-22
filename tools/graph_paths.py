"""Check Cloudflare Pages aliases for published RDF identifiers, without editing the RDF.

Run python tools/graph_paths.py dist --write after reviewing changes to the
published subject and predicate sets. Leave private blank nodes, unregistered
names, graph fragments and native /shapes/ subject redirects alone.
"""
import argparse
import json
from pathlib import Path
import re

from rdflib import RDF, URIRef
from rdflib.namespace import SH

if __package__:
    from .semantic import local_jsonld, turtle
else:
    from semantic import local_jsonld, turtle

BASE = 'https://www.ghezelbaash.ir/'
GENID = BASE + '.well-known/genid/'
ONTOLOGY = BASE + 'ontology/'
BEGIN = '# Provenance vocabulary used outside the main graph'
END = '# End provenance vocabulary'


def suffixes(terms, prefix, pattern):
    for term in terms:
        if isinstance(term, URIRef) and term.startswith(prefix):
            name = str(term)[len(prefix):]
            if not re.fullmatch(pattern, name):
                raise ValueError(f'Unexpected published identifier: {term}')
            yield name


def identifiers(root):
    main = turtle(root, 'graph.ttl')
    compact = local_jsonld((root / 'graph.compact.jsonld').read_bytes(), BASE + 'graph.compact.jsonld')
    provenance = local_jsonld((root / 'provenance.jsonld').read_bytes(), BASE + 'provenance.jsonld')
    # References cannot create aliases. A concrete subject must be described
    # in the document reached by the redirect.
    keys = set(suffixes(main.subjects(), GENID, r'[a-f0-9]{32}'))
    if keys != set(suffixes(compact.subjects(), GENID, r'[a-f0-9]{32}')):
        raise ValueError('Nested subjects differ between the graph and its compact description')
    for graph in (main, provenance):
        for terms in (graph.subjects(), graph.objects()):
            if set(suffixes(terms, GENID, r'[a-f0-9]{32}')) - keys:
                raise ValueError('Undescribed nested identifier')
    shapes = turtle(root, 'shapes.ttl')
    names = {str(s)[len(BASE):] for s in shapes.subjects(RDF.type, SH.NodeShape)
             if isinstance(s, URIRef) and s.startswith(BASE) and '#' not in s}
    if any(not re.fullmatch(r'[A-Za-z][A-Za-z0-9]*Shape', s) for s in names):
        raise ValueError('Inspect the route family of the new standalone shape')
    # The main graph's own terms already have their independent Pages aliases.
    terms = set(suffixes(set(provenance.predicates()) - set(main.subjects()), ONTOLOGY, r'[A-Za-z][A-Za-z0-9]*'))
    if not keys or not names or not terms:
        raise ValueError('Missing published identifier family')
    return keys, names, terms


def updated(root):
    keys, names, terms = identifiers(root)
    worker = (root / '_worker.js').read_text(encoding='utf-8')
    redirects = (root / '_redirects').read_text(encoding='utf-8')
    for variable, members in [('nestedSubjects', keys), ('shapeSubjects', names)]:
        start = variable + '??=new Set('
        end = ".split(' '));"
        if worker.count(start) != 1:
            raise ValueError(f'Missing or ambiguous registry: {variable}')
        pre, tail = worker.split(start)
        current, marker, post = tail.partition(end)
        if not marker or not isinstance(json.loads(current), str):
            raise ValueError(f'Invalid registry: {variable}')
        worker = pre + start + json.dumps(' '.join(sorted(members))) + end + post
    if redirects.count(BEGIN) != 1 or redirects.count(END) != 1:
        raise ValueError('Missing or ambiguous provenance vocabulary block')
    pre, tail = redirects.split(BEGIN)
    block, post = tail.split(END)
    if any(line and not re.fullmatch(r'/ontology/[A-Za-z0-9]+ /provenance.jsonld 303', line)
           for line in block.splitlines()):
        raise ValueError('Unexpected rule in provenance vocabulary block')
    rows = ''.join('/ontology/' + name + ' /provenance.jsonld 303\n' for name in sorted(terms))
    return {'_worker.js': worker, '_redirects': pre + BEGIN + '\n' + rows + END + post}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dist', type=Path, nargs='?', default=Path('dist'))
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    for name, content in updated(args.dist).items():
        file = args.dist / name
        if file.read_text(encoding='utf-8') != content:
            if not args.write:
                parser.exit(1, f'Stale {name} aliases. Review tools/graph_paths.py dist --write.\n')
            file.write_text(content, encoding='utf-8')
    print('Published graph aliases match their describing documents.')
