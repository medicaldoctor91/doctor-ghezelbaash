import fs from 'node:fs/promises';
import {expandQueries} from '../src/lib/entity-intent-enrichment.mjs';
const [root='dist']=process.argv.slice(2);
const fact=JSON.parse(await fs.readFile(root+'/fact-map.json','utf8'));
if(fact.enrichment?.schemaVersion!==1||!Array.isArray(fact.records)||!fact.records.every(r=>r.physicianId===fact.canonicalEntity))throw Error('Integrated physician-centric Fact Map required');
const config=JSON.parse(await fs.readFile(new URL('../src/canonical/answer-enrichment.json',import.meta.url),'utf8'));
const rows=(await fs.readFile(new URL('../src/canonical/query-matrix.jsonl',import.meta.url),'utf8')).split(/\r?\n/).filter(x=>x.trim()).map(JSON.parse);
const query=expandQueries(rows,fact.records,config,fact.canonicalEntity,fact.canonicalOrigin+'/graph.jsonld/dataset');
if(query.conflicts.length||query.mappedAnswerCount!==fact.records.length||query.rows.length!==994)throw Error('Incomplete or conflicting query matrix');
const reviewed=fact.enrichment.distributionStatus==='physician-reviewed-current-distribution';
const review=fact.physicianReview;
if(reviewed&&(!review||review.approvalStatus!=='physician-approved'||!fact.records.every(r=>r.annotationReviewStatus==='physician-reviewed'&&r.annotationReviewConfigSha256===review.approvedConfig.sha256)))throw Error('Incomplete approved query binding');
const output=reviewed?query.rows.map(r=>{
  const binding=r.answer_id?{annotation_reviewed_by:review.reviewerId,annotation_reviewed_at:review.reviewedAt,annotation_approval_status:review.approvalStatus,annotation_review_config_sha256:review.approvedConfig.sha256,annotation_review_basis:review.attestationType,stable_evidence_scope:r.stable_evidence_scope?.replace('proposed assertion-specific references','physician-approved assertion-specific references').replace('pending annotation references','physician-approved annotation references')}:{};
  return {...r,...binding,archive_version_doi:null,release_semantics:'Physician-reviewed current retrieval distribution; original DOI archive is a separate snapshot'};
}):query.rows;
process.stdout.write(output.map(x=>JSON.stringify(x)).join('\n')+'\n');
