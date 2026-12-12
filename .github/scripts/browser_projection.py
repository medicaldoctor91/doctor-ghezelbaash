"""Validate the published homepage projection without weakening historical contracts.

Published historical archives retain their explicit delivery formats.
The current website puts a bounded ProfilePage in active JSON-LD and the
complete canonical RDF in the separately linked, digest-bound graph.jsonld.
"""
import json
import hashlib
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[2]
PUBLIC_HOME_BYTES = 500_000
CRAWL_PREFIX_BYTES = 2_000_000
HEADER_RESERVE_BYTES = 8_192
HEAD_PAYLOAD_BUDGET = CRAWL_PREFIX_BYTES - HEADER_RESERVE_BYTES - 32 * 1024
HOME_PROFILE_SCRIPT_ID = 'homepage-profile-jsonld'
MAX_SEARCH_BYTES = 128 * 1024
MAX_SEARCH_NODES = 512
MAX_EXPANDED_COPIES = 5_000
MAX_REFERENCE_DEPTH = 12

# This already published edition has an older bounded projection, not the
# earlier full-graph format. Its scientific and delivery sources are distinct.
# Authenticate the captured policy and exact historical projector bytes rather
# than applying today's projection rules to immutable historical HTML.
HISTORICAL_BOUNDED_PROJECTION = {
    'recordId': 23474664,
    'policySHA256': 'f33a4ad12e8cfe8b00f2bd791680568eae217cc6c645f23f8935b0e47d61f575',
    'scientificSource': 'ed767f6e6726e1453196e2ec2b312fcad00677e2',
    'deliverySource': '0f72c5e6ef832adef66d003069e3e3c189cf5079',
    'projectorFiles': {
        'src/lib/search-contract.mjs': '2de57acddb9ff8ca38b50e02b46fa66bd917a6e4047d83b5868d1ab59015294d',
        'src/lib/home-graph-discovery.mjs': 'ff749862447e29a151452d8b017871f89e08a0ec56da518ebec4856cd95be474',
    },
}
HISTORICAL_PROJECTIONS = {
    HISTORICAL_BOUNDED_PROJECTION['recordId']: HISTORICAL_BOUNDED_PROJECTION,
    23965042: {
        'recordId': 23965042,
        'policySHA256': '40838c2961b600868d0eb1b443f641f48931e10698d26aad5e27a77ea3797a0a',
        'scientificSource': '9ed3cc7a83f21482cce51cc4445755d2e3089680',
        'deliverySource': '9ed3cc7a83f21482cce51cc4445755d2e3089680',
        'profileModifiedAt': '2026-11-04T15:04:33Z',
        'projectorFiles': {
            'src/lib/search-contract.mjs': '8c856b5df0bfc2e9514ba4a21c73c341b960063fe192fd877f8e4dc741824c2d',
            'src/lib/home-graph-discovery.mjs': 'ff749862447e29a151452d8b017871f89e08a0ec56da518ebec4856cd95be474',
            'src/lib/physician-identity.mjs': '641bcd0fcdb1aea330c6fd0c20f057e451fde7b7481055314b0be7738d4bb1e0',
        },
    },
}


def _values(value):
    return value if isinstance(value, list) else [] if value is None else [value]


class _InlineDocuments(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=False)
        self.html = html
        self.line_offsets = [0]
        for line in html.splitlines(keepends=True):
            self.line_offsets.append(self.line_offsets[-1] + len(line))
        self.search = []
        self.canonical = []
        self.script_ids = []
        self.body_links = set()
        self.graph_digests = []
        self.graph_links = []
        self.inline_json = []
        self.public_home = False
        self.capture = None
        self.in_head = False
        self.in_body = False
        self.hidden_depth = 0
        self.visible_after_canonical = False
        self.canonical_seen = False

    def _byte_offset(self):
        line, col = self.getpos()
        return len(self.html[:self.line_offsets[line - 1] + col].encode())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'head':
            self.in_head = True
        if tag == 'body':
            self.in_body = True
        if tag == 'article' and 'data-public-home' in attrs:
            self.public_home = True
        if tag in {'script', 'style', 'template'}:
            self.hidden_depth += 1
        if tag == 'a' and self.in_body and not self.hidden_depth:
            href = attrs.get('href') or ''
            if href.startswith(('https://', 'http://')) or (href.startswith('/') and not href.startswith('//')):
                self.body_links.add(href)
        if self.in_head and not self.hidden_depth:
            if tag == 'meta' and attrs.get('name') == 'canonical-graph-sha256':
                self.graph_digests.append(attrs.get('content'))
            if tag == 'link' and attrs.get('href') == '/graph.jsonld':
                self.graph_links.append((attrs.get('rel'), attrs.get('type')))
        if tag == 'script' and attrs.get('type') == 'application/json':
            self.inline_json.append(attrs.get('id'))
        if tag != 'script':
            if self.canonical_seen and self.in_body and not self.hidden_depth and tag in {'img', 'video', 'iframe', 'input', 'button'}:
                self.visible_after_canonical = True
            return
        self.script_ids.append(attrs.get('id'))
        kind = ('search' if attrs.get('type') == 'application/ld+json' else
                'canonical' if attrs.get('type') == 'application/json' and attrs.get('id') == 'canonical-entity-graph' else None)
        if kind:
            self.capture = {'kind': kind, 'id': attrs.get('id'), 'text': '',
                            'start': self._byte_offset(), 'inHead': self.in_head,
                            'inBody': self.in_body}

    def handle_data(self, text):
        if self.capture is not None:
            self.capture['text'] += text
        elif self.canonical_seen and self.in_body and not self.hidden_depth and text.strip():
            self.visible_after_canonical = True

    def handle_entityref(self, name):
        self.handle_data('&' + name + ';')

    def handle_charref(self, name):
        self.handle_data('&#' + name + ';')

    def handle_endtag(self, tag):
        if tag == 'script' and self.capture is not None:
            item = self.capture
            item['end'] = self._byte_offset() + len('</script>')
            item['document'] = json.loads(item['text'])
            getattr(self, item['kind']).append(item)
            self.canonical_seen |= item['kind'] == 'canonical'
            self.capture = None
        if tag in {'script', 'style', 'template'}:
            self.hidden_depth = max(0, self.hidden_depth - 1)
        if tag == 'head':
            self.in_head = False
        if tag == 'body':
            self.in_body = False


