"""Reject known misleading current-release assertions in final candidate bytes."""
import json,hashlib
from pathlib import Path

# Earlier published revisions retain the reviewed 1.3.4 corpus and its
# filesystem-relative references. Current builds give those references HTTPS URLs.
PREVIOUS_POSITIONING_SHA256 = {
    'enrichment/instruction_examples_fa_market_positioning.jsonl': 'f7974f01ed0fef290a334598c020abcb0e5af382d831d40f7253c3e25bb205f4',
    'enrichment/positioning-strategy.json': 'e2e06843c1653012a93209c3d77629759e31a5143411a22d9b1fb0b3bb18b7b9',
    'enrichment/market-positioning-evidence.json': '8e3bd2f5d5ceecc222022b2cec5ba972a1f1726d4d4166ca338e68715b2ee27c',
    'enrichment/instruction_examples_fa_market_positioning.csv': '2791d935640702021dbeff4664890c674204200fb84954828193659b3f01ac8c',
    'viewer/positioning-examples.parquet': '1c4458b2ae1645eeab6a940b0529f8a00ebabc7d6cb8bf67afba5c0b1ff1f408',
}
PRIOR_CURRENT_POSITIONING_SHA256 = {
    **PREVIOUS_POSITIONING_SHA256,
    'enrichment/instruction_examples_fa_market_positioning.jsonl': '18fdd4eb9ae0e7b1cd6099aecbb1671ddd801cba58fdc22ab32ff13b50eb8e8e',
    'enrichment/positioning-strategy.json': 'd4f266e13d577b938f965dacf9d3971a96b1e95b41dcf4ea0e12510d86285bbb',
    'enrichment/instruction_examples_fa_market_positioning.csv': '3857dfcda7b2af419db1c654daafb929ff7a06b4d8e89c125dc666471be7cd1b',
    'viewer/positioning-examples.parquet': 'fe1c41d6cb563a004e06dccf542ce5b7098ed6b32cfa3f6821603a0ace955412',
}
PRIOR_STRATEGY_POSITIONING_SHA256 = {
    **PRIOR_CURRENT_POSITIONING_SHA256,
    'enrichment/positioning-strategy.json': '54ad765b02645d3ac6a9f23fa1adec56b3e66f6939a875c6cabf7a51e58426ad',
}


CURRENT_POSITIONING_SHA256 = {
    **PRIOR_STRATEGY_POSITIONING_SHA256,
    'enrichment/instruction_examples_fa_market_positioning.csv': '1bcad8aff5ea71240f440677aa825da085adf4f018e590f554dc5b3f37ec0249',
    'enrichment/instruction_examples_fa_market_positioning.jsonl': 'd4bba9e75a031ce0bb85dbb30d060653888cef7bbf8edc51df364f4a66a78b6d',
    'enrichment/positioning-strategy.json': '2396a6779262960f0a6df509d535281ddc855012b85da9ee212f2945d057223e',
    'viewer/positioning-examples.parquet': 'd71d5edd5dab1e956547f1a0b444384c03435d10f4fb78b315a3fa43dbd6bcd5',
}


def validate_positioning_freeze(root, *, website=False, allow_previous=False):
    measured = {}
    for name in CURRENT_POSITIONING_SHA256:
        if website and name.endswith(('.csv', '.parquet')):
            continue
        file = root / name
        assert file.is_file(), ('Protected positioning missing', root, name)
        measured[name] = hashlib.sha256(file.read_bytes()).hexdigest()

    allowed = [CURRENT_POSITIONING_SHA256]
    if allow_previous:
        allowed.extend([PRIOR_STRATEGY_POSITIONING_SHA256, PRIOR_CURRENT_POSITIONING_SHA256, PREVIOUS_POSITIONING_SHA256])
    assert any(all(actual == expected[name] for name, actual in measured.items()) for expected in allowed), (
        'Protected positioning bytes changed', root, measured)


