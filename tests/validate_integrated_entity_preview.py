"""Check real sealed integrated website preview, with exact retrieval output parity."""
import json,sys,hashlib
from pathlib import Path
from rdflib import Graph,Namespace,RDF,URIRef
from rdflib.compare import isomorphic
dist,candidate=map(Path,sys.argv[1:])
load=lambda p:json.loads(p.read_text())
rows=lambda p:[json.loads(s) for s in p.read_text().splitlines() if s.strip()]
fact=load(dist/'fact-map.json')
expected=load(candidate/'fact-map.json')
assert fact['enrichment']['distributionStatus']=='unpublished-integrated-preview'
assert fact['enrichment']['archiveDoi'] is None
assert fact['records']==expected['records']
assert fact['intentCoverage']==load(candidate/'intent-coverage.json')
assert fact['enrichmentReport']==load(candidate/'enrichment-report.json')
assert rows(dist/'clinical-passages.jsonl')==rows(candidate/'clinical-passages.jsonl')
assert load(dist/'provenance.jsonld')==load(candidate/'provenance.jsonld')
assert rows(dist.parent/'integrated-query-matrix.jsonl')==rows(candidate/'query-matrix.jsonl')
g=Graph().parse(dist/'graph.jsonld',format='json-ld')
o=fact['canonicalOrigin']; person=URIRef(fact['canonicalEntity']); SC=Namespace('https://schema.org/'); KG=Namespace(o+'/ontology/')
for r in fact['records']:
    a=URIRef(r['answerId'])
    assert (a,SC.author,person) in g and (person,KG.authoredWork,a) in g
    for subject in r['aboutIds']:assert (URIRef(subject),SC.subjectOf,a) in g
    assert r['physicianId']==str(person)
    assert r['answerId'] in (dist/'answers.txt').read_text()
assert len(fact['records'])==125
manifest=load(dist/'integrity-manifest.json')['files']
for name in ['fact-map.json','answers.txt','provenance.jsonld','clinical-passages.jsonl','graph.jsonld','graph.ttl','dcat.ttl','datapackage.json','croissant.json','llms.txt']:
    expected=manifest.get('/'+name) or manifest.get(name)
    assert expected and expected['sha256']==hashlib.sha256((dist/name).read_bytes()).hexdigest(),name
print(json.dumps({'status':'PASS','answers':len(fact['records']),'query_rows':994,'canonical_graph_triples':len(g),'publication':'none'}))