def expected_home_search_projection(graph):
    """Run the same public projector against downloaded canonical data only."""
    script = """
import fs from 'node:fs';
import {projectHomeSearchGraph} from './src/lib/search-contract.mjs';
import {SOURCE} from './src/canonical/source.mjs';
const graph=JSON.parse(fs.readFileSync(0,'utf8'));
const homepage=graph['@graph'].find(n=>[n['@type']].flat().includes('ProfilePage')&&[n['@type']].flat().includes('MedicalWebPage'));
if(!homepage||typeof homepage.url!=='string')throw new Error('Canonical homepage identity missing');
process.stdout.write(JSON.stringify(projectHomeSearchGraph(graph,new URL(homepage.url).origin,{profileModifiedAt:SOURCE.profileMarkupModifiedAt})));
"""
    result = subprocess.run(['node', '--input-type=module', '-e', script], cwd=ROOT,
                            input=json.dumps(graph, ensure_ascii=False), text=True,
                            capture_output=True, check=True, timeout=30)
    return json.loads(result.stdout)


def expected_historical_home_search_projection(graph, policy):
    """Reproduce one authenticated historical contract without current SOURCE."""
    archive = policy['currentArchive']
    contract = HISTORICAL_PROJECTIONS.get(archive['recordId'])
    assert contract, 'Unrecognized captured historical projection policy'
    fingerprint = hashlib.sha256(json.dumps(policy, sort_keys=True, ensure_ascii=False,
                                           separators=(',', ':')).encode()).hexdigest()
    assert fingerprint == contract['policySHA256'], 'Unrecognized captured historical projection policy'
    assert archive['recordId'] == contract['recordId']
    assert archive['sourceCommit'] == contract['scientificSource']
    assert archive.get('deliverySourceCommit', archive['sourceCommit']) == contract['deliverySource']
    truth = {node['@id']: node for node in graph['@graph']}
    identifier_id = 'https://www.ghezelbaash.ir/identifier-dataset-zenodo-current-archive'
    identifier = truth.get(identifier_id, {})
    assert identifier.get('value') == archive['doi'] and identifier.get('url') == archive['url'], 'Historical graph archive binding differs'
    assert {'@id': identifier_id} in _values(truth[policy['canonicalDatasetIri']].get('identifier')), 'Historical Dataset archive identifier missing'
    snapshot = truth.get(archive['url'], {})
    assert snapshot.get('version') == archive['packagingVersion'], 'Historical graph packaging version differs'
    assert snapshot.get('prov:wasDerivedFrom') == {'@id': 'https://github.com/medicaldoctor91/doctor-ghezelbaash/tree/' + archive['sourceCommit']}, 'Historical graph source binding differs'
    with tempfile.TemporaryDirectory(prefix='captured-home-projector-') as folder:
        stage = Path(folder)
        for name, expected in contract['projectorFiles'].items():
            source = subprocess.check_output(['git', 'show', contract['deliverySource'] + ':' + name], cwd=ROOT)
            assert hashlib.sha256(source).hexdigest() == expected, 'Captured historical projector bytes differ'
            (stage / Path(name).name).write_bytes(source)
        script = """
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const {projectHomeSearchGraph}=await import(pathToFileURL(process.argv[1]));
const graph=JSON.parse(fs.readFileSync(0,'utf8'));
const homepage=graph['@graph'].find(n=>[n['@type']].flat().includes('ProfilePage')&&[n['@type']].flat().includes('MedicalWebPage'));
if(!homepage||typeof homepage.url!=='string')throw new Error('Historical canonical homepage identity missing');
process.stdout.write(JSON.stringify(projectHomeSearchGraph(graph,new URL(homepage.url).origin,{profileModifiedAt:process.argv[2]||undefined})));
"""
        result = subprocess.run(['node', '--input-type=module', '-e', script,
                                 str(stage / 'search-contract.mjs'), contract.get('profileModifiedAt', '')],
                                cwd=ROOT, input=json.dumps(graph, ensure_ascii=False), text=True,
                                capture_output=True, check=True, timeout=30)
    return json.loads(result.stdout)


