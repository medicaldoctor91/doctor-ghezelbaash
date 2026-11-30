"""Validate candidate OA RDF with the real published baseline, never publish."""
import json,sys
from pathlib import Path
from rdflib import Graph, Namespace, RDF, URIRef, Literal
from rdflib.compare import to_isomorphic
baseline,candidate=map(Path,sys.argv[1:])
raw=json.loads((baseline/'provenance.jsonld').read_text())
new=json.loads((candidate/'provenance.jsonld').read_text())
assert new['@context']==raw['@context']
assert new['@graph'][:len(raw['@graph'])]==raw['@graph']
addition=new['@graph'][len(raw['@graph']):]
g=Graph().parse(data=json.dumps({'@context':new['@context'],'@graph':addition}),format='json-ld')
fact=json.loads((candidate/'fact-map.json').read_text())
o=fact['canonicalOrigin']; OA=Namespace('http://www.w3.org/ns/oa#'); ON=Namespace(o+'/ontology/')
byid={r['answerId']:r for r in fact['records']}
annotations=set(g.subjects(RDF.type,OA.Annotation))
assert len(annotations)==len(byid)+sum(len(r['evidenceBindings']) for r in byid.values())
assert all((a,ON.annotationReviewStatus,Literal('pending-physician-review')) in g for a in annotations)
assert not list(g.triples((None,URIRef('http://purl.org/dc/terms/creator'),None)))
assert not list(g.triples((None,URIRef('http://www.w3.org/ns/prov#wasAttributedTo'),None)))
for a in annotations:
    target=g.value(a,OA.hasTarget)
    assert isinstance(target, URIRef), ('SHACL Annotation target must be an IRI', a)
    if (target,RDF.type,OA.SpecificResource) in g:
        source=str(g.value(target,OA.hasSource));selector=g.value(target,OA.hasSelector)
        assert target == URIRef(str(a)+'/target')
        assert isinstance(selector, URIRef) and selector == URIRef(str(a)+'/selector')
        assert source in byid and (selector,RDF.type,OA.TextQuoteSelector) in g
        exact=str(g.value(selector,OA.exact));body=str(g.value(a,OA.hasBody))
        assert exact in byid[source]['answer']
        assert any(b['sourceId']==body and b['supportedText']==exact for b in byid[source]['evidenceBindings'])
    else:
        assert str(target) in byid and len(list(g.objects(a,OA.hasBody)))>0
print(json.dumps({'annotations':len(annotations),'original_provenance_nodes_preserved':len(raw['@graph']),'rdf_triples':len(g),'status':'PASS'}))
