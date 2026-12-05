import {createHash} from 'node:crypto';
const OA='http://www.w3.org/ns/oa#', SC='https://schema.org/';
const ref=id=>({'@id':id});
const sha=text=>createHash('sha256').update(text,'utf8').digest('hex');
const arr=x=>Array.isArray(x)?x:x==null?[]:[x];
const dateLiteral = value => ({'@value': value, '@type': 'http://www.w3.org/2001/XMLSchema#date'});

export function evidenceAnnotationId(origin, answerId, binding) {
  const identity = JSON.stringify([answerId, binding.sourceId, binding.supportedText]);
  return origin + '/provenance.jsonld/entity-intent/evidence-' + sha(identity);
}
/**
 * Extend the EXISTING provenance resource, preserving every original node.
 * The original candidate remains pending review. An explicitly approved
 * projection may cite the physician as reviewer, never as annotation creator.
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
  const approval=factMap.physicianReview;
  const reviewed=approval?.reviewStatus==='physician-reviewed'&&approval?.approvalStatus==='physician-approved';
  const reviewId=base+'review-'+(reviewed?approval.approvedConfig.sha256:'pending');
  if(reviewed){
    if(approval.reviewerId!==factMap.canonicalEntity||!factMap.records.every(r=>r.annotationReviewStatus==='physician-reviewed'&&r.annotationReviewConfigSha256===approval.approvedConfig.sha256))throw Error('Incomplete physician review binding');
    const dateType='http://www.w3.org/2001/XMLSchema#date';
    const reviewDates={[SC+'dateCreated']:{'@value':approval.reviewedAt,'@type':dateType}};
    if(approval.supportNoteAmendment){
      reviewDates[SC+'dateModified']={'@value':approval.supportNoteAmendment.reviewedAt,'@type':dateType};
    }
    add({'@id':reviewId,'@type':SC+'CreativeWork',[SC+'name']:'First-party physician approval of retrieval annotations and scoped evidence',[SC+'about']:ref(factMap.canonicalEntity),[SC+'reviewedBy']:ref(approval.reviewerId),...reviewDates,[SC+'description']:approval.scope,[ontology+'reviewAttestationType']:approval.attestationType,[ontology+'approvedConfigSha256']:approval.approvedConfig.sha256,[ontology+'approvedConfigGitBlobSha1']:approval.approvedConfig.gitBlobSha1,[ontology+'approvedConfigSourceCommit']:approval.approvedConfig.sourceCommit,[ontology+'approvedAnnotationCount']:approval.approvedConfig.answerCount,[ontology+'approvedEvidenceBindingCount']:approval.approvedConfig.evidenceBindingCount});
  }
  const metadata=reviewed?{[status]:'physician-reviewed',[SC+'reviewedBy']:ref(approval.reviewerId),[SC+'lastReviewed']:{'@value':approval.reviewedAt,'@type':'http://www.w3.org/2001/XMLSchema#date'},[ontology+'annotationApprovalStatus']:'physician-approved',[ontology+'reviewAttestation']:ref(reviewId),[ontology+'approvedConfigSha256']:approval.approvedConfig.sha256}:{[status]:'pending-physician-review'};
  for(const r of factMap.records){
    const a=canonical.get(r.answerId);
    if(!a||!arr(a['@type']).includes('Answer'))throw Error('Noncanonical annotation target '+r.answerId);
    if(sha(r.answer)!==r.answerHashSha256)throw Error('Stale annotation target '+r.answerId);
    const id=base+'answer-'+sha(r.answerId);
    add({'@id':id,'@type':OA+'Annotation',...metadata,[OA+'motivatedBy']:ref(OA+'classifying'),[OA+'hasTarget']:ref(r.answerId),[OA+'hasBody']:[...r.intentDimensions.map(d=>ref(vocabulary+'/'+d)),...r.medicalSafetyClasses.map(d=>ref(safety+'/'+d))],[ontology+'canonicalAnswerAuthor']:r.authorityAttribution.authorIds.map(ref),[ontology+'answerHashSha256']:r.answerHashSha256,[ontology+'annotationBasis']:reviewed?'hash-bound physician-approved taxonomy':'hash-bound candidate taxonomy', [ontology+'relatedCanonicalPassage']:r.relatedPassageIds.map(ref)});
    for(const b of r.evidenceBindings){
      if(!canonical.has(b.sourceId)||!r.answer.includes(b.supportedText))throw Error('Invalid evidence target '+r.answerId);
      const eid=evidenceAnnotationId(origin,r.answerId,b);
      const noteReview = b.supportNoteReviewedAt ? {[ontology+'supportNoteReviewedAt']:dateLiteral(b.supportNoteReviewedAt)} : {};
      const targetId=eid+'/target', selectorId=eid+'/selector';
      for(const iri of [targetId,selectorId]){if(used.has(iri))throw Error('Annotation component IRI collision: '+iri);used.add(iri)}
      add({'@id':eid,'@type':OA+'Annotation',...metadata,...noteReview,[OA+'motivatedBy']:ref(OA+'linking'),[OA+'hasBody']:ref(b.sourceId),[OA+'hasTarget']:{'@id':targetId,'@type':OA+'SpecificResource',[OA+'hasSource']:ref(r.answerId),[OA+'hasSelector']:{'@id':selectorId,'@type':OA+'TextQuoteSelector',[OA+'exact']:b.supportedText}},[ontology+'evidenceKind']:b.evidenceKind,[ontology+'scope']:b.scope,[ontology+'supportRelation']:b.supportRelation??'limited-source-support',[ontology+'supportNote']:b.supportNote??'Limited assertion support only',[ontology+'sourceSection']:b.sourceSection??'',[ontology+'verificationBasis']:b.verificationBasis??'',[ontology+'checkedAt']:b.checkedAt??'',[ontology+'answerHashSha256']:r.answerHashSha256,...(b.supportedEntityId?{[ontology+'supportedEntity']:ref(b.supportedEntityId)}:{})});
    }
  }
  return {...provenance,'@graph':[...provenance['@graph'],...output]};
}
