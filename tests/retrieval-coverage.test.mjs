import test from 'node:test';
import assert from 'node:assert/strict';
import { auditRetrievalCoverage } from '../src/lib/retrieval-coverage.mjs';

const origin = 'https://example.test';
const physician = `${origin}/#saeed-ghezelbash`;
const answer = (name, extra = {}) => ({answerId:`${origin}/guide#${name}`, evidenceIds:[], claimEvidenceIds:[], entityEvidenceIds:[], reviewedBy:[physician], ...extra});
const alias = (query, record, extra = {}) => ({query, language:'fa', row_kind:'intent_alias', answer_id:record.answerId, stable_evidence_refs:[], ...extra});

test('counts distinct mapped answers, not query rows; separates service aliases', () => {
  const a = answer('a'), b = answer('b');
  const report = auditRetrievalCoverage({records:[a,b]}, [alias('one',a),alias('two',a),{row_kind:'service_alias',query:'three',language:'fa',service_ids:['s']}]);
  assert.equal(report.answerCount,2);
  assert.equal(report.mappedAnswerCount,1);
  assert.deepEqual(report.unmappedAnswerIds,[b.answerId]);
  assert.equal(report.intentAliasCount,2);
  assert.equal(report.serviceAliasCount,1);
});

test('distinguishes direct answer evidence from alias evidence and reviewer', () => {
  const a=answer('a'), b=answer('b',{evidenceIds:['source'],claimEvidenceIds:['claim']});
  const r=auditRetrievalCoverage({records:[a,b]},[alias('one',a,{stable_evidence_refs:['source']}),alias('two',b)]);
  assert.equal(r.answersWithEvidence,1);
  assert.equal(r.answersWithClaimEvidence,1);
  assert.equal(r.answersWithEntityEvidence,0);
  assert.equal(r.answersWithReviewer,2);
  assert.equal(r.aliasesWithEvidenceRefs,1);
  assert.deepEqual(r.answersWithoutEvidenceIds,[a.answerId]);
});

test('reports missing targets and duplicate answer IDs without inflating coverage', () => {
  const a=answer('a'), missing=answer('missing');
  const r=auditRetrievalCoverage({records:[a,a]},[alias('one',a),alias('two',missing),{row_kind:'intent_alias',query:'three'}]);
  assert.equal(r.answerCount,1);
  assert.equal(r.mappedAnswerCount,1);
  assert.deepEqual(r.duplicateAnswerIds,[a.answerId]);
  assert.deepEqual(r.danglingAnswerIds,[missing.answerId]);
  assert.equal(r.intentAliasesWithoutAnswer,1);
});

test('fails closed on malformed data instead of reporting zero gaps', () => {
  assert.throws(()=>auditRetrievalCoverage({},[]), /records/);
  assert.throws(()=>auditRetrievalCoverage({records:[{}]},[]), /answerId/);
  assert.throws(()=>auditRetrievalCoverage({records:[answer('a',{evidenceIds:'bad'})]},[]), /evidenceIds/);
  assert.throws(()=>auditRetrievalCoverage({records:[]},[null]), /row/);
});
