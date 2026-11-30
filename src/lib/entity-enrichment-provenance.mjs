import {createHash} from 'node:crypto';
const OA='http://www.w3.org/ns/oa#', SC='https://schema.org/';
const ref=id=>({'@id':id});
const sha=text=>createHash('sha256').update(text,'utf8').digest('hex');
const arr=x=>Array.isArray(x)?x:x==null?[]:[x];
/**
 * Extend the EXISTING provenance resource, preserving every original node.
 * Candidate assertions are explicitly pending review. The physician is the
 * canonical answer author, never the asserted creator of these annotations.
 * No extra annotations are injected into the Googlebot-constrained HTML graph.
 */
export function extendEntityProvenance(provenance,graph,factMap,config){
  if(!Array.isArray(provenance?.['@graph'])||!Array.isArray(graph?.['@graph']))throw Error('Baseline provenance and graph required');
  const origin=factMap.canonicalOrigin, ontology=origin+'/ontology/', base=origin+'/provenance.jsonld/entity-intent/';
  const canonical=new Map(graph['@graph'].map(n=>[n['@id'],n]));
  const used=new Set([...provenance['@graph'],...graph['@graph']].map(n=>n['@id']).filter(Boolean));
  const output=[];
  const add=node=>{if(used.has(node['@id']))throw Error('Annotation IRI collision: '+node['@id']);used.add(node['@id']);output.push(node)};
  const vocabulary=base+'intent-vocabulary',safety=base+'safety-vocabulary';
  const safetyTerms={'general-information':'General information','decision-support':'Decision support','safety-critical':'Safety-critical information','urgent-evaluation':'Includes urgent evaluation advice'};
  add({'@id':vocabulary,'@type':SC+'DefinedTermSet',[SC+'name']:'Candidate clinical retrieval intent vocabulary'});
  add({'@id':safety,'@type':SC+'DefinedTermSet',[SC+'name']:'Candidate clinical retrieval safety vocabulary'});
  for(const [set,terms] of [[vocabulary,config.vocabulary],[safety,safetyTerms]])for(const [code,name] of Object.entries(terms))add({'@id':set+'/'+code,'@type':SC+'DefinedTerm',[SC+'name']:name,[SC+'termCode']:code,[SC+'inDefinedTermSet']:ref(set)});
  const status=ontology+'annotationReviewStatus';
  const metadata={[status]:'pending-physician-review'};
  for(const r of factMap.records){
    const a=canonical.get(r.answerId);
    if(!a||!arr(a['@type']).includes('Answer'))throw Error('Noncanonical annotation target '+r.answerId);
    if(sha(r.answer)!==r.answerHashSha256)throw Error('Stale annotation target '+r.answerId);
    const id=base+'answer-'+sha(r.answerId);
    add({'@id':id,'@type':OA+'Annotation',...metadata,[OA+'motivatedBy']:ref(OA+'classifying'),[OA+'hasTarget']:ref(r.answerId),[OA+'hasBody']:[...r.intentDimensions.map(d=>ref(vocabulary+'/'+d)),...r.medicalSafetyClasses.map(d=>ref(safety+'/'+d))],[ontology+'canonicalAnswerAuthor']:r.authorityAttribution.authorIds.map(ref),[ontology+'answerHashSha256']:r.answerHashSha256,[ontology+'annotationBasis']:'hash-bound candidate taxonomy', [ontology+'relatedCanonicalPassage']:r.relatedPassageIds.map(ref)});
    for(const b of r.evidenceBindings){
      if(!canonical.has(b.sourceId)||!r.answer.includes(b.supportedText))throw Error('Invalid evidence target '+r.answerId);
      const eid=base+'evidence-'+sha(JSON.stringify([r.answerId,b.sourceId,b.supportedText]));
      const targetId=eid+'/target', selectorId=eid+'/selector';
      for(const iri of [targetId,selectorId]){if(used.has(iri))throw Error('Annotation component IRI collision: '+iri);used.add(iri)}
      add({'@id':eid,'@type':OA+'Annotation',...metadata,[OA+'motivatedBy']:ref(OA+'linking'),[OA+'hasBody']:ref(b.sourceId),[OA+'hasTarget']:{'@id':targetId,'@type':OA+'SpecificResource',[OA+'hasSource']:ref(r.answerId),[OA+'hasSelector']:{'@id':selectorId,'@type':OA+'TextQuoteSelector',[OA+'exact']:b.supportedText}},[ontology+'evidenceKind']:b.evidenceKind,[ontology+'scope']:b.scope,[ontology+'supportRelation']:b.supportRelation??'limited-source-support',[ontology+'supportNote']:b.supportNote??'Limited assertion support only',[ontology+'sourceSection']:b.sourceSection??'',[ontology+'verificationBasis']:b.verificationBasis??'',[ontology+'checkedAt']:b.checkedAt??'',[ontology+'answerHashSha256']:r.answerHashSha256,...(b.supportedEntityId?{[ontology+'supportedEntity']:ref(b.supportedEntityId)}:{})});
    }
  }
  return {...provenance,'@graph':[...provenance['@graph'],...output]};
}
