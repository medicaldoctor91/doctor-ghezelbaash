/** Successor projection: canonical data stays authoritative; all curated annotations are hash-bound. */
import {createHash} from 'node:crypto';
const sha256 = text => createHash('sha256').update(text,'utf8').digest('hex');
function asArray(v){return Array.isArray(v)?v:v==null?[]:[v]}

function refs(v){return asArray(v).map(x=>typeof x==="string"?x:x?.["@id"]).filter(Boolean)}

function uniq(v){return [...new Set(v)].sort()}

function clean(v){return String(v??"").normalize("NFC").replace(/\s+/gu," ").trim()}

function typeOf(n,t){return asArray(n?.["@type"]).includes(t)}

function invariant(ok,msg){if(!ok)throw new Error(msg)}

function enrichRecords(graph,records,config,physicianId){
const nodes=new Map(graph["@graph"].map(n=>[n["@id"],n]));
const annotations=new Map();for(const entry of config.records){invariant(!annotations.has(entry.answerId),"Duplicate annotation: "+entry.answerId);annotations.set(entry.answerId,entry)}
const concepts=new Set(["MedicalProcedure","SurgicalProcedure","MedicalTherapy","MedicalCondition","DiagnosticProcedure","DefinedTerm","Service","skos:Concept"]);
const seen=new Set();
const out=records.map(r=>{
 invariant(!seen.has(r.answerId),"Duplicate answer: "+r.answerId);seen.add(r.answerId);
 const a=annotations.get(r.answerId);invariant(a,"Missing annotation: "+r.answerId);
 invariant(a.answerHashSha256===r.answerHashSha256&&sha256(r.answer)===r.answerHashSha256,"Stale or invalid answer annotation: "+r.answerId);
 invariant(a.intentDimensions.length>0&&a.intentDimensions.every(x=>Object.hasOwn(config.vocabulary,x)),"Invalid intent taxonomy: "+r.answerId);
 invariant(a.medicalSafetyClasses.length>0&&a.medicalSafetyClasses.every(x=>["general-information","decision-support","safety-critical","urgent-evaluation"].includes(x)),"Invalid safety class: "+r.answerId);
 const n=nodes.get(r.answerId);invariant(n&&typeOf(n,"Answer"),"Missing canonical answer: "+r.answerId);
 const clinicalConceptIds=uniq(r.aboutIds.filter(id=>asArray(nodes.get(id)?.["@type"]).some(t=>concepts.has(t))));
 const serviceIds=clinicalConceptIds.filter(id=>typeOf(nodes.get(id),"Service")&&refs(nodes.get(id).provider).includes(physicianId));
 const serviceRelationships=clinicalConceptIds.map(conceptId=>serviceIds.includes(conceptId)
  ? {conceptId,relationship:"offered-service-topic",providerId:physicianId}
  : {conceptId,relationship:"clinical-topic"});
 const evidenceBindings=a.evidenceBindings.map(b=>{const evidenceNode=nodes.get(b.sourceId);invariant(evidenceNode&&asArray(evidenceNode["@type"]).some(t=>["WebPage","CreativeWork","Article","ScholarlyArticle","DigitalDocument","Dataset", "EvidenceSource"].includes(t)||String(t).endsWith("/ontology/EvidenceSource")),"Unknown or invalid evidence source "+b.sourceId);invariant(typeof b.supportedText==="string"&&b.supportedText.trim().length>=8&&r.answer.includes(b.supportedText)&&r.answer.indexOf(b.supportedText)===r.answer.lastIndexOf(b.supportedText),"Unsupported answer span: "+r.answerId);invariant(b.scope==="specific-assertion-only","Overbroad evidence scope");invariant((b.reviewStatus??"pending-physician-review")==="pending-physician-review","Candidate cannot confer physician approval");const evidenceKind=b.evidenceKind??"clinical-content";invariant(["clinical-content","physician-identity"].includes(evidenceKind),"Invalid evidence kind");if(evidenceKind==="physician-identity")invariant(b.supportedEntityId===physicianId&&r.aboutIds.includes(physicianId),"Identity evidence must target the physician as answer subject");return{...b,evidenceKind}});
 const scopedEvidenceIds=uniq(evidenceBindings.map(b=>b.sourceId));
 const candidateEvidenceIds=uniq([...r.evidenceIds,...scopedEvidenceIds]);
 const authorIds=uniq(refs(n.author));
 const canonicalClinicalProviderId=r.clinicalProviderId===physicianId?physicianId:null;
 const authorityAttribution={authorIds,physicianIsAuthor:authorIds.includes(physicianId),physicianIsSubject:r.aboutIds.includes(physicianId),canonicalClinicalProviderId,explicitServiceIds:[...serviceIds],identityEvidenceIds:uniq(evidenceBindings.filter(b=>b.evidenceKind==="physician-identity").map(b=>b.sourceId)),basis:"canonical-author-about-provider-and-scoped-evidence"};
 return {...r,canonicalEvidenceIds:[...r.evidenceIds],candidateEvidenceIds,scopedEvidenceIds,authorityAttribution,annotationReviewStatus:a.annotationReviewStatus??"pending-physician-review",subjectIds:uniq(r.aboutIds.filter(id=>nodes.has(id))),candidateGraphNodeIds:uniq([...r.graphNodeIds,...candidateEvidenceIds]),intentDimensions:[...a.intentDimensions],medicalSafetyClasses:[...a.medicalSafetyClasses],clinicalConceptIds,serviceIds,serviceRelationships,physicianId:refs(n.author).includes(physicianId)?physicianId:null,evidenceBindings,evidenceBindingStatus:evidenceBindings.length?"scoped-partial":r.evidenceIds.length?"canonical-explicit":"unbound",relatedPassageIds:[]};
});
invariant(seen.size===annotations.size,"Annotations contain missing canonical answers");
return out;
}

