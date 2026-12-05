"""Exercise the release gate on real dist and on semantic omissions."""
import json
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / '.github/scripts'))
from reviewed_website import validate_reviewed_website

root = Path(sys.argv[1])
commit = json.loads((root / 'release-provenance.json').read_bytes())['sourceCommit']
validate_reviewed_website(root, commit)
for field, message in [('evidenceBindings', 'Approved evidence bindings'), ('authorityAttribution', 'Physician attribution missing')]:
    with tempfile.TemporaryDirectory() as temporary:
        candidate = Path(temporary)
        fact = json.loads((root / 'fact-map.json').read_bytes())
        for row in fact['records']:
            if field == 'evidenceBindings':
                row[field] = []
            else:
                del row[field]
        (candidate / 'fact-map.json').write_text(json.dumps(fact))
        try:
            validate_reviewed_website(candidate, commit)
        except AssertionError as error:
            assert message in str(error), error
        else:
            raise AssertionError(f'Accepted missing {field}')
# Each exported representation must independently bind the current DOI to its archived commit.
for filename in ('doi-policy.json', 'release-provenance.json'):
    with tempfile.TemporaryDirectory() as temporary:
        candidate = Path(temporary)
        for required in ('fact-map.json', 'graph.jsonld', 'doi-policy.json', 'release-provenance.json'):
            shutil.copyfile(root / required, candidate / required)
        document = json.loads((candidate / filename).read_bytes())
        policy = document if filename == 'doi-policy.json' else document['doiPolicy']
        policy['currentArchive']['sourceCommit'] = 'ed767f6e6726e1453196e2ec2b312fcad00677e2'
        (candidate / filename).write_text(json.dumps(document))
        try:
            validate_reviewed_website(candidate, commit)
        except AssertionError as error:
            assert error.args[0][:2] == ('Published archive DOI/source mismatch', filename), error
        else:
            raise AssertionError(f'Accepted earlier archive source in {filename}')
print('PASS: sealed reviewed dist; missing evidence, missing attribution and stale archive pins rejected')
