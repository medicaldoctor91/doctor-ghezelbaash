"""Validate real physician-approved distribution while preserving original content and provenance."""
import json,hashlib,sys
from pathlib import Path
from rdflib import Graph,Namespace,URIRef,Literal,RDF,XSD
root,baseline,matrix=map(Path,sys.argv[1:])
load=lambda p:json.loads(p.read_text())
fact,original=load(root/'fact-map.json'),load(baseline/'fact-map.json')
review=fact['physicianReview']; person=fact['canonicalEntity']; pin=review['approvedConfig']
assert review['reviewerId']==person and review['reviewStatus']=='physician-reviewed'
assert review['approvalStatus']=='physician-approved' and review['attestationType']=='first-party-physician-approval-in-conversation'
receipt=load(Path('src/canonical/answer-enrichment-approval.json'))
config_sha256=hashlib.sha256(Path(receipt['approvedConfig']['path']).read_bytes()).hexdigest()
assert review=={**receipt,'approvedConfig':{**receipt['approvedConfig'],'sha256':config_sha256}}
assert pin['answerCount']==125 and pin['evidenceBindingCount']==31
assert fact['enrichment']['distributionStatus']=='physician-reviewed-current-distribution'
assert fact['enrichment']['archiveDoi'] is None and fact['enrichment']['clinicalReview']=='physician-reviewed'
assert fact['release']==original['release'] and fact['release']['version']=='1.3.6'
byid={r['answerId']:r for r in original['records']}
assert len(byid)==len(fact['records'])==125
for r in fact['records']:
    for k,v in byid[r['answerId']].items():assert r[k]==v,(r['answerId'],k)
    assert r['annotationReviewedBy']==person and r['annotationReviewedAt']==review['reviewedAt']
    assert r['annotationApprovalStatus']=='physician-approved' and r['annotationReviewConfigSha256']==pin['sha256']
    assert all(b['reviewStatus']=='physician-reviewed' and b['reviewedBy']==person for b in r['evidenceBindings'])
assert sum(len(r['evidenceBindings']) for r in fact['records'])==31
assert fact['enrichmentReport']['annotationsPendingPhysicianReview']==0
p,q=load(baseline/'provenance.jsonld'),load(root/'provenance.jsonld')
assert p['@context']==q['@context'] and q['@graph'][:len(p['@graph'])]==p['@graph']
g=Graph().parse(data=json.dumps({'@context':q['@context'],'@graph':q['@graph'][len(p['@graph']):]}),format='json-ld')
OA=Namespace('http://www.w3.org/ns/oa#'); SC=Namespace('https://schema.org/'); ON=Namespace(fact['canonicalOrigin']+'/ontology/')
review_node=URIRef(f"{fact['canonicalOrigin']}/provenance.jsonld/entity-intent/review-{config_sha256}")
assert (review_node,SC.dateCreated,Literal(review['reviewedAt'],datatype=XSD.date)) in g
if amendment:=review.get('supportNoteAmendment'):
    assert (review_node,SC.dateModified,Literal(amendment['reviewedAt'],datatype=XSD.date)) in g
    amended=set(amendment['evidenceAnnotationIds'])
    assert len(amended)==amendment['evidenceBindingCount']==14
    text_bindings={}
    for section in (root/'answers.txt').read_text().split('\n\n---\n\n'):
        fields=dict(line.split(': ',1) for line in section.splitlines())
        text_bindings[json.loads(fields['Answer ID'])]=json.loads(fields['Assertion-specific evidence bindings'])
    seen=set()
    for record in fact['records']:
        bindings=record['evidenceBindings']
        assert text_bindings[record['answerId']]==bindings
        for binding in bindings:
            key=json.dumps([record['answerId'], binding['sourceId'], binding['supportedText']],ensure_ascii=False,separators=(',',':'))
            iri=f"{fact['canonicalOrigin']}/provenance.jsonld/entity-intent/evidence-{hashlib.sha256(key.encode()).hexdigest()}"
            entity=URIRef(iri)
            assert binding['reviewedAt']==review['reviewedAt']
            assert (entity,SC.lastReviewed,Literal(review['reviewedAt'],datatype=XSD.date)) in g
            dates=set(g.objects(entity,ON.supportNoteReviewedAt))
            if iri in amended:
                seen.add(iri)
                assert binding['supportNoteReviewedAt']==amendment['reviewedAt']
                assert dates=={Literal(amendment['reviewedAt'],datatype=XSD.date)}
            else:
                assert 'supportNoteReviewedAt' not in binding and not dates
    assert seen==amended
ann=set(g.subjects(RDF.type,OA.Annotation))
assert len(ann)==156
for a in ann:
    assert (a,SC.reviewedBy,URIRef(person)) in g and (a,ON.annotationReviewStatus,Literal('physician-reviewed')) in g
    assert (a,ON.approvedConfigSha256,Literal(pin['sha256'])) in g
    assert not list(g.objects(a,URIRef('http://purl.org/dc/terms/creator')))
    assert not list(g.objects(a,URIRef('http://www.w3.org/ns/prov#wasAttributedTo')))
rows=[json.loads(s) for s in matrix.read_text().splitlines() if s.strip()]
assert len(rows)==994 and {r['answer_id'] for r in rows if r.get('answer_id')}==set(byid)
assert all(r.get('archive_version_doi') is None for r in rows)
assert all(r['annotation_reviewed_by']==person and r['annotation_review_config_sha256']==pin['sha256'] for r in rows if r.get('answer_id'))
for name in ['graph.jsonld','graph.ttl','entity-facts.csv','doi-policy.json']:
    assert (root/name).read_bytes()==(baseline/name).read_bytes(),name
manifest=load(root/'integrity-manifest.json')['files']
for name in ['fact-map.json','answers.txt','provenance.jsonld','clinical-passages.jsonl','llms.txt','datapackage.json','croissant.json','dcat.ttl']:
    expected=manifest.get('/'+name) or manifest.get(name)
    assert expected['sha256']==hashlib.sha256((root/name).read_bytes()).hexdigest(),name
print(json.dumps({'status':'PASS','answers':125,'approvedEvidenceLinks':31,'RDFAnnotations':len(ann),'queryRows':len(rows),'reviewer':person,'configSHA256':pin['sha256'],'archiveFilesChanged':False}))
