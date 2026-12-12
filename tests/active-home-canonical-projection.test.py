"""The Search profile and the unchanged full canonical RDF must both survive."""
from copy import deepcopy
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.github/scripts'))
from browser_projection import (
    PUBLIC_HOME_BYTES,
    require_current_active_head_jsonld,
    require_current_home_profile_jsonld,
    validate_home_html,
)

dist = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'dist'
graph_path = dist / 'graph.jsonld'
html = (dist / 'index.html').read_bytes()
proof = require_current_home_profile_jsonld(graph_path, html)
assert proof['status'] == 'PASS' and proof['nodes'] == 1916
assert proof['profileVariant'] == 'expanded'
assert proof['profileGraphStorage'] == 'application/ld+json#homepage-profile-jsonld'
assert proof['canonicalGraphStorage'] == '/graph.jsonld'
assert proof['profileGraphEndByte'] < proof['htmlBytes'] <= PUBLIC_HOME_BYTES

profile = re.search(rb'<script id="homepage-profile-jsonld" type="application/ld\+json">(.*?)</script>',
                    html, re.S)
assert profile and b'canonical-entity-graph' not in html
digest = proof['canonicalGraphSHA256'].encode()
assert digest in html
inert = b'<script id="canonical-entity-graph" type="application/json">{}</script>'


def reject(graph, candidate, reason):
    try:
        require_current_home_profile_jsonld(graph, candidate)
    except AssertionError as error:
        assert reason in str(error), (reason, str(error))
    else:
        raise AssertionError('Validator accepted a broken homepage: ' + reason)


