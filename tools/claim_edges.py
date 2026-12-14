"""Offline projection of site roles for the PR comparator, not a general RDF diff."""
import json
from collections import defaultdict
from functools import lru_cache, partial
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin

from pyld import jsonld

if __package__:
    from . import pages, microdata, relationships, strict_json
else:
    import pages, microdata, relationships, strict_json

ROLES = {'provider', 'offeredBy', 'mainEntity', 'author', 'publisher', 'reviewedBy',
         'practicesAt', 'owner', 'owns', 'founder', 'workLocation', 'creator'}
IDENTITY = {'sameAs', 'identifier', 'hasCredential', 'hasCertification', 'medicalSpecialty',
            'skills', 'memberOf', 'alumniOf', 'affiliation', 'worksFor', 'employee',
            'availableService', 'makesOffer', 'award', 'knowsAbout', 'subjectOf'}
SCHEMA = ('http://schema.org/', 'https://schema.org/')
RDF_TYPE = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#type'
OWL_SAME = 'http://www.w3.org/2002/07/owl#sameAs'
CONTEXT = 'https://schema.org/docs/jsonldcontext.jsonld'
CONTEXT_SHA256 = '65d0c5d17def9b171b7697bb0929eed17aa32f19af539e15302b6c20479b8930'


@lru_cache(maxsize=1)
def pinned_context():
    raw = Path(__file__).with_name('contexts').joinpath('schema.org.jsonld').read_bytes()
    pages.require(sha256(raw).hexdigest() == CONTEXT_SHA256, 'Unexpected Schema.org context bytes')
    return strict_json.loads(raw)


def previous_context(root):
    """Read data only from the base checkout. Older releases lack a context pin."""
    path = root.parent / 'tools' / 'contexts' / 'schema.org.jsonld'
    if not path.exists():
        return None
    pages.require(path.resolve() == root.parent.resolve() / 'tools' / 'contexts' / path.name,
                  'Linked base context')
    raw = path.read_bytes()
    if sha256(raw).hexdigest() == CONTEXT_SHA256:
        return None
    context = strict_json.loads(raw)
    pages.require(isinstance(context, dict) and '@context' in context, 'Invalid base context')
    return context


def offline_loader(url, options, *, context=None):
    pages.require(url in (*SCHEMA, 'https://schema.org', 'http://schema.org', CONTEXT),
                  f'Unpinned JSON-LD context: {url}')
    return {'contextUrl': None, 'documentUrl': CONTEXT, 'document': pinned_context() if context is None else context}


def schema_key(iri):
    # Only the vocabulary prefix is interchangeable, never an entity's IRI.
    return iri.split('/')[-1] if iri.startswith(SCHEMA) and iri.count('/') == 3 else None


def datasets(doc, url, *, context=None):
    for index, obj in enumerate(pages.active_documents(doc)):
        try:
            # Even scoped contexts must pass through the offline loader.
            loader = partial(offline_loader, context=context)
            options = {'base': url, 'processingMode': 'json-ld-1.1', 'documentLoader': loader}
            if context is not None:
                # Never share a cached context for the same URL across two distinct pins.
                options['contextResolver'] = jsonld.ContextResolver({}, loader)
            data = jsonld.to_rdf(obj, options)
        except jsonld.JsonLdError as exc:
            raise ValueError(f'Invalid or unpinned JSON-LD on {url}, script {index + 1}') from exc
        pages.require(not (data.keys() - {'@default'}), f'Unexpected named graph on {url}')
        yield index, data.get('@default', [])


def statements(doc, url, *, context=None):
    for index, triples in datasets(doc, url, context=context):
        for triple in triples:
            s, p, o = (triple[k] for k in ('subject', 'predicate', 'object'))
            # Blank identifiers are scoped to a single script, never to the whole page.
            subject = (index, s['value']) if s['type'] == 'blank node' else s['value']
            if o['type'] == 'blank node':
                value = (index, o['value'])
            elif o['type'] == 'literal':
                value = json.dumps([o['value'], o.get('language'), o.get('datatype')],
                                   ensure_ascii=False, separators=(',', ':'))
            else:
                value = o['value']
            yield subject, p['value'], o['type'], value, o['value']


def microdata_scopes(doc, url):
    ids = {}
    active = 'not(ancestor::template or ancestor::noscript)'
    for el in doc.xpath(f'//*[@id and {active}]'):
        key = el.get('id')
        pages.require(key not in ids, f'Duplicate active HTML id {key} on {url}')
        ids[key] = el
    for scope in doc.xpath(f'//*[@itemscope and @itemid and {active}]'):
        yield scope, microdata.value(scope, url), microdata.properties(scope, ids)


def microdata_edges(doc, url, principals):
    for _, subject, properties in microdata_scopes(doc, url):
        for prop, element in properties:
            key = schema_key(prop) or prop
            if key not in ROLES | {'acceptedAnswer', 'itemOffered', 'about'} and not (
                    subject in principals and key in IDENTITY):
                continue
            if 'itemscope' in element.attrib:
                pages.require(element.get('itemid'), f'Unnamed Microdata {key} on {url}')
            elif element.tag not in {'a', 'area', 'link', 'audio', 'embed', 'iframe',
                                     'img', 'source', 'track', 'video', 'object'}:
                # A literal that happens to look like a URL is not an entity link.
                continue
            yield subject, key, microdata.value(element, url)