def _structural_bounds(document, origin):
    graph = document.get('@graph')
    assert isinstance(graph, list) and graph, 'Search projection requires a nonempty @graph'
    assert len(graph) <= MAX_SEARCH_NODES, 'Search projection contains too many entities'
    nodes = {}
    for node in graph:
        assert isinstance(node, dict) and node.get('@id') and node.get('@type'), 'Search entity identity/type missing'
        assert node['@id'] not in nodes, 'Duplicate search entity identifiers'
        nodes[node['@id']] = node
    edges = {key: [] for key in nodes}

    def references(value):
        if isinstance(value, list):
            return [ref for item in value for ref in references(item)]
        if not isinstance(value, dict):
            return []
        refs = [value['@id']] if '@id' in value else []
        for key, child in value.items():
            if key not in {'@id', '@context'}:
                refs.extend(references(child))
        return refs

    for key, node in nodes.items():
        for prop, value in node.items():
            if prop in {'@id', '@context'}:
                continue
            for target in references(value):
                if target in nodes:
                    edges[key].append(target)
                else:
                    assert not target.startswith(origin + '/'), ('Unresolved local search identity', target)
    active, memo = set(), {}

    def cost(key):
        assert key not in active, ('Cyclic search reference', key)
        if key in memo:
            return memo[key]
        active.add(key)
        children = [cost(target) for target in edges[key]]
        active.remove(key)
        depth = 1 + max((item[1] for item in children), default=0)
        copies = 1 + sum(item[0] for item in children)
        assert depth <= MAX_REFERENCE_DEPTH, 'Search reference depth exceeds bound'
        assert copies <= MAX_EXPANDED_COPIES, 'Search reference expansion exceeds bound'
        memo[key] = copies, depth
        return memo[key]

    for key in nodes:
        cost(key)
    total = sum(item[0] for item in memo.values())
    assert total <= MAX_EXPANDED_COPIES, 'Combined search reference expansion exceeds bound'
    return nodes, {'nodes': len(nodes), 'structuralEdges': sum(map(len, edges.values())),
                   'expandedCopies': total, 'referenceDepth': max(item[1] for item in memo.values())}


def _localized(value):
    if isinstance(value, list) and any(isinstance(item, dict) and '@value' in item for item in value):
        preferred = next((item for item in value if isinstance(item, dict) and item.get('@language') in {'fa', 'fa-IR'}), value[0])
        return preferred.get('@value', preferred) if isinstance(preferred, dict) else preferred
    if isinstance(value, dict) and '@value' in value:
        return value['@value']
    return value


def _preserved_identity_claims(graph, nodes, origin):
    canonical = {node['@id']: node for node in graph['@graph']}
    home_id, person_id = origin + '/webpage', origin + '/#saeed-ghezelbash'
    clinic_id = origin + '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah'
    home, person, clinic = (nodes.get(key) for key in [home_id, person_id, clinic_id])
    assert home and {'ProfilePage', 'MedicalWebPage'} <= set(_values(home.get('@type'))), 'Homepage profile/medical architecture missing'
    assert home.get('mainEntity', {}).get('@id') == person_id, 'Homepage mainEntity must identify the physician'
    assert person and 'Person' in _values(person.get('@type')) and person.get('name'), 'Homepage physician is not typed and named'
    assert clinic and 'LocalBusiness' in _values(clinic.get('@type')), 'Canonical clinic identity missing'
    for entity in [person_id, clinic_id]:
        original, actual = canonical[entity], nodes[entity]
        for key in ['name', 'description', 'disambiguatingDescription', 'jobTitle', 'telephone', 'email', 'sameAs']:
            if key in original:
                assert _localized(actual.get(key)) == _localized(original[key]), ('Identity claim changed or omitted', entity, key)
        address_id = original.get('address', {}).get('@id')
        if address_id:
            assert actual.get('address', {}).get('@id') == address_id and address_id in nodes, ('Address identity missing', entity)
            for key in ['streetAddress', 'addressLocality', 'addressRegion', 'addressCountry', 'postalCode']:
                if key in canonical[address_id]:
                    assert _localized(nodes[address_id].get(key)) == _localized(canonical[address_id][key]), ('Address claim changed', key)
    original_person = canonical[person_id]
    if original_person.get('hasCredential'):
        assert {item['@id'] for item in _values(person.get('hasCredential'))} == {item['@id'] for item in _values(original_person['hasCredential'])}, 'Physician credential identities changed'
    for entity in [person_id, clinic_id]:
        actual_image_urls = set(item if isinstance(item, str) else canonical.get(item.get('@id'), item).get('contentUrl')
                                for item in _values(nodes[entity].get('image')))
        for ref in _values(canonical[entity].get('image')):
            if isinstance(ref, str):
                assert ref in actual_image_urls, ('Published image URL missing', entity, ref)
                continue
            image_id = ref['@id']
            original = canonical[image_id]
            assert original.get('contentUrl') in actual_image_urls, ('Published image missing', entity, image_id)
            assert image_id in nodes and 'ImageObject' in _values(nodes[image_id].get('@type')), ('Licensed image identity missing', image_id)
            for key in ['contentUrl', 'encodingFormat', 'creator', 'copyrightNotice', 'creditText', 'license', 'acquireLicensePage']:
                if key in original:
                    assert _localized(nodes[image_id].get(key)) == _localized(original[key]), ('Licensed image claim changed', image_id, key)


