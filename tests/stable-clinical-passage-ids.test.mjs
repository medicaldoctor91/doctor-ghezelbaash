import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {assignStablePassageIds} from '../src/lib/clinical-passages.mjs';
import published from '../src/canonical/published-passage-ids.json' with {type: 'json'};
import revisions from '../src/canonical/passage-text-revisions.json' with {type: 'json'};

const hash = value => createHash('sha256').update(value).digest('hex');
const origin = 'https://www.ghezelbaash.ir';
const prefix = origin + '/clinical-passages.jsonl#passage-';
const corpus = readFileSync(new URL('../dist/clinical-passages.jsonl', import.meta.url), 'utf8').trim().split('\n').map(JSON.parse);

test('published passage identities resolve in the delivered corpus after anchor refinement', () => {
  const identifiers = new Map(corpus.map(row => [row.passageId, row]));
  assert.equal(identifiers.size, corpus.length);
  // Six b69cbed passages lacked exact source/language/text matches at review:
  // one professional registration statement and five localized contact instructions.
  const changedAtReview = new Set([
    'd9ddea4ddc92b111800583eba5fa6edd3e31f1ac9d9555a401c358780212cbb3',
    '50b2666bbc94ce9b893e7ae3c47cdfa375111fca4fbc8be261318fc7a84ca004',
    '25a94c1c41509ded0362055a9ae46a44baaced079bc7110388533b39665747cb',
    'e40436a088b31233322ec67d25035134090e42225640bc914177514299f1452f',
    '3c5f5c66568e6c88a5a8a333b3a455e148010986dc207df6fd1921106977c905',
    'ae4de43c37dc1097065c1c5029b468cf0977adb87ce9ba10e4d50755d0f7c41d',
  ]);
  assert.equal(Object.keys(published).length, 3276);
  for (const suffix of Object.values(published)) {
    if (!changedAtReview.has(suffix)) assert.ok(identifiers.has(prefix + suffix), suffix);
  }
  for (const row of corpus) {
    const key = hash(JSON.stringify([row.sourceUrl, row.language, hash(row.text)]));
    if (published[key]) {
      const match = identifiers.get(prefix + published[key]);
      assert.ok(match, row.htmlUrl);
      assert.deepEqual([match.sourceUrl, match.language, match.text], [row.sourceUrl, row.language, row.text]);
    }
  }

  // This public citation from b69cbed moved from a heading to the paragraph itself.
  const cited = identifiers.get(prefix + '514d882894f333fe20c67a8c3fad3598326b24ec23f263684cccda21b26a9863');
  assert.ok(cited);
  assert.equal(cited.sourceUrl, origin + '/diagnosis-before-aesthetic-treatment-selection');
  assert.equal(cited.textHashSha256, '2dcc0540915effb7f5577d9904ea0750eaea0c5d33c146869300e134c213ca96');
  assert.equal(cited.htmlUrl, cited.sourceUrl + '#' + cited.htmlId);
  const html = readFileSync(new URL('../dist/diagnosis-before-aesthetic-treatment-selection.html', import.meta.url), 'utf8');
  assert.ok(html.includes('id="' + cited.htmlId + '"'));
  const moved = {...cited, passageId: 'urn:other', htmlId: 'another-anchor', htmlUrl: cited.sourceUrl + '#another-anchor', sourceHashSha256: hash('changed representation'), edition: 'another-edition'};
  assert.equal(assignStablePassageIds([moved])[0].passageId, cited.passageId);
});

test('new IDs ignore mutable anchors and distinguish repeated text in different sections', () => {
  const base = {sourceUrl: origin + '/fixture', language: 'en', text: 'Repeated text', textHashSha256: hash('Repeated text'), passageId: 'urn:input'};
  const first = {...base, htmlId: 'old', headingPath: ['A']};
  const second = {...base, htmlId: 'other', headingPath: ['B']};
  const [a, b] = assignStablePassageIds([first, second]);
  assert.notEqual(a.passageId, b.passageId);
  const updates = assignStablePassageIds([second, {...first, htmlId: 'changed'}]);
  assert.deepEqual(updates.map(row => row.passageId), [b.passageId, a.passageId]);
  assert.equal(assignStablePassageIds([first])[0].passageId, a.passageId);
  assert.notEqual(assignStablePassageIds([{...first, language: 'fr'}])[0].passageId, a.passageId);
  assert.notEqual(assignStablePassageIds([{...first, sourceUrl: origin + '/other'}])[0].passageId, a.passageId);
});

test('editorial revisions retain published citations and checksum their current text', () => {
  const rows = new Map(corpus.map(row => [row.passageId, row]));
  for (const rev of revisions) {
    const originalKey = hash(JSON.stringify([rev.sourceUrl, rev.language, rev.originalTextHashSha256]));
    const id = prefix + (published[originalKey] ?? originalKey);
    const row = rows.get(id);
    assert.ok(row, id);
    assert.equal(row.sourceUrl, rev.sourceUrl);
    assert.equal(row.language, rev.language);
    assert.equal(hash(row.text), rev.textHashSha256);
    assert.equal(row.textHashSha256, rev.textHashSha256);
    const {htmlUrl, language, headingPath, text} = row;
    assert.equal(row.sourceHashSha256, hash(JSON.stringify({htmlUrl, language, headingPath, text})));
    if (new URL(row.sourceUrl).pathname !== '/') {
      assert.equal(row.htmlId, 'passage-' + rev.originalTextHashSha256.slice(0, 24));
    }
    assert.notEqual(assignStablePassageIds([{...row, sourceUrl: origin + '/another-page'}])[0].passageId, id);
    assert.notEqual(assignStablePassageIds([{...row, language: 'es'}])[0].passageId, id);
  }
});
