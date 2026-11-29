/** Successor projection: canonical data stays authoritative; all curated annotations are hash-bound. */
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
 invariant(a.answerHashSha256===r.answerHashSha256,"Stale answer annotation: "+r.answerId);
 invariant(a.intentDimensions.length>0&&a.intentDimensions.every(x=>Object.hasOwn(config.vocabulary,x)),"Invalid intent taxonomy: "+r.answerId);
 invariant(a.medicalSafetyClasses.length>0&&a.medicalSafetyClasses.every(x=>["general-information","decision-support","safety-critical","urgent-evaluation"].includes(x)),"Invalid safety class: "+r.answerId);
 const n=nodes.get(r.answerId);invariant(n&&typeOf(n,"Answer"),"Missing canonical answer: "+r.answerId);
 const clinicalConceptIds=uniq(r.aboutIds.filter(id=>asArray(nodes.get(id)?.["@type"]).some(t=>concepts.has(t))));
 const serviceIds=clinicalConceptIds.filter(id=>typeOf(nodes.get(id),"Service")&&refs(nodes.get(id).provider).includes(physicianId));
 const serviceRelationships=clinicalConceptIds.map(conceptId=>({conceptId,relationship:serviceIds.includes(conceptId)?"offered-service-topic":"clinical-topic"}));
 const evidenceBindings=a.evidenceBindings.map(b=>{invariant(nodes.has(b.sourceId),"Unknown evidence source "+b.sourceId);invariant(typeof b.supportedText==="string"&&b.supportedText.length>20&&r.answer.includes(b.supportedText),"Unsupported answer span: "+r.answerId);invariant(b.scope==="specific-assertion-only","Overbroad evidence scope");return{...b}});
 const evidenceIds=uniq([...r.evidenceIds,...evidenceBindings.map(b=>b.sourceId)]);
 return {...r,evidenceIds,graphNodeIds:uniq([...r.graphNodeIds,...evidenceIds]),intentDimensions:[...a.intentDimensions],medicalSafetyClasses:[...a.medicalSafetyClasses],clinicalConceptIds,serviceIds,serviceRelationships,physicianId:refs(n.author).includes(physicianId)?physicianId:null,evidenceBindings,evidenceBindingStatus:evidenceBindings.length?"scoped-partial":r.evidenceIds.length?"canonical-explicit":"unbound",relatedPassageIds:[]};
});
invariant(seen.size===annotations.size,"Annotations contain missing canonical answers");
return out;
}

function linkPassages(graph,records,passages){
const nodes=new Map(graph["@graph"].map(n=>[n["@id"],n])),byRoute=new Map(),byAnswer=new Map(records.map(r=>[r.answerId,r]));
for(const r of records){const key=r.sourceUrl+"|"+r.language;if(!byRoute.has(key))byRoute.set(key,[]);byRoute.get(key).push(r)}
const links=new Map(records.map(r=>[r.answerId,[]]));
const result=passages.map(p=>{
const candidates=byRoute.get(p.sourceUrl+"|"+p.language)??[],body=clean(p.text);
const related=candidates.filter(r=>{const a=clean(r.answer);return a.length>=40&&body.includes(a)});
for(const r of related)links.get(r.answerId).push(p.passageId);
const contextConceptIds=uniq(p.entityIds.filter(id=>asArray(nodes.get(id)?.["@type"]).some(t=>["MedicalProcedure","SurgicalProcedure","MedicalTherapy","MedicalCondition","DiagnosticProcedure","DefinedTerm","Service","skos:Concept"].includes(t))));
return {...p,contextConceptIds,clinicalConceptIds:uniq(related.flatMap(r=>r.clinicalConceptIds)),intentDimensions:uniq(related.flatMap(r=>r.intentDimensions)),medicalSafetyClasses:uniq(related.flatMap(r=>r.medicalSafetyClasses)),relatedAnswerIds:uniq(related.map(r=>r.answerId)),semanticAnnotationBasis:related.length?"same-route-language-exact-answer-text":"context-only"};
});
return{records:records.map(r=>({...r,relatedPassageIds:uniq(links.get(r.answerId))})),passages:result};
}