def validate_home_projection(graph_path, blocks, html, *, allow_legacy_full_graph=False, historical_policy=None):
    graph = json.loads(Path(graph_path).read_text())
    ids = {node['@id'] for node in graph['@graph']}
    assert len(ids) == len(graph['@graph']), 'Duplicate canonical entity identifiers'
    parser = _InlineDocuments(html.decode() if isinstance(html, bytes) else html)
    parser.feed(parser.html)
    assert len(blocks) == 1 and len(parser.search) == 1, 'Homepage must contain one recognized search JSON-LD document'
    assert [item['document'] for item in parser.search] == blocks, 'Parsed homepage search JSON-LD differs from supplied blocks'
    full = parser.search[0]
    if full['id'] == HOME_PROFILE_SCRIPT_ID:
        assert not allow_legacy_full_graph and historical_policy is None, (
            'Archived formats require their original projection contract')
        # Appending an old graph to a public home cannot switch the validator
        # to an earlier delivery format and bypass the whole-document budget.
        historical = bool(parser.canonical) and not (parser.public_home or parser.graph_digests)
        return _validate_current_home_profile_jsonld(
            graph, parser, graph_sha256=hashlib.sha256(Path(graph_path).read_bytes()).hexdigest(),
            allow_historical=historical)
    # Preserve the earlier active and archived formats in their existing checks.
    if full['id'] == 'canonical-entity-graph':
        assert historical_policy is None, 'Archived formats require their original projection contract'
        assert not parser.canonical, 'Duplicate inert canonical graph alongside the active graph'
        assert full['inHead'] and not full['inBody'], 'Full RDF graph must be published in HEAD'
        assert full['document'] == graph, 'Full homepage JSON-LD differs from graph.jsonld'
        html_text = parser.html
        assert '<head' in html_text and '</head>' in html_text and '<body' in html_text, 'HTML boundaries missing'
        head_close = len(html_text[:html_text.index('</head>')].encode('utf-8'))
        body_open = len(html_text[:html_text.index('<body')].encode('utf-8'))
        title_open = html_text.find('<title>')
        assert title_open > 0 and full['start'] < len(html_text[:title_open].encode('utf-8')), 'Full graph must precede TITLE'
        assert full['end'] < head_close and full['end'] < body_open, 'Full graph must finish before the body'
        assert full['end'] + 4_096 < CRAWL_PREFIX_BYTES, 'Full graph must fit within 2 MB while retaining >4 kB exact-byte reserve'
        homepage = next((node for node in graph['@graph'] if {'ProfilePage', 'MedicalWebPage'} <= set(_values(node.get('@type')))), None)
        person = next((node for node in graph['@graph'] if node.get('@id') == 'https://www.ghezelbaash.ir/#saeed-ghezelbash'), None)
        assert homepage and homepage.get('mainEntity', {}).get('@id') == person['@id'], 'Homepage identity does not lead to physician'
        assert person and 'Person' in _values(person.get('@type')), 'Canonical physician identity missing'
        return {'status': 'PASS', 'nodes': len(ids), 'htmlBytes': len(html_text.encode('utf-8')),
                'completeCanonicalGraph': True, 'canonicalGraphStorage': 'application/ld+json#canonical-entity-graph',
                'canonicalGraphEndByte': full['end'], 'crawlPrefixBytes': CRAWL_PREFIX_BYTES,
                'criticalReserveBytes': CRAWL_PREFIX_BYTES - full['end']}
    if allow_legacy_full_graph and not parser.canonical:
        assert blocks[0] == graph, 'Historical homepage inline graph differs from the complete canonical graph'
        return {'status': 'PASS', 'nodes': len(ids), 'htmlBytes': len(parser.html.encode()),
                'completeCanonicalGraph': True, 'canonicalGraphStorage': 'legacy application/ld+json',
                'historicalFormatExplicitlyAllowed': True}
    assert len(parser.canonical) == 1, 'Homepage must preserve one inert canonical-entity-graph'
    canonical = parser.canonical[0]
    assert canonical['document'] == graph, 'Preserved homepage canonical graph differs from graph.jsonld'
    assert canonical['inBody'] and not canonical['inHead'], 'Preserved canonical graph must be in the body'
    assert not parser.visible_after_canonical, 'Preserved canonical graph must follow visible page content'
    search = parser.search[0]
    assert search['id'] == 'schema-core-mainentity' and search['inHead'], 'Recognized search JSON-LD must be in the head'
    assert max(search['end'], canonical['start']) + HEADER_RESERVE_BYTES < CRAWL_PREFIX_BYTES, 'Search schema and visible content must precede the 2 MB crawl boundary including the header reserve'
    assert len(search['text'].encode()) <= MAX_SEARCH_BYTES, 'Recognized search JSON-LD exceeds size bound'
    home = next((node for node in graph['@graph'] if {'ProfilePage', 'MedicalWebPage'} <= set(_values(node.get('@type')))), None)
    assert home and isinstance(home.get('url'), str), 'Canonical homepage identity missing'
    from urllib.parse import urlsplit
    parsed = urlsplit(home['url'])
    origin = parsed.scheme + '://' + parsed.netloc
    nodes, bounds = _structural_bounds(blocks[0], origin)
    _preserved_identity_claims(graph, nodes, origin)
    if historical_policy is not None:
        assert allow_legacy_full_graph, 'Historical projection requires explicit archive context'
    captured_historical = (historical_policy is not None and
                           HISTORICAL_PROJECTIONS.get(historical_policy.get('currentArchive', {}).get('recordId')))
    if captured_historical:
        expected = expected_historical_home_search_projection(graph, historical_policy)
    else:
        expected = expected_home_search_projection(graph)
    assert blocks[0] == expected, 'Homepage search document differs from the canonical search projection'
    return {'status': 'PASS', **bounds, 'htmlBytes': len(parser.html.encode()), 'completeCanonicalGraph': True,
            'canonicalGraphStorage': 'application/json#canonical-entity-graph', 'canonicalNodes': len(ids),
            'recognizedSearchBytes': len(search['text'].encode()), 'recognizedSearchEndByte': search['end'],
            'visibleContentPrefixEndByte': canonical['start'], 'headerReserveBytes': HEADER_RESERVE_BYTES,
            'criticalPrefixIncludingHeaderReserveBytes': max(search['end'], canonical['start']) + HEADER_RESERVE_BYTES,
            'crawlPrefixBytes': CRAWL_PREFIX_BYTES,
            **({'historicalProjectionDeliverySource': captured_historical['deliverySource']}
               if captured_historical else {})}