function linkPassages(graph,records,passages){
const nodes=new Map(graph["@graph"].map(n=>[n["@id"],n])),byRoute=new Map();
for(const r of records){const key=r.sourceUrl+"|"+r.language;if(!byRoute.has(key))byRoute.set(key,[]);byRoute.get(key).push(r)}
const links=new Map(records.map(r=>[r.answerId,[]]));
const result=passages.map(p=>{
const candidates=byRoute.get(p.sourceUrl+"|"+p.language)??[],body=clean(p.text);
const related=candidates.filter(r=>{const a=clean(r.answer);return a.length>=40&&body.includes(a)});
const excerpts=related.length?[]:candidates.filter(r=>body.length>=120&&clean(r.answer).includes(body));
const matched=related.length?related:excerpts.length===1?excerpts:[];
for(const r of matched)links.get(r.answerId).push(p.passageId);
const matchedEvidenceBindings=matched.flatMap(r=>r.evidenceBindings.filter(b=>body.includes(clean(b.supportedText))).map(b=>({answerId:r.answerId,sourceId:b.sourceId,supportedText:b.supportedText,scope:b.scope,reviewStatus:b.reviewStatus??"pending-physician-review"})));
const contextConceptIds=uniq(p.entityIds.filter(id=>asArray(nodes.get(id)?.["@type"]).some(t=>["MedicalProcedure","SurgicalProcedure","MedicalTherapy","MedicalCondition","DiagnosticProcedure","DefinedTerm","Service","skos:Concept"].includes(t))));
return {...p,contextConceptIds,clinicalConceptIds:uniq(related.flatMap(r=>r.clinicalConceptIds)),intentDimensions:uniq(related.flatMap(r=>r.intentDimensions)),medicalSafetyClasses:uniq(related.flatMap(r=>r.medicalSafetyClasses)),relatedAnswerIds:uniq(matched.map(r=>r.answerId)),matchedEvidenceBindings,annotationReviewStatus:"pending-physician-review",semanticAnnotationBasis:related.length?"same-route-language-exact-answer-text":matched.length?"same-route-language-exact-answer-excerpt":"context-only"};
});
return{records:records.map(r=>({...r,relatedPassageIds:uniq(links.get(r.answerId))})),passages:result};
}

export function expandQueries(rows,records,config,canonicalEntity,datasetId){
const byAnswer=new Map(records.map(r=>[r.answerId,r])),mapped=new Set(),queries=new Map(),conflicts=[];
const key=(q,l)=>clean(q).toLowerCase()+"|"+String(l??"").toLowerCase().split("-")[0];
const metadata=r=>({authority_attribution:r.authorityAttribution,intent_dimensions:[...r.intentDimensions],clinical_concept_ids:[...r.clinicalConceptIds],answer_evidence_ids:[...r.evidenceIds],scoped_answer_evidence_ids:[...r.scopedEvidenceIds],evidence_binding_status:r.evidenceBindingStatus,annotation_review_status:r.annotationReviewStatus});
const existing=rows.map(row=>{const k=key(row.query,row.language);if(!queries.has(k))queries.set(k,new Set());queries.get(k).add(row.answer_id??null);const a=byAnswer.get(row.answer_id);if(row.row_kind==="intent_alias"){invariant(a,"Dangling existing intent answer: "+row.answer_id);mapped.add(a.answerId);return {...row,...metadata(a),stable_evidence_scope:"legacy-context; see scoped_answer_evidence_ids for proposed assertion-specific references"}}return {...row,intent_dimensions:["service-availability"],stable_evidence_scope:"legacy-context"}});
const additions=[];
for(const r of records){if(mapped.has(r.answerId))continue;const k=key(r.question,r.language);if(queries.has(k)){conflicts.push({answerId:r.answerId,query:r.question,existingTargets:[...queries.get(k)]});continue}
invariant(clean(r.question),"Empty canonical question: "+r.answerId);
const row={row_kind:"intent_alias",query:r.question,intent_family:"canonical-question",language:String(r.language).split("-")[0],question_language:r.language,query_scope:"unspecified",canonical_subject:rows[0].canonical_subject,canonical_subject_iri:canonicalEntity,dataset_iri:datasetId,retrieval_policy:"canonical_answer",resolution_mode:"canonical_answer_retrieval",retrieval_scope:"first-party-corpus",stable_evidence_refs:[...r.evidenceIds],stable_evidence_scope:"canonical evidence only; see scoped_answer_evidence_ids for pending annotation references",answer_id:r.answerId,answer_strategy:"resolve_to_canonical_answer_atom",service_ids:[...r.serviceIds],service_families:[],source_url:r.htmlUrl,passage_id:r.passageId,release:config.baseline.version,edition:config.baseline.edition,source_commit:config.baseline.sourceCommit,archive_version_doi:null,release_semantics:"answer-content-baseline; successor candidate not archived",query_origin:"verbatim-canonical-question",...metadata(r)};
additions.push(row);queries.set(k,new Set([r.answerId]));mapped.add(r.answerId);
}
return{rows:[...existing,...additions],additions,conflicts,mappedAnswerCount:mapped.size};
}