def check_identity_fields(doc, url, principals, triples):
    """Detect extra or shadowed labels that the compact graph validator cannot see."""
    fields = {'name', 'alternateName', 'url', 'jobTitle', 'telephone', 'email', 'address',
              'honorificPrefix', 'givenName', 'familyName', 'additionalName'}
    links = {'hasCredential', 'hasCertification'}
    _, raw = pages.collect_nodes(pages.active_documents(doc), url)
    credentials = {v for s in principals for k in links
                   for v in relationships.refs(raw.get(s, {}), k)}
    credentials.update(v for s, p, kind, v, _ in triples
                       if s in principals and schema_key(p) in links and kind == 'IRI')
    subjects = principals | credentials
    expanded = defaultdict(set)
    for s, p, kind, _, lexical in triples:
        key = schema_key(p)
        if s in subjects and key in fields:
            pages.require(kind != 'blank node', f'Untraceable {key} for {s} on {url}')
            expanded[s, key].add(lexical)
    for subject in sorted(subjects):
        for key in sorted(fields):
            expected = relationships.refs(raw.get(subject, {}), key)
            pages.require(expected == expanded[subject, key],
                          f'Compact and expanded {key} disagree for {subject} on {url}')


def project(doc, url, *, triples=None):
    """Return roles, protected supporting facts, LD/MD answers and strict RDF role keys."""
    if triples is None:
        triples = list(statements(doc, url))
    types, addresses, names = defaultdict(set), defaultdict(set), defaultdict(set)
    principals = {pages.DOCTOR}
    for s, p, kind, value, lexical in triples:
        k = schema_key(p)
        if p == RDF_TYPE and kind == 'IRI' and schema_key(value):
            types[s].add(schema_key(value))
            if schema_key(value) == 'PhysiciansOffice' and isinstance(s, str):
                principals.add(s)
        elif s == pages.DOCTOR and k == 'practicesAt' and kind == 'IRI':
            principals.add(value)
        elif k == 'url' and kind != 'blank node':
            addresses[s].add(urljoin(url, lexical))
        elif k == 'name' and kind == 'literal' and isinstance(s, tuple):
            names[s].add(value)
    check_identity_fields(doc, url, principals, triples)
    roles, protected, ld, md, exact = set(), set(), set(), set(), set()
    for s, kinds in types.items():
        if isinstance(s, str) and any(t.endswith('Page') for t in kinds) and url in addresses.get(s, {s}):
            roles.add(('ld', s, 'pageURL', url))

    def supporting(s, k):
        return ((s in principals and k in IDENTITY | {OWL_SAME})
                or k == 'itemOffered' or (k == 'about' and 'Answer' in types.get(s, ())))

    for s, p, kind, value, lexical in triples:
        k = OWL_SAME if p == OWL_SAME else schema_key(p)
        if k == 'acceptedAnswer':
            pages.require(isinstance(s, str) and 'Question' in types[s] and kind == 'IRI',
                          f'Unresolved answer on {url} at {s}')
            ld.add((url, s, value))
        if not isinstance(s, str):
            # An anonymous service could otherwise assign care to either
            # principal while remaining invisible to a subject-keyed diff.
            pages.require(not (k in ROLES and value in principals),
                          f'Untraceable {k} attribution on {url}')
            continue
        if p == RDF_TYPE and s in principals and kind == 'IRI':
            protected.add(('ld', s, 'type', schema_key(value) or value))
            if s == pages.DOCTOR:
                pages.require(schema_key(value) not in {'Organization', 'MedicalOrganization',
                              'MedicalClinic', 'LocalBusiness', 'Hospital', 'PhysiciansOffice'},
                              f'Conflicting expanded physician type on {url}')
            else:
                pages.require(schema_key(value) not in {'Person', 'IndividualPhysician'},
                              f'Conflicting expanded practice type on {url}')
        if k in ROLES and kind == 'IRI':
            roles.add(('ld', s, k, value))
            exact.add((s, p, value))
        elif k == 'author' and kind == 'blank node':
            pages.require(names[value], f'Anonymous author without a name on {url}')
            for name in names[value]:
                protected.add(('ld', s, 'author.name', name))
        elif k in ROLES and kind == 'literal':
            protected.add(('ld', s, k, value))
        elif supporting(s, k):
            pages.require(kind != 'blank node', f'Untraceable {k} for {s} on {url}')
            protected.add(('ld', s, k, value))
        elif k in ROLES and kind == 'blank node':
            raise ValueError(f'Untraceable {k} on {url} at {s}')

    for s, k, value in microdata_edges(doc, url, principals):
        if k == 'acceptedAnswer':
            md.add((url, s, value))
        elif k in ROLES:
            roles.add(('md', s, k, value))
        elif supporting(s, k):
            protected.add(('md', s, k, value))
    return roles, protected, ld, md, exact