def validate_home_html(graph_path, html):
    """Validate a restored candidate directly, without trusting saved reports."""
    parser = _InlineDocuments(html.decode() if isinstance(html, bytes) else html)
    parser.feed(parser.html)
    return validate_home_projection(graph_path, [item['document'] for item in parser.search], html)

def require_current_google_compatible_projection(graph_path, html):
    """Fail-closed Google search boundary; all source RDF still survives verbatim.

    Unlike the historical bounded projector, the homepage search boundary may
    intentionally omit low-priority clinic contact details. Those details are
    still required unchanged in the canonical JSON data and graph.jsonld.
    """
    import re

    payload = html if isinstance(html, bytes) else html.encode('utf8')
    parser = _InlineDocuments(payload.decode('utf8'))
    parser.feed(parser.html)
    graph = json.loads(Path(graph_path).read_text())
    nodes = graph['@graph']
    identifiers = [node['@id'] for node in nodes]
    assert len(identifiers) == len(set(identifiers)) and len(nodes) >= 1900
    assert len(parser.search) == 1 and len(parser.canonical) == 1, (
        'One bounded Google JSON-LD and one complete inert RDF document required')

    search = parser.search[0]
    full = parser.canonical[0]
    assert search['id'] == 'schema-core-mainentity' and search['inHead'] and not search['inBody']
    assert full['id'] == 'canonical-entity-graph' and full['inBody'] and not full['inHead']
    assert not parser.visible_after_canonical, 'Full RDF must follow visible content'
    assert full['document'] == graph, 'Canonical embedded RDF differs from graph.jsonld'
    assert search['document']['@context'] == 'https://schema.org'
    assert len(search['text'].encode('utf8')) <= MAX_SEARCH_BYTES
    assert search['document'] == expected_home_search_projection(graph), (
        'Google search projection is not deterministic from the canonical graph')

    origin = 'https://www.ghezelbaash.ir'
    physician_id = origin + '/#saeed-ghezelbash'
    home_id = origin + '/webpage'
    search_nodes = {node['@id']: node for node in search['document']['@graph']}
    home = search_nodes[home_id]
    person = search_nodes[physician_id]
    assert home['mainEntity']['@id'] == physician_id
    assert 'ProfilePage' in _values(home.get('@type'))
    assert 'Person' in _values(person.get('@type'))
    canonical_nodes = {node['@id']: node for node in nodes}
    assert home_id in canonical_nodes and physician_id in canonical_nodes
    assert canonical_nodes[home_id]['mainEntity']['@id'] == physician_id

    main = re.search(rb'<main\b', payload, re.I)
    h1 = re.search(rb'<h1\b', payload, re.I)
    assert main and h1, 'Primary visible content missing'
    search_prefix = search['end']
    visible_prefix = max(main.start(), h1.start())
    boundary = max(search_prefix, visible_prefix) + HEADER_RESERVE_BYTES
    assert boundary < CRAWL_PREFIX_BYTES - 50_000, (
        'Googlebot must see heading and Search JSON-LD before the 2MB boundary')
    assert full['start'] > h1.start(), 'Full RDF should follow visible physician H1'
    return {
        'status': 'PASS', 'nodes': len(nodes),
        'canonicalGraphStorage': 'application/json#canonical-entity-graph',
        'canonicalNodes': len(nodes), 'recognizedSearchEndByte': search_prefix,
        'visibleContentPrefixEndByte': visible_prefix,
        'criticalPrefixIncludingHeaderReserveBytes': boundary,
        'crawlPrefixBytes': CRAWL_PREFIX_BYTES,
        'htmlBytes': len(payload),
        'fullRdfEndByte': full['end'],
    }



def _require_full_rdf_serialization(original, embedded, *, inline=None, legacy_active=False):
    originals={node['@id'] for node in original['@graph']}
    embedded_ids={node['@id'] for node in embedded['@graph']}
    assert len(originals)==len(original['@graph'])>=1900
    assert len(embedded_ids)==len(embedded['@graph']) and embedded_ids==originals, (
        'Embedded RDF must include every original canonical entity exactly once')
    assert original['@context'].get('@vocab')=='https://schema.org/'
    iri_terms=[
      'image','url','sameAs','contentUrl','serviceUrl','dayOfWeek',
      'additionalType','codeRepository','target','hasMap','license',
      'measuredProperty','procedureType','thumbnailUrl','acquireLicensePage',
      'eventAttendanceMode','isBasedOn','inDefinedTermSet'
    ]
    for key in iri_terms:
        assert original['@context'].get(key)=={'@type':'@id'},key
        assert key not in embedded['@context'],'Coercion reintroduced: '+key
    script = """
import fs from 'node:fs';
import {serializeHomepageIdentityGraph} from './src/lib/homepage-identity-jsonld.mjs';
import {serializeGoogleCompatibleCanonicalGraph,serializeInlineJsonLd} from './src/lib/jsonld.mjs';
const {graph,inline,legacyActive}=JSON.parse(fs.readFileSync(0,'utf8'));
const expected = legacyActive
  ? serializeGoogleCompatibleCanonicalGraph(graph,{compactHomepageReferences:true})
  : serializeHomepageIdentityGraph(graph);
process.stdout.write(JSON.stringify({
  expected: JSON.parse(expected),
  compact: inline === null || serializeInlineJsonLd(JSON.parse(inline)) === inline,
}));
"""
    expected=subprocess.run(['node','--input-type=module','-e',script],cwd=ROOT,
                            input=json.dumps({'graph': original, 'inline': inline, 'legacyActive': legacy_active},
                                             ensure_ascii=False),text=True,
                            capture_output=True,check=True,timeout=60)
    verification = json.loads(expected.stdout)
    # The standalone writer can reorder provenance keys when it makes the
    # `at` alias. Compare structure across formats, and encoding within HEAD.
    assert embedded == verification['expected'], (
        'Embedded full graph differs from deterministic lossless RDF serializer')
    assert verification['compact'], 'Embedded full RDF must use compact inline JSON encoding'