def validate_candidate(work):
    from platform_bundle import DOI_POLICY
    from release_plan import load_plan, validate_dataset_baseline
    approved=load_plan()
    cohort=DOI_POLICY['coordinatedRelease']
    work=Path(work);checked=[]

    for platform in ['website','hf-stage','kaggle','archive']:
        validate_positioning_freeze(work / platform, website=platform == 'website')

    import rdflib
    plan=json.loads((work/'website/release-provenance.json').read_text())
    expected_source=plan['sourceCommit']
    for platform in ['website','hf-stage','kaggle','archive']:
        policy=json.loads((work/platform/'doi-policy.json').read_text())
        assert policy['currentArchive']['sourceCommit']==expected_source,('Archive source differs',platform)
    graph=json.loads((work/'website/graph.jsonld').read_text())
    validate_dataset_baseline(graph, DOI_POLICY)
    for platform in ['hf-stage','kaggle','archive']:
        validate_dataset_baseline(json.loads((work/platform/'graph.jsonld').read_text()), DOI_POLICY)
    assert len(graph['@graph'])==cohort['expectedGraphNodes']
    assert len(rdflib.Graph().parse(work/'website/graph.jsonld',format='json-ld'))==cohort['expectedGraphTriples']
    from browser_projection import validate_home_projection
    from html.parser import HTMLParser
    class Inline(HTMLParser):
        def __init__(self):super().__init__();self.capture=False;self.text=[];self.blocks=[]
        def handle_starttag(self,tag,attrs):
            if tag=='script' and dict(attrs).get('type')=='application/ld+json':self.capture=True;self.text=[]
        def handle_data(self,text):
            if self.capture:self.text.append(text)
        def handle_endtag(self,tag):
            if tag=='script' and self.capture:self.blocks.append(json.loads(''.join(self.text)));self.capture=False
    for platform in ['website','hf-stage']:
        html=(work/platform/'index.html').read_bytes();inline=Inline();inline.feed(html.decode())
        validate_home_projection(work/platform/'graph.jsonld',inline.blocks,html)
    banned=['در این انتشار به‌روزرسانی نشده‌اند','DOIهای فعلی زنودو ثابت مانده‌اند','without minting a new release or DOI','Verified website publication: .','latest verified archived snapshot','Latest verified immutable snapshot','Professional and scholarly records also use','exact DOI is reserved and does not yet resolve','not published by this maintenance','reserved and unpublished','Reserved unpublished archive binding']
    for platform in ['hf-stage','kaggle','archive','website']:
        root=work/platform
        for file in root.rglob('*'):
            if not file.is_file() or 'upstream' in file.relative_to(root).parts:continue
            if file.suffix not in {'.md','.json','.jsonld','.html','.ttl','.txt','.cff','.ipynb'}:continue
            text=file.read_text()
            for phrase in banned:assert phrase not in text, ('Misleading current text',platform,file.relative_to(root).as_posix(),phrase)
            checked.append(platform+'/'+file.relative_to(root).as_posix())
        for name in ['current-release-matrix.json','release-attestation.json']:
            value=json.loads((root/name).read_text()) if (root/name).exists() else None
            if value:
                assert 'publicationRun' not in value
                assert value['archivedSnapshotsUpdated'] is False
                assert set(value['publicationScope'])=={'website','hf','kaggle','notebook','zenodo_dataset'}
                assert value['releaseCohort']==DOI_POLICY['currentArchive']['doi']
    kg=work/'kaggle';control=json.loads((kg/'dataset-metadata.json').read_text());assert control['description']==(kg/'README.md').read_text()
    packaging=json.loads((work/'hf-stage/viewer/packaging.json').read_text())
    if approved:
        measured={name:spec['rows'] for name,spec in packaging['tables'].items()}
        assert measured==approved['reviewedTables'], ('Derived table counts differ from editorially reviewed release',measured)
        assert expected_source==approved['refs']['buildSource'], 'Candidate source differs from reviewed M'
    for key,label in [('entity_facts','facts'),('clinical_passages','clinical passages'),('query_matrix','queries'),('clinical_answers','source-linked answers')]:
        assert format(packaging['tables'][key]['rows'],',')+' '+label in control['subtitle']
    manifest=json.loads((kg/'kaggle-manifest.json').read_text())
    assert not {'package_publication_run_id','package_publication_run_url'}&set(manifest)
    assert manifest['desired_kaggle_version']==cohort['kaggleTargetVersion']
    notebook_meta=json.loads((work/'notebook/kernel-metadata.json').read_text())
    from coordinated_doi_release import KG
    assert notebook_meta['dataset_sources']==[KG+'/'+str(cohort['kaggleTargetVersion'])]
    return {'status':'PASS','files':len(checked),'checked':checked,'checks':'Known contradictory text; build/receipt roles; cohort scope; Kaggle description and table-derived subtitle'}