function buildCoverage(records,config){
const matrix=new Map();
for(const r of records)for(const conceptId of r.subjectIds)for(const intentDimension of r.intentDimensions){const k=conceptId+"\u0000"+intentDimension;const v=matrix.get(k)??{conceptId,intentDimension,answerIds:[],scopedEvidenceAnswerIds:[]};v.answerIds.push(r.answerId);if(r.evidenceBindings.length)v.scopedEvidenceAnswerIds.push(r.answerId);matrix.set(k,v)}
return{vocabulary:config.vocabulary,observedCells:[...matrix.values()].map(v=>({...v,answerIds:uniq(v.answerIds),scopedEvidenceAnswerIds:uniq(v.scopedEvidenceAnswerIds),status:v.scopedEvidenceAnswerIds.length?"scoped-evidence-present":"answer-present"})).sort((a,b)=>(a.conceptId+a.intentDimension).localeCompare(b.conceptId+b.intentDimension,"en")),unobservedPolicy:"Unknown applicability; assess before classifying as a content gap",annotationReviewStatus:"pending-physician-review",dimensionCoverage:Object.fromEntries(Object.keys(config.vocabulary).map(d=>[d,records.filter(r=>r.intentDimensions.includes(d)).length]))};
}

export function prepareEnrichment({graph,factMap,queryRows,passages,config}){
invariant(factMap.canonicalEntity&&factMap.release.version===config.baseline.version&&factMap.release.edition===config.baseline.edition,"Release does not match annotation baseline");
invariant(!factMap.enrichment,'Refusing to enrich an already enriched Fact Map');
const records=enrichRecords(graph,factMap.records,config,factMap.canonicalEntity);
const linked=linkPassages(graph,records,passages);
const query=expandQueries(queryRows,linked.records,config,factMap.canonicalEntity,factMap.canonicalOrigin+"/graph.jsonld/dataset");
return{factMap:{...factMap,enrichment:{schemaVersion:1,status:"successor-candidate",baseline:config.baseline},records:linked.records},queryRows:query.rows,passages:linked.passages,coverage:buildCoverage(linked.records,config),report:{status:"successor-candidate",baselineAnswerCount:factMap.records.length,baselineQueryCount:queryRows.length,addedCanonicalQueries:query.additions.length,mappedAnswerCount:query.mappedAnswerCount,queryConflicts:query.conflicts,answerScopedEvidenceCount:linked.records.filter(r=>r.evidenceBindings.length).length,answerWithEvidenceCount:linked.records.filter(r=>r.candidateEvidenceIds.length).length,canonicalAnswerWithEvidenceCount:linked.records.filter(r=>r.evidenceIds.length).length,physicianAuthoredAnswerCount:linked.records.filter(r=>r.authorityAttribution.physicianIsAuthor).length,identityEvidenceAnswerCount:linked.records.filter(r=>r.authorityAttribution.identityEvidenceIds.length).length,scopedEvidenceBindingCount:linked.records.reduce((sum,r)=>sum+r.evidenceBindings.length,0),unboundAnswerCount:linked.records.filter(r=>!r.candidateEvidenceIds.length).length,annotationsPendingPhysicianReview:linked.records.filter(r=>r.annotationReviewStatus!=="physician-reviewed").length,passageCount:linked.passages.length,passagesWithExactAnswerLinks:linked.passages.filter(p=>p.semanticAnnotationBasis==="same-route-language-exact-answer-text").length,passagesWithExactExcerptLinks:linked.passages.filter(p=>p.semanticAnnotationBasis==="same-route-language-exact-answer-excerpt").length,passagesWithScopedEvidence:linked.passages.filter(p=>p.matchedEvidenceBindings.length).length}};
}
