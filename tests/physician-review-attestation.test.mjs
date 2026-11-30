import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {verifyPhysicianAttestation,applyPhysicianAttestation} from '../src/lib/physician-review-attestation.mjs';

const raw=readFileSync(new URL('../src/canonical/answer-enrichment.json',import.meta.url));
const receipt=JSON.parse(readFileSync(new URL('../src/canonical/answer-enrichment-approval.json',import.meta.url)));
test('explicit first-party physician approval is bound to the exact 125 annotations and 31 evidence links',()=>{
  const r=verifyPhysicianAttestation(raw,receipt,receipt.reviewerId);
  assert.equal(r.reviewStatus,'physician-reviewed');
  assert.equal(r.approvalStatus,'physician-approved');
  assert.equal(r.approvedConfig.answerCount,125);
  assert.equal(r.approvedConfig.evidenceBindingCount,31);
  assert.match(r.approvedConfig.sha256,/^[0-9a-f]{64}$/);
  assert.throws(()=>verifyPhysicianAttestation(Buffer.concat([raw,Buffer.from(' ')]),receipt,receipt.reviewerId),/source changed/);
  assert.throws(()=>verifyPhysicianAttestation(raw,receipt,'urn:other-person'),/Invalid reviewer/);
  assert.throws(()=>verifyPhysicianAttestation(raw,{...receipt,approvalStatus:'pending'},receipt.reviewerId),/approval required/);
});
