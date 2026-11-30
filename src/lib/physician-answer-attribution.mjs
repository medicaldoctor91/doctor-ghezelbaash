/**
 * Physician-centric closure over the existing, authored Answer corpus.
 * The canonical author and about assertions are the source of truth.
 * Do not create services, credentials, authorship, or clinical claims.
 */
const arr=x=>x==null?[]:Array.isArray(x)?x:[x];
const ids=x=>arr(x).map(v=>typeof v==='string'?v:v?.['@id']).filter(Boolean);
const is=(n,t)=>arr(n?.['@type']).includes(t);
const ref=id=>({'@id':id});
const types=new Set(['DefinedTerm','MedicalSpecialty','MedicalProcedure','MedicalTherapy','MedicalCondition','DiagnosticProcedure','MedicalTest','Service','SurgicalProcedure','skos:Concept']);
const append=(n,p,id)=>{
  if(ids(n[p]).includes(id))return 0;
  n[p]=[...arr(n[p]),ref(id)];
  return 1;
};
export function closePhysicianAnswerAttribution(source,physician){
  const graph=source?.graph?.['@graph'], origin=source?.canonicalOrigin;
  const pid=origin+'/#saeed-ghezelbash';
  if(!Array.isArray(graph)||origin!=='https://www.ghezelbaash.ir'||physician?.['@id']!==pid||!is(physician,'Person'))throw Error('Canonical physician identity required');
  const byId=new Map(graph.map(n=>[n['@id'],n]));
  if(byId.size!==graph.length||byId.get(pid)!==physician)throw Error('Canonical node collision or incorrect physician reference');
  const answers=graph.filter(n=>is(n,'Answer')&&ids(n.author).includes(pid));
  const allAnswers=graph.filter(n=>is(n,'Answer'));
  if(answers.length!==125||allAnswers.length!==answers.length)throw Error('Reviewed canonical answer authorship inventory changed');
  const answerIds=new Set(answers.map(n=>n['@id']));
  const aboutPairs=[];
  const subjects=new Set();
  for(const a of answers){
    for(const id of new Set(ids(a.about))){
      const subject=byId.get(id);
      if(!subject)throw Error('Unresolved canonical Answer.about '+id);
      if(id===pid||arr(subject['@type']).some(t=>types.has(t))){
        aboutPairs.push([subject,a]);
        if(id!==pid)subjects.add(id);
      }
    }
  }
  for(const id of ids(physician.authoredWork)){
    const n=byId.get(id);
    if(is(n,'Answer')&&!answerIds.has(id))throw Error('Invalid physician Answer authorship '+id);
  }
  for(const subject of new Set(aboutPairs.map(([n])=>n))){
    for(const id of ids(subject.subjectOf)){
      const a=byId.get(id);
      if(is(a,'Answer')&&(!answerIds.has(id)||!ids(a.about).includes(subject['@id'])))throw Error('Invalid Answer subjectOf '+id);
    }
  }
  let authored=0,knowledge=0,physicianSubjects=0,topicSubjects=0;
  for(const a of answers)authored+=append(physician,'authoredWork',a['@id']);
  for(const id of [...subjects].sort())knowledge+=append(physician,'knowsAbout',id);
  for(const [subject,a] of aboutPairs){
    const added=append(subject,'subjectOf',a['@id']);
    if(subject===physician)physicianSubjects+=added;else topicSubjects+=added;
  }
  return {answerCount:answers.length,authoredWorkAdded:authored,knowledgeAdded:knowledge,physicianSubjectOfAdded:physicianSubjects,topicSubjectOfAdded:topicSubjects,answerSubjectPairs:aboutPairs.length,physicianAuthoredWork:ids(physician.authoredWork).length,physicianKnowsAbout:ids(physician.knowsAbout).length,physicianSubjectOf:ids(physician.subjectOf).length};
}
