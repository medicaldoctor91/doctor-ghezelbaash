"""Exercise the release gate on real dist and on semantic omissions."""
import json
from pathlib import Path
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
print('PASS: sealed reviewed dist; both semantic omissions rejected')
