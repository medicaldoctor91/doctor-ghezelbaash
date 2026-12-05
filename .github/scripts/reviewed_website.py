"""Validate the sealed, physician-approved website payload before promotion."""
import hashlib
import json
from pathlib import Path


# https://zenodo.org/records/24354791/files/doi-policy.json
PUBLISHED_ARCHIVE_DOI = '10.5281/zenodo.24354791'
PUBLISHED_ARCHIVE_SOURCE = 'eafb138d596a91504ed0af66e2557f52848e36b6'


def validate_reviewed_website(root, source_commit):
    root = Path(root)
    fact = json.loads((root / 'fact-map.json').read_bytes())
    records = fact['records']
    approval = fact.get('physicianReview', {})
    pin = approval.get('approvedConfig', {})
    assert fact.get('enrichment', {}).get('distributionStatus') == 'physician-reviewed-current-distribution', 'Reviewed website build required'
    assert approval.get('approvalStatus') == 'physician-approved'
    assert len(records) == len({row['answerId'] for row in records}) == pin.get('answerCount') == 125
    physician = fact['canonicalEntity']
    for row in records:
        authority = row.get('authorityAttribution', {})
        assert row.get('physicianId') == physician and physician in authority.get('authorIds', []), ('Physician attribution missing', row['answerId'])
        assert row.get('annotationReviewConfigSha256') == pin['sha256']
    bindings = [(row, binding) for row in records for binding in row['evidenceBindings']]
    assert len(bindings) == len({(row['answerId'], b['sourceId'], b['supportedText']) for row, b in bindings}) == pin.get('evidenceBindingCount') == 31, 'Approved evidence bindings missing or duplicated'
    graph = json.loads((root / 'graph.jsonld').read_bytes())['@graph']
    graph_ids = {node['@id'] for node in graph}
    for row, binding in bindings:
        assert binding['sourceId'] in graph_ids and binding['supportedText'] in row['answer']
        assert binding['scope'] == 'specific-assertion-only' and binding['reviewStatus'] == 'physician-reviewed'
        assert binding['reviewedBy'] == physician and binding['reviewConfigSha256'] == pin['sha256']
    provenance = json.loads((root / 'release-provenance.json').read_bytes())
    assert provenance['sourceCommit'] == source_commit
    policy = json.loads((root / 'doi-policy.json').read_bytes())
    for name, document in [('doi-policy.json', policy), ('release-provenance.json', provenance['doiPolicy'])]:
        archive = document['currentArchive']
        assert (archive['doi'], archive['sourceCommit']) == (PUBLISHED_ARCHIVE_DOI, PUBLISHED_ARCHIVE_SOURCE), (
            'Published archive DOI/source mismatch', name, archive['doi'], archive['sourceCommit'])
    manifest = json.loads((root / 'integrity-manifest.json').read_bytes())['files']
    actual = {'/' + p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
    assert actual == {*manifest, '/integrity-manifest.json'}, 'Release inventory mismatch'
    for name, metadata in manifest.items():
        data = (root / name.lstrip('/')).read_bytes()
        assert len(data) == metadata['bytes'] and hashlib.sha256(data).hexdigest() == metadata['sha256'], ('Release bytes differ', name)


if __name__ == '__main__':
    import sys
    validate_reviewed_website(*sys.argv[1:])