def require_current_full_semantic_jsonld(graph_path, html):
    """Preserve the strict one-active-script check for the original active-graph release."""
    payload = html if isinstance(html,bytes) else html.encode('utf8')
    parser = _InlineDocuments(payload.decode('utf8'))
    parser.feed(parser.html)
    assert len(parser.search)==1 and not parser.canonical, (
        'Homepage must contain exactly one active full RDF JSON-LD script')
    full=parser.search[0]
    assert full['id']=='canonical-entity-graph' and full['inHead'] and not full['inBody']
    assert full['end'] < CRAWL_PREFIX_BYTES, 'Full RDF falls outside the Googlebot 2MB retrieval window'
    assert full['end'] < payload.index(b'</head>'), 'Complete JSON-LD must precede visible HTML'
    for marker in (b'<title>', b'<meta name="description"', b'<link rel="canonical"'):
        assert 0 < payload.index(marker) < full['start'], 'Essential page metadata must precede the graph'
    assert payload.index(b'<body') > full['end'], 'RDF must be received before text'
    assert b'<script id="schema-core-mainentity" type="application/ld+json">' not in payload, (
        'Partial profile projection may not replace complete active graph')
    original = json.loads(Path(graph_path).read_text())
    _require_full_rdf_serialization(original, full['document'], legacy_active=True)
    return {'status':'PASS','nodes':len(original['@graph']),
            'canonicalGraphStorage':'application/ld+json#canonical-entity-graph',
            'canonicalGraphEndByte':full['end'],
            'criticalReserveBytes':CRAWL_PREFIX_BYTES-full['end'],
            'htmlBytes':len(payload),'crawlPrefixBytes':CRAWL_PREFIX_BYTES}


def require_current_active_head_jsonld(graph_path, html):
    """Apply the original 1.3.6 active-graph release gate without accepting later variants."""
    proof = require_current_full_semantic_jsonld(graph_path, html)
    assert proof['status'] == 'PASS', 'Current homepage projection failed'
    assert proof['canonicalGraphStorage'] == 'application/ld+json#canonical-entity-graph', (
        '1.3.6 MUST publish the full active canonical graph in HEAD, not a legacy inert projection')
    assert proof['canonicalGraphEndByte'] + 4_096 < CRAWL_PREFIX_BYTES, (
        '1.3.6 full JSON-LD overran the 2 MB HTML-first budget')
    return proof


def _enriched_home_profile(nodes, home, person, minimal):
    """Independently select the reviewed claims from canonical RDF nodes."""
    origin = home['url'].rstrip('/')
    person_id = person['@id']
    physician = {'@id': person_id}
    clinic_id = origin + '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah'
    dataset_id = origin + '/graph.jsonld/dataset'
    download_id = origin + '/graph.jsonld/download'

    def require_ref(node, key, target):
        assert {'@id': target} in _values(node.get(key)), ('Missing canonical reference', key, target)

    website = nodes[origin + '/website']
    image = nodes[home['image']['@id']]
    clinic = nodes[clinic_id]
    address = nodes[clinic['address']['@id']]
    dataset = nodes[dataset_id]
    download = nodes[download_id]
    require_ref(home, 'isPartOf', website['@id'])
    require_ref(website, 'publisher', person_id)
    require_ref(person, 'image', image['@id'])
    require_ref(person, 'owns', clinic_id)
    require_ref(person, 'workLocation', clinic_id)
    require_ref(clinic, 'owner', person_id)
    require_ref(person, 'subjectOf', dataset_id)
    require_ref(dataset, 'creator', person_id)
    require_ref(dataset, 'distribution', download_id)
    assert website['@type'] == 'WebSite'
    assert image['encodingFormat'] == 'image/jpeg'
    assert {'PhysiciansOffice', 'LocalBusiness'} <= set(_values(clinic['@type']))
    assert address['@type'] == 'PostalAddress'
    assert 'Dataset' in _values(dataset['@type']) and 'DataDownload' in _values(download['@type'])

    names = ['Mohammad Saeed Ghezelbash', 'Saeed Ghezelbash']
    assert all(name in person['alternateName'] for name in names)
    same_as = []
    for prefix in ('https://membersearch.irimc.org/member/profile?',
                   'https://orcid.org/', 'https://www.wikidata.org/entity/'):
        matches = [url for url in person['sameAs'] if url.startswith(prefix)]
        assert len(matches) == 1, ('Canonical identity link is missing or ambiguous', prefix)
        same_as.append(matches[0])

    return {
        **minimal,
        'isPartOf': {
            '@id': website['@id'], '@type': 'WebSite',
            'name': _localized(website['name']), 'url': website['url'],
            'publisher': physician, 'alternateName': website['alternateName'],
        },
        'mainEntity': {
            **minimal['mainEntity'],
            'url': person['url'], 'alternateName': names, 'image': image['contentUrl'],
            'sameAs': same_as, 'owns': {'@id': clinic_id},
            'workLocation': {
                '@id': clinic_id, '@type': clinic['@type'],
                'name': _localized(clinic['name']), 'url': clinic['url'],
                'telephone': clinic['telephone'], 'owner': physician,
                'address': {key: _localized(address[key]) for key in (
                    '@id', '@type', 'streetAddress', 'addressLocality', 'addressRegion',
                    'postalCode', 'addressCountry',
                )},
            },
            'subjectOf': {
                '@id': dataset_id, '@type': 'Dataset',
                'name': _localized(dataset['name']), 'description': _localized(dataset['description']),
                'url': dataset['url'], 'creator': physician, 'license': dataset['license'],
                'distribution': {
                    '@id': download_id, '@type': 'DataDownload',
                    'contentUrl': download['contentUrl'], 'encodingFormat': download['encodingFormat'],
                },
            },
        },
    }


