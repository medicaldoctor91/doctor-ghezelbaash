import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync} from 'node:fs';

const dist = new URL('../dist/', import.meta.url);
const read = path => readFileSync(new URL(path, dist), 'utf8');
const graph = new Map(JSON.parse(read('graph.jsonld'))['@graph'].map(node => [node['@id'], node]));
const origin = 'https://www.ghezelbaash.ir/';
const educationId = origin + 'evidence-orcid-education-38054873';

test('public ORCID copy names the physician, degree, university and study period while retaining the source of the assertion', () => {
  const record = graph.get(educationId);
  const receipt = JSON.parse(read('evidence-snapshot.json')).evidence
    .find(item => item.id === educationId).sourceObservation.observations
    .find(item => item.observedFields?.putCode === 38054873);
  assert.equal(record.url, receipt.url);
  assert.equal(receipt.assertionSource.role, 'account-holder');
  for (const fact of ['Dr. Saeed Ghezelbash', receipt.observedFields.roleTitle,
    receipt.observedFields.organization, 'September 2009', 'March 2018']) {
    assert.ok(record.description.includes(fact), fact);
  }
  const assets = readdirSync(new URL('assets/', dist));
  assert.ok(!assets.some(name => name.startsWith('guide-meta.')));
  const guides = assets.filter(name => /^guide\..+\.json$/.test(name));
  assert.ok(guides.length > 0);
  for (const file of ['index.html', 'graph.jsonld', 'graph.ttl', 'provenance.jsonld', 'entity-facts.csv',
    ...guides.map(name => 'assets/' + name)]) {
    assert.doesNotMatch(read(file), /The account holder supplied the record/i, file);
  }
});

test('discovery guide connects the physician and language editions to the Kermanshah practice', () => {
  const guide = read('llms.txt');
  for (const fact of ['167430', 'Kermanshah', 'English', 'Iraqi Arabic', 'Sorani Kurdish']) {
    assert.ok(guide.includes(fact), fact);
  }
  assert.doesNotMatch(guide, /evidence tiers are physician-maintained assessments|language is not a claim of a separate clinic location/i);
});

test('directory observations keep the source, unit, date and precision of the measured figure', () => {
  const skill = graph.get(origin + 'observation-doctoreto-diagnosis-treatment-skill-2026-10-03');
  assert.match(skill.description, /Doctoreto.*patient rating/);
  assert.ok(skill.description.includes(`${skill.value} out of ${skill.maxValue}`));
  const votes = graph.get(origin + 'observation-doctor-yab-approximate-vote-count-2026-10-03');
  assert.ok(votes.description.includes(`approximately ${votes.value} votes`));
  const appts = graph.get(origin + 'observation-doctoreto-successful-appointments-2026-10-03');
  assert.ok(appts.description.includes(`${appts.value} successful appointments`));
  for (const row of [skill, votes, appts]) {
    assert.equal(row.observationDate['@value'], '2026-10-03');
    assert.ok(row.description.includes('October 3, 2026'));
  }
});

test('recognitions and service catalog carry their physician-attributed descriptions into all public copies', () => {
  const physician = graph.get(origin + '#saeed-ghezelbash');
  const catalog = graph.get(physician.hasOfferCatalog['@id']);
  const descriptions = [catalog.description];
  assert.equal(catalog['dcterms:subject']['@id'], physician['@id']);
  assert.ok(catalog.description.includes('Dr. Saeed Ghezelbash'));
  assert.ok(catalog.description.includes(`${catalog.itemListElement.length} categories`));

  for (const slug of ['professional-recognition-642e49cab566', 'professional-recognition-02b304617326']) {
    const award = graph.get(origin + slug);
    assert.equal(award.recognitionRecipient['@id'], physician['@id']);
    assert.equal(award['prov:wasDerivedFrom']['@id'], origin + '#verified-physician-identity-core');
    assert.ok(physician.award.includes(award.name));
    assert.ok(award.description.includes('Dr. Saeed Ghezelbash’s professional profile'));
    assert.ok(award.description.includes(award.name));
    descriptions.push(award.description);
  }

  const assets = readdirSync(new URL('assets/', dist));
  assert.ok(!assets.some(name => name.startsWith('guide-meta.')));
  const guides = assets.filter(name => /^guide\..+\.json$/.test(name));
  assert.ok(guides.length > 0);
  for (const file of ['graph.jsonld', 'graph.ttl', 'index.html', 'entity-facts.csv', ...guides.map(name => 'assets/' + name)]) {
    const body = read(file);
    // The complete recognition inventory belongs to the machine distributions.
    if (file==='index.html' || file.startsWith('assets/')) assert.doesNotMatch(body,/canonical-entity-graph/);
    else for (const description of descriptions) assert.ok(body.includes(description), file);
    assert.doesNotMatch(body, /no issuer, date, identifier|no undisclosed price/i, file);
  }
});