function expandQueries(rows,records,config,canonicalEntity,datasetId){
const byAnswer=new Map(records.map(r=>[r.answerId,r])),mapped=new Set(),queries=new Map(),conflicts=[];
const key=(q,l)=>clean(q).toLowerCase()+"|"+String(l??"").toLowerCase().split("-")[0];
const metadata=r=>({intent_dimensions:[...r.intentDimensions],clinical_concept_ids:[...r.clinicalConceptIds],answer_evidence_ids:[...r.evidenceIds],evidence_binding_status:r.evidenceBindingStatus});
const existing=rows.map(row=>{const k=key(row.query,row.language);if(!queries.has(k))queries.set(k,new Set());queries.get(k).add(row.answer_id??null);const a=byAnswer.get(row.answer_id);if(row.row_kind==="intent_alias"){invariant(a,"Dangling existing intent answer: "+row.answer_id);mapped.add(a.answerId);return {...row,...metadata(a),stable_evidence_scope:"legacy-context; see answer_evidence_ids for scoped answer evidence"}}return {...row,intent_dimensions:["service-availability"],stable_evidence_scope:"legacy-context"}});
const additions=[];
for(const r of records){if(mapped.has(r.answerId))continue;const k=key(r.question,r.language);if(queries.has(k)){conflicts.push({answerId:r.answerId,query:r.question,existingTargets:[...queries.get(k)]});continue}
invariant(clean(r.question),"Empty canonical question: "+r.answerId);
const row={row_kind:"intent_alias",query:r.question,intent_family:"canonical-question",language:r.language,query_scope:"unspecified",canonical_subject:rows[0].canonical_subject,canonical_subject_iri:canonicalEntity,dataset_iri:datasetId,retrieval_policy:r.evidenceIds.length?"scoped_evidence_bound":"canonical_answer",resolution_mode:"canonical_entity_resolution",stable_evidence_refs:[...r.evidenceIds],stable_evidence_scope:"answer-specific; inspect evidenceBindings",answer_id:r.answerId,answer_strategy:"resolve_to_canonical_answer_atom",service_ids:[...r.serviceIds],service_families:[],source_url:r.htmlUrl,passage_id:r.passageId,release:config.baseline.version,edition:config.baseline.edition,source_commit:config.baseline.sourceCommit,archive_version_doi:"{{doi.current_doi}}",query_origin:"verbatim-canonical-question",...metadata(r)};
additions.push(row);queries.set(k,new Set([r.answerId]));mapped.add(r.answerId);
}
return{rows:[...existing,...additions],additions,conflicts,mappedAnswerCount:mapped.size};
}

function buildCoverage(records,config){
const matrix=new Map();
for(const r of records)for(const conceptId of r.clinicalConceptIds)for(const intentDimension of r.intentDimensions){const k=conceptId+"\u0000"+intentDimension;const v=matrix.get(k)??{conceptId,intentDimension,answerIds:[],scopedEvidenceAnswerIds:[]};v.answerIds.push(r.answerId);if(r.evidenceBindings.length)v.scopedEvidenceAnswerIds.push(r.answerId);matrix.set(k,v)}
return{vocabulary:config.vocabulary,observedCells:[...matrix.values()].map(v=>({...v,answerIds:uniq(v.answerIds),scopedEvidenceAnswerIds:uniq(v.scopedEvidenceAnswerIds),status:v.scopedEvidenceAnswerIds.length?"scoped-evidence-present":"answer-present"})).sort((a,b)=>(a.conceptId+a.intentDimension).localeCompare(b.conceptId+b.intentDimension,"en")),unobservedPolicy:"Unknown applicability; assess before classifying as a content gap"};
}

export function prepareEnrichment({graph,factMap,queryRows,passages,config}){
invariant(factMap.canonicalEntity&&factMap.release.version===config.baseline.version&&factMap.release.edition===config.baseline.edition,"Release does not match annotation baseline");
const records=enrichRecords(graph,factMap.records,config,factMap.canonicalEntity);
const linked=linkPassages(graph,records,passages);
const query=expandQueries(queryRows,linked.records,config,factMap.canonicalEntity,factMap.canonicalOrigin+"/graph.jsonld/dataset");
return{factMap:{...factMap,enrichment:{schemaVersion:1,status:"successor-candidate",baseline:config.baseline},records:linked.records},queryRows:query.rows,passages:linked.passages,coverage:buildCoverage(linked.records,config),report:{status:"successor-candidate",baselineAnswerCount:factMap.records.length,baselineQueryCount:queryRows.length,addedCanonicalQueries:query.additions.length,mappedAnswerCount:query.mappedAnswerCount,queryConflicts:query.conflicts,answerScopedEvidenceCount:linked.records.filter(r=>r.evidenceBindings.length).length,answerWithEvidenceCount:linked.records.filter(r=>r.evidenceIds.length).length,passageCount:linked.passages.length,passagesWithExactAnswerLinks:linked.passages.filter(p=>p.relatedAnswerIds.length).length}};
}
