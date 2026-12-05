import test from 'node:test';
import assert from 'node:assert/strict';
import {SOURCE} from '../src/canonical/source.mjs';
import {closePhysicianAnswerAttribution} from '../src/lib/physician-answer-attribution.mjs';
const origin=SOURCE.canonicalOrigin,pid=origin+'/#saeed-ghezelbash';
const arr=x=>x==null?[]:Array.isArray(x)?x:[x];
const ids=x=>arr(x).map(v=>typeof v==='string'?v:v?.['@id']);
const is=(n,t)=>arr(n?.['@type']).includes(t);
const graph=SOURCE.graph['@graph'],byId=new Map(graph.map(n=>[n['@id'],n])),p=byId.get(pid);
const answers=graph.filter(n=>is(n,'Answer'));
test('every canonical answer is directly reachable from the physician and every explicit medical subject links back',()=>{
  assert.equal(graph.length,1916);
  assert.equal(answers.length,125);
  for(const question of graph.filter(n=>is(n,'Question')))
    assert.equal(question.name['@language'],question.inLanguage);
  assert.equal(ids(p.authoredWork).length,193);
  assert.equal(ids(p.knowsAbout).length,249);
  assert.equal(ids(p.subjectOf).length,173);
  let pairs=0;
  for(const answer of answers){
    assert.equal(answer.text['@language'],answer.inLanguage);
    assert.ok(ids(answer.author).includes(pid));
    assert.ok(ids(p.authoredWork).includes(answer['@id']));
    for(const id of new Set(ids(answer.about))){
      assert.ok(ids(byId.get(id).subjectOf).includes(answer['@id']),id+' '+answer['@id']);
      if(id!==pid)assert.ok(ids(p.knowsAbout).includes(id),id);
      pairs++;
    }
  }
  assert.equal(pairs,150);
  for(const n of graph)for(const id of ids(n.subjectOf)){
    if(is(byId.get(id),'Answer'))assert.ok(ids(byId.get(id).about).includes(n['@id']),'No invented inverse subjectOf');
  }
  assert.equal(ids(p.availableService).length,113);
  assert.equal(ids(p.makesOffer).length,124);
});
test('reconstructs exactly the 278 missing canonical edges; repeat is byte stable',()=>{
  const copy=structuredClone(SOURCE),m=new Map(copy.graph['@graph'].map(n=>[n['@id'],n])),doctor=m.get(pid);
  doctor.authoredWork=arr(doctor.authoredWork).filter(v=>!is(m.get(ids(v)[0]),'Answer'));
  const extra=new Set(['aesthetic-medical-consultation','procedure-botulinum-toxin-chronic-migraine','service-botulinum-toxin-chronic-migraine'].map(s=>origin+'/'+s));
  doctor.knowsAbout=arr(doctor.knowsAbout).filter(v=>!extra.has(ids(v)[0]));
  for(const n of m.values())if(n.subjectOf)n.subjectOf=arr(n.subjectOf).filter(v=>!is(m.get(ids(v)[0]),'Answer'));
  const receipt=closePhysicianAnswerAttribution(copy,doctor);
  assert.equal(receipt.authoredWorkAdded,125);assert.equal(receipt.knowledgeAdded,3);
  assert.equal(receipt.physicianSubjectOfAdded,20);assert.equal(receipt.topicSubjectOfAdded,130);
  const before=JSON.stringify(copy);
  const again=closePhysicianAnswerAttribution(copy,doctor);
  assert.equal(again.authoredWorkAdded+again.knowledgeAdded+again.physicianSubjectOfAdded+again.topicSubjectOfAdded,0);
  assert.equal(JSON.stringify(copy),before);
});
test('refuses an altered author or unjustified inverse',()=>{
  const copy=structuredClone(SOURCE),doctor=copy.graph['@graph'].find(n=>n['@id']===pid);
  const a=copy.graph['@graph'].find(n=>is(n,'Answer'));a.author={'@id':origin+'/other'};
  assert.throws(()=>closePhysicianAnswerAttribution(copy,doctor),/authorship inventory/);
  const bad=structuredClone(SOURCE),p2=bad.graph['@graph'].find(n=>n['@id']===pid),a2=bad.graph['@graph'].find(n=>is(n,'Answer')&&!ids(n.about).includes(pid));
  p2.subjectOf.push({'@id':a2['@id']});
  assert.throws(()=>closePhysicianAnswerAttribution(bad,p2),/Invalid Answer subjectOf/);
});