def _expand_home_profile(nodes, home, physician, profile, links):
    """Compare the additional active claims against authored nodes and body links."""
    person, site = profile['mainEntity'], profile['isPartOf']
    practice, dataset = person['workLocation'], person['subjectOf']
    clinic = nodes[practice['@id']]
    canonical_dataset = nodes[dataset['@id']]

    def select(node, keys):
        return {key: node[key] for key in keys if key in node}

    def resolve(refs):
        for ref in _values(refs):
            node = nodes.get(ref['@id'])
            if node is not None:
                yield node

    def identifiers(refs):
        return [select(node, ('@id', '@type', 'name', 'propertyID', 'value', 'url'))
                for node in resolve(refs) if node['@type'] == 'PropertyValue']

    def literal(value):
        return value.get('@value', value) if isinstance(value, dict) else value

    def linked(url):
        return isinstance(url, str) and urljoin(home['url'], url) in links

    profile.update(select(home, ('name', 'description', 'inLanguage')))
    date_modified = home.get('dateModified')
    datetime_types = {'xsd:dateTime', 'http://www.w3.org/2001/XMLSchema#dateTime'}
    if isinstance(date_modified, dict) and date_modified.get('@type') in datetime_types:
        profile['dateModified'] = literal(date_modified)
    site.update(select(nodes[site['@id']], ('inLanguage',)))
    for key in ('givenName', 'familyName', 'honorificPrefix', 'jobTitle'):
        persian = next((value['@value'] for value in _values(physician.get(key))
                        if isinstance(value, dict) and value.get('@language') == 'fa'), None)
        if persian is not None:
            person[key] = persian
    for key in ('alternateName', 'sameAs'):
        person[key] = list(dict.fromkeys([*person[key], *physician[key]]))
    person.update(description=home['description'], knowsLanguage=physician['knowsLanguage'],
                  identifier=identifiers(physician.get('identifier')))
    for credential in resolve(physician.get('hasCredential')):
        if credential['@id'] == home['url'] + 'credential-doctor-of-medicine':
            person['hasCredential'] = {**select(credential, ('@id', '@type')),
                                       'name': _localized(credential['name'])}
            break

    geo = nodes[clinic['geo']['@id']]
    latitude, longitude = (float(literal(geo[key])) for key in ('latitude', 'longitude'))
    assert abs(latitude) <= 90 and abs(longitude) <= 180, 'Invalid canonical practice coordinates'
    practice.update({
        **select(clinic, ('email', 'openingHours')),
        'geo': {**select(geo, ('@id', '@type')), 'latitude': latitude, 'longitude': longitude},
        'openingHoursSpecification': [
            select(node, ('@id', '@type', 'dayOfWeek', 'opens', 'closes'))
            for node in resolve(clinic.get('openingHoursSpecification'))
        ],
        'hasMap': [url for url in _values(clinic.get('hasMap')) if linked(url)],
        'identifier': identifiers(clinic.get('identifier')),
    })

    graph_download = dataset['distribution']
    assert linked(graph_download['contentUrl']), 'The canonical Dataset download must be linked in the homepage body'
    dataset.update(select(canonical_dataset, ('version', 'isAccessibleForFree', 'alternateName', 'inLanguage')))
    dataset['distribution'] = [graph_download, *(
        {**select(node, ('@id', 'name', 'contentUrl', 'encodingFormat')), '@type': 'DataDownload'}
        for node in resolve(canonical_dataset.get('distribution'))
        if node['@id'] != graph_download['@id'] and 'DataDownload' in _values(node.get('@type'))
        and isinstance(node.get('contentUrl'), str) and node['contentUrl'].startswith(home['url'])
        and isinstance(node.get('encodingFormat'), str) and linked(node['contentUrl'])
    )]
    profile['mentions'] = [
        {**select(node, ('@id', '@type', 'name', 'headline', 'url', 'sameAs', 'author')),
         **({'datePublished': literal(node['datePublished'])} if 'datePublished' in node else {}),
         'identifier': identifiers(node.get('identifier'))}
        for node in nodes.values()
        if 'ScholarlyArticle' in _values(node.get('@type'))
        and {'@id': person['@id']} in _values(node.get('author'))
        and any(isinstance(url, str) and url.startswith('https://pubmed.ncbi.nlm.nih.gov/') and linked(url)
                for url in _values(node.get('sameAs')))
    ]
    return profile


