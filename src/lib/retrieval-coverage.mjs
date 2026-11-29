/** Audit canonical retrieval records without modifying source or asserting evidentiary relevance. */
export function auditRetrievalCoverage(factMap, queryRows) {
  if (!Array.isArray(factMap?.records)) throw new TypeError('factMap.records must be an array');
  if (!Array.isArray(queryRows)) throw new TypeError('queryRows must be an array');
  const isId = value => typeof value === 'string' && value.trim().length > 0;
  const sorted = values => [...values].sort();
  const has = (record, key) => {
    if (!Array.isArray(record[key]) || !record[key].every(isId)) throw new TypeError(`${key} must be an array of nonempty strings`);
    return record[key].length > 0;
  };
  const answers = new Map(), duplicates = new Set();
  for (const record of factMap.records) {
    if (!isId(record?.answerId)) throw new TypeError('answerId must be a nonempty string');
    const flags = Object.fromEntries(['evidenceIds','claimEvidenceIds','entityEvidenceIds','reviewedBy'].map(key => [key, has(record,key)]));
    if (answers.has(record.answerId)) { duplicates.add(record.answerId); continue; }
    answers.set(record.answerId, flags);
  }
  const mapped = new Set(), dangling = new Set();
  let intentAliasCount=0, serviceAliasCount=0, intentAliasesWithoutAnswer=0, aliasesWithEvidenceRefs=0;
  for (const row of queryRows) {
    if (!row || typeof row !== 'object' || Array.isArray(row)) throw new TypeError('query row must be an object');
    if (row.stable_evidence_refs !== undefined && has(row,'stable_evidence_refs')) aliasesWithEvidenceRefs++;
    if (row.row_kind === 'service_alias') { serviceAliasCount++; continue; }
    if (row.row_kind !== 'intent_alias') continue;
    intentAliasCount++;
    if (!isId(row.answer_id)) { intentAliasesWithoutAnswer++; continue; }
    (answers.has(row.answer_id) ? mapped : dangling).add(row.answer_id);
  }
  const withField = key => [...answers.values()].filter(flags => flags[key]).length;
  return {
    answerCount:answers.size, queryRowCount:queryRows.length, mappedAnswerCount:mapped.size,
    intentAliasCount, serviceAliasCount, intentAliasesWithoutAnswer, aliasesWithEvidenceRefs,
    answersWithEvidence:withField('evidenceIds'), answersWithClaimEvidence:withField('claimEvidenceIds'),
    answersWithEntityEvidence:withField('entityEvidenceIds'), answersWithReviewer:withField('reviewedBy'),
    unmappedAnswerIds:sorted([...answers.keys()].filter(id=>!mapped.has(id))),
    answersWithoutEvidenceIds:sorted([...answers].filter(([,flags])=>!flags.evidenceIds).map(([id])=>id)),
    danglingAnswerIds:sorted(dangling), duplicateAnswerIds:sorted(duplicates),
  };
}
