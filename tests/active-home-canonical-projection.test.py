"""The Search profile and the unchanged full canonical RDF must both survive."""
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.github/scripts'))
from browser_projection import HEAD_PAYLOAD_BUDGET, require_current_home_profile_jsonld

dist = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'dist'
graph_path = dist / 'graph.jsonld'
html = (dist / 'index.html').read_bytes()
proof = require_current_home_profile_jsonld(graph_path, html)
assert proof['status'] == 'PASS' and proof['nodes'] == 1916
assert proof['profileGraphStorage'] == 'application/ld+json#homepage-profile-jsonld'
assert proof['canonicalGraphStorage'] == 'application/json#canonical-entity-graph'
assert proof['profileGraphEndByte'] < proof['canonicalGraphEndByte'] < HEAD_PAYLOAD_BUDGET

profile = re.search(rb'<script id="homepage-profile-jsonld" type="application/ld\+json">(.*?)</script>',
                    html, re.S)
full = re.search(rb'<script id="canonical-entity-graph" type="application/json">(.*?)</script>',
                 html, re.S)
assert profile and full


def reject(graph, candidate, reason):
    try:
        require_current_home_profile_jsonld(graph, candidate)
    except AssertionError as error:
        assert reason in str(error), (reason, str(error))
    else:
        raise AssertionError('Validator accepted a broken homepage: ' + reason)


modified = json.loads(graph_path.read_text())
modified['@graph'].pop()
with tempfile.TemporaryDirectory() as tmp:
    wrong = Path(tmp) / 'graph.jsonld'
    wrong.write_text(json.dumps(modified))
    reject(wrong, html, 'every original canonical entity')

cases = (
    (html.replace(b'</head>', profile[0] + b'</head>', 1), 'exactly one active ProfilePage'),
    (html.replace(full[0], full[0].replace(b'application/json', b'application/ld+json', 1)),
     'exactly one active ProfilePage'),
    (html.replace(full[0], b'').replace(b'</body>', full[0] + b'</body>', 1),
     'must stay in HEAD'),
    (html.replace(profile[0], b'').replace(full[0], full[0] + profile[0], 1),
     'must precede the complete canonical graph'),
    (html.replace(full[0], full[0].replace(b'>{', b'> {', 1)),
     'must use compact inline JSON encoding'),
    (html.replace(profile[0], profile[0].replace(b'/#saeed-ghezelbash', b'/#different-physician', 1)),
     'differs from canonical homepage identity'),
)
for candidate, reason in cases:
    assert candidate != html, reason
    reject(graph_path, candidate, reason)

print(json.dumps(proof))