def with_profile(document):
    encoded = json.dumps(document, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c').encode()
    return html.replace(profile[0], profile[0].replace(profile[1], encoded, 1), 1)


modified = json.loads(graph_path.read_text())
modified['@graph'].pop()
with tempfile.TemporaryDirectory() as tmp:
    wrong = Path(tmp) / 'graph.jsonld'
    wrong.write_text(json.dumps(modified))
    reject(wrong, html, 'External graph digest differs')
    shorter_digest = hashlib.sha256(wrong.read_bytes()).hexdigest().encode()
    reject(wrong, html.replace(digest, shorter_digest), 'complete canonical inventory')

cases = (
    (html.replace(b'</head>', profile[0] + b'</head>', 1), 'exactly one active ProfilePage'),
    (html.replace(b'</head>', inert + b'</head>'), 'must not contain an inert'),
    (html.replace(b'</body>', inert + b'</body>'), 'must not contain an inert'),
    (html.replace(digest, b'0'*64), 'External graph digest differs'),
    (html.replace(b'href="/graph.jsonld"', b'href="/unrelated.jsonld"'), 'typed graph discovery link'),
    (html + b' ' * (PUBLIC_HOME_BYTES - len(html) + 1), 'exceeds 500,000 UTF-8 bytes'),
    (html.replace(profile[0], b'').replace(b'</body>',profile[0]+b'</body>'), 'must be published in HEAD'),
    (html.replace(profile[0], profile[0].replace(b'/#saeed-ghezelbash', b'/#different-physician', 1)),
     'differs from canonical homepage identity'),
)
for candidate, reason in cases:
    assert candidate != html, reason
    reject(graph_path, candidate, reason)

profile_document = json.loads(profile[1])
minimal_profile = {key: profile_document[key] for key in ('@context', '@type', '@id', 'url')}
minimal_profile['mainEntity'] = {key: profile_document['mainEntity'][key] for key in ('@type', '@id', 'name')}
minimal_html = with_profile(minimal_profile)
assert validate_home_html(graph_path, html)['profileVariant'] == 'expanded'
reject(graph_path, minimal_html, 'differs from canonical homepage identity')

changed_identity_claims = (
    (('dateModified',), '2026-12-11T00:00:00Z'),
    (('isPartOf', 'publisher', '@id'), 'https://www.ghezelbaash.ir/#different-physician'),
    (('mainEntity', 'sameAs'), list(reversed(profile_document['mainEntity']['sameAs']))),
    (('mainEntity', 'workLocation', 'address', 'postalCode'), '0000000000'),
    (('mainEntity', 'workLocation', 'openingHoursSpecification'), []),
    (('mainEntity', 'workLocation', 'geo', 'latitude'), 0),
    (('mainEntity', 'subjectOf', 'description'), 'Shortened dataset description'),
    (('mainEntity', 'subjectOf', 'distribution', 0, 'encodingFormat'), 'text/turtle'),
    (('mainEntity', 'subjectOf', 'distribution'), profile_document['mainEntity']['subjectOf']['distribution'][:1]),
    (('mentions', 0, 'author'), {'@id': 'https://www.ghezelbaash.ir/#different-physician'}),
)
for claim_path, wrong_value in changed_identity_claims:
    wrong_profile = deepcopy(profile_document)
    claim = wrong_profile
    for key in claim_path[:-1]:
        claim = claim[key]
    claim[claim_path[-1]] = wrong_value
    reject(graph_path, with_profile(wrong_profile), 'differs from canonical homepage identity')

partial_profile = deepcopy(profile_document)
del partial_profile['isPartOf']
partial_html = with_profile(partial_profile)
reject(graph_path, partial_html, 'differs from canonical homepage identity')
try:
    validate_home_html(graph_path, partial_html)
except AssertionError as error:
    assert 'differs from canonical homepage identity' in str(error), str(error)
else:
    raise AssertionError('Generic validation accepted a partially modified current profile')

legacy_serializer = """
import fs from 'node:fs';
import {serializeHomepageIdentityGraph} from './src/lib/homepage-identity-jsonld.mjs';
import {projectHomeProfileJsonld} from './src/lib/home-graph-discovery.mjs';
import {serializeGoogleCompatibleCanonicalGraph} from './src/lib/jsonld.mjs';
const graph = JSON.parse(fs.readFileSync(0, 'utf8'));
const homepage=graph['@graph'].find(node=>node['@type']?.includes('ProfilePage')&&node['@id'].endsWith('/webpage'));
process.stdout.write(JSON.stringify({
    inertGraph:serializeHomepageIdentityGraph(graph),
    historicalProfile:projectHomeProfileJsonld(graph,new URL(homepage.url).origin),
    legacyGraph:serializeGoogleCompatibleCanonicalGraph(graph,{compactHomepageReferences:true}),
}));
"""
historical = json.loads(subprocess.check_output(['node', '--input-type=module', '-e', legacy_serializer],
                                                cwd=ROOT, input=graph_path.read_bytes(), timeout=60))
enriched_html = with_profile(historical['historicalProfile'])
historical_script = inert.replace(b'>{}', b'>' + historical['inertGraph'].encode())
for raw, variant in ((minimal_html, 'historical-minimal'), (enriched_html, 'historical-enriched'), (html, 'expanded')):
    restored = raw.replace(b'</head>', historical_script + b'</head>')
    reject(graph_path, restored, 'must not contain an inert')
    try:
        validate_home_html(graph_path, restored)
    except AssertionError as error:
        assert 'must not contain an inert' in str(error)
    else:
        raise AssertionError('An appended graph bypassed the public homepage checks')
    # The historical two-script format preceded the public home and digest.
    old = re.sub(rb'<meta name="canonical-graph-sha256"[^>]*>', b'', restored.replace(b' data-public-home', b''))
    assert validate_home_html(graph_path, old)['profileVariant'] == variant
reject(graph_path, enriched_html, 'differs from canonical homepage identity')
legacy_script = (b'<script id="canonical-entity-graph" type="application/ld+json">'
                 + historical['legacyGraph'].encode() + b'</script>')
legacy_html = html.replace(profile[0], legacy_script, 1)
legacy_proof = require_current_active_head_jsonld(graph_path, legacy_html)
assert legacy_proof['status'] == 'PASS' and legacy_proof['nodes'] == proof['nodes']
assert legacy_proof['canonicalGraphStorage'] == 'application/ld+json#canonical-entity-graph'
reject(graph_path, legacy_html, 'exactly one active ProfilePage')

print(json.dumps(proof))