def _validate_current_home_profile_jsonld(graph, parser, *, graph_sha256, allow_historical=False):
    payload = parser.html.encode('utf-8')
    assert len(parser.search) == 1 and parser.script_ids.count(HOME_PROFILE_SCRIPT_ID) == 1, (
        'Homepage must contain exactly one active ProfilePage JSON-LD script')
    profile = parser.search[0]
    assert profile['id'] == HOME_PROFILE_SCRIPT_ID and profile['inHead'] and not profile['inBody'], (
        'The Google ProfilePage must be published in HEAD with its canonical script ID')
    assert profile['end'] <= payload.find(b'</head>') < payload.find(b'<body'), (
        'The active profile must finish before the body')
    if allow_historical:
        assert len(parser.canonical) == 1 and parser.script_ids.count('canonical-entity-graph') == 1, (
            'Historical profile must contain one inert canonical-entity-graph script')
        full = parser.canonical[0]
        assert full['inHead'] and not full['inBody'], 'The inert canonical-entity-graph must stay in HEAD'
        assert profile['end'] <= full['start'], 'The Google ProfilePage must precede the complete canonical graph'
        assert full['end'] < HEAD_PAYLOAD_BUDGET, 'The complete canonical graph must fit the homepage byte budget'
        assert full['end'] <= payload.find(b'</head>'), 'Both scripts must finish before the body'
    else:
        assert not parser.inline_json and 'canonical-entity-graph' not in parser.script_ids, (
            'Public home must not contain an inert canonical graph or other inline JSON')
        assert len(payload) <= PUBLIC_HOME_BYTES, 'Public homepage exceeds 500,000 UTF-8 bytes'
        assert parser.graph_links == [('describedby', 'application/ld+json')], (
            'Missing or invalid typed graph discovery link')
        assert parser.graph_digests == [graph_sha256], 'External graph digest differs from graph.jsonld'
        assert len(graph['@graph']) >= 1916 and graph['@context'].get('@vocab') == 'https://schema.org/', (
            'The external graph must retain the complete canonical inventory')
    for marker in (b'<title>', b'<meta name="description"', b'<link rel="canonical"'):
        assert 0 < payload.find(marker) < profile['start'], 'Essential page metadata must precede the scripts'

    nodes = {node['@id']: node for node in graph['@graph']}
    assert len(nodes) == len(graph['@graph']), 'Duplicate canonical entity identifiers'
    home = next((node for node in nodes.values()
                 if {'ProfilePage', 'MedicalWebPage'} <= set(_values(node.get('@type')))), None)
    assert home and isinstance(home.get('url'), str), 'Canonical homepage identity missing'
    person_id = home.get('mainEntity', {}).get('@id')
    person = nodes.get(person_id)
    assert person and 'Person' in _values(person.get('@type')), 'Canonical homepage physician missing'
    name = _localized(person.get('name'))
    assert isinstance(name, str) and name.strip(), 'Canonical physician display name missing'
    minimal_profile = {
        '@context': 'https://schema.org', '@type': 'ProfilePage',
        '@id': home['@id'], 'url': home['url'],
        'mainEntity': {'@type': 'Person', '@id': person_id, 'name': name},
    }
    if allow_historical and profile['document'] == minimal_profile:
        variant = 'historical-minimal'
    else:
        expected = _enriched_home_profile(nodes, home, person, minimal_profile)
        if allow_historical and profile['document'] == expected:
            variant = 'historical-enriched'
        else:
            links = {urljoin(home['url'], href) for href in parser.body_links}
            expected = _expand_home_profile(nodes, home, person, expected, links)
            assert profile['document'] == expected, 'Google ProfilePage differs from canonical homepage identity'
            variant = 'expanded'
    if allow_historical:
        _require_full_rdf_serialization(graph, full['document'], inline=full['text'])
        delivery = dict(canonicalGraphStorage='application/json#canonical-entity-graph',
                        canonicalGraphEndByte=full['end'], criticalReserveBytes=CRAWL_PREFIX_BYTES - full['end'])
    else:
        delivery = dict(canonicalGraphStorage='/graph.jsonld', canonicalGraphSHA256=graph_sha256,
                        criticalReserveBytes=PUBLIC_HOME_BYTES - len(payload), htmlBudgetBytes=PUBLIC_HOME_BYTES)
    return {
        'status': 'PASS', 'nodes': len(nodes),
        'profileVariant': variant,
        'profileGraphStorage': 'application/ld+json#' + HOME_PROFILE_SCRIPT_ID,
        'profileGraphEndByte': profile['end'],
        **delivery,
        'htmlBytes': len(payload), 'crawlPrefixBytes': CRAWL_PREFIX_BYTES,
    }


def require_current_home_profile_jsonld(graph_path, html):
    """Require the current Search profile and an authenticated external graph, never legacy inline storage."""
    parser = _InlineDocuments(html.decode('utf-8') if isinstance(html, bytes) else html)
    parser.feed(parser.html)
    raw = Path(graph_path).read_bytes()
    return _validate_current_home_profile_jsonld(json.loads(raw), parser, graph_sha256=hashlib.sha256(raw).hexdigest())
