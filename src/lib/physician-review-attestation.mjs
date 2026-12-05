import {createHash} from 'node:crypto';
import {evidenceAnnotationId} from './entity-enrichment-provenance.mjs';

const digest=(algorithm,bytes)=>createHash(algorithm).update(bytes).digest('hex');
const requireThat=(condition,message)=>{if(!condition)throw Error(message)};

/** First-party physician approval is bound to the exact source file, not a mutable status flag. */
export function verifyPhysicianAttestation(rawConfig,receipt,physicianId){
  const bytes=Buffer.from(rawConfig);
  const blob=digest('sha1',Buffer.concat([Buffer.from('blob '+bytes.length+'\0'),bytes]));
  const config=JSON.parse(bytes.toString('utf8'));
  const pin=receipt.approvedConfig;
  requireThat(receipt.schemaVersion===1&&receipt.reviewStatus==='physician-reviewed'&&receipt.approvalStatus==='physician-approved','Explicit physician approval required');
  requireThat(receipt.reviewerId===physicianId&&receipt.attestationType==='first-party-physician-approval-in-conversation','Invalid reviewer or attestation basis');
  requireThat(/^\d{4}-\d{2}-\d{2}$/.test(receipt.reviewedAt)&&receipt.attestation.trim().length>0,'Missing dated attestation');
  requireThat(blob===pin.gitBlobSha1,'Approved annotation source changed: fresh approval required');
  requireThat(config.baseline.version===pin.contentBaseline&&config.baseline.edition===pin.edition,'Approved annotation baseline changed');
  requireThat(config.records.length===pin.answerCount&&config.records.reduce((sum,r)=>sum+r.evidenceBindings.length,0)===pin.evidenceBindingCount,'Approval scope changed');
  return {...receipt,approvedConfig:{...pin,sha256:digest('sha256',bytes)}};
}

/** Promote only the verified approval scope. The original candidate and answer text remain intact. */
export function applyPhysicianAttestation(result,rawConfig,receipt,physicianId){
  const review=verifyPhysicianAttestation(rawConfig,receipt,physicianId);
  const cfg=JSON.parse(Buffer.from(rawConfig).toString('utf8'));
  const byId=new Map(cfg.records.map(r=>[r.answerId,r]));
  const status=review.reviewStatus;
  const amendment = review.supportNoteAmendment;
  if (amendment) {
    requireThat(Array.isArray(amendment.evidenceAnnotationIds) &&
      amendment.evidenceAnnotationIds.length === amendment.evidenceBindingCount &&
      /^\d{4}-\d{2}-\d{2}$/.test(amendment.reviewedAt), 'Invalid support-note amendment');
  }
  const amendedIds = new Set(amendment?.evidenceAnnotationIds);
  const matchedIds = new Set();
  function approvedBinding(answerId, binding) {
    const id = evidenceAnnotationId(result.factMap.canonicalOrigin, answerId, binding);
    const approved = {...binding, reviewStatus:status, reviewedBy:review.reviewerId, reviewedAt:review.reviewedAt, reviewConfigSha256:review.approvedConfig.sha256};
    if (amendedIds.has(id)) {
      matchedIds.add(id);
      approved.supportNoteReviewedAt = amendment.reviewedAt;
    }
    return approved;
  }
  const reviewFields={annotationReviewedBy:review.reviewerId,annotationReviewedAt:review.reviewedAt,annotationApprovalStatus:review.approvalStatus,annotationReviewConfigSha256:review.approvedConfig.sha256,annotationReviewBasis:review.attestationType};
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  requireThat(result.factMap.records.length===byId.size&&result.report.scopedEvidenceBindingCount===review.approvedConfig.evidenceBindingCount,'Result outside approval scope');
  const records=result.factMap.records.map(r=>{
    const a=byId.get(r.answerId);
    requireThat(a&&a.answerHashSha256===r.answerHashSha256&&digest('sha256',Buffer.from(r.answer))===a.answerHashSha256,'Unapproved answer content');
    requireThat(same(a.intentDimensions,r.intentDimensions)&&same(a.medicalSafetyClasses,r.medicalSafetyClasses),'Unapproved taxonomy change');
    requireThat(same(a.evidenceBindings.map(b=>({...b,evidenceKind:b.evidenceKind??'clinical-content'})),r.evidenceBindings),'Unapproved evidence change');
    return {...r,annotationReviewStatus:status,...reviewFields,evidenceBindings:r.evidenceBindings.map(b=>approvedBinding(r.answerId,b))};
  });
  requireThat(new Set(records.map(r=>r.answerId)).size===byId.size,'Incomplete approval scope');
  if (amendment) {
    requireThat(matchedIds.size === amendment.evidenceBindingCount, 'Incomplete support-note amendment scope');
  }
  const passages=result.passages.map(p=>({...p,annotationReviewStatus:p.relatedAnswerIds.length?'derived-from-physician-reviewed-answer':'pending-physician-review',...(p.relatedAnswerIds.length?reviewFields:{}),matchedEvidenceBindings:p.matchedEvidenceBindings.map(b=>({...b,reviewStatus:status,reviewedBy:review.reviewerId,reviewedAt:review.reviewedAt,reviewConfigSha256:review.approvedConfig.sha256}))}));
  const queryRows=result.queryRows.map(r=>r.answer_id&&byId.has(r.answer_id)?{...r,annotation_review_status:status}:r);
  return {...result,review,factMap:{...result.factMap,records,physicianReview:review,enrichment:{...result.factMap.enrichment,status:'physician-approved',clinicalReview:status}},passages,queryRows,coverage:{...result.coverage,annotationReviewStatus:status},report:{...result.report,status:'physician-approved',annotationsPendingPhysicianReview:0,annotationsPhysicianReviewed:records.length}};
}
