import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {buildEvidenceSnapshot, buildCroissant, buildCsvMetadata, buildDcatTurtle, buildKnowledgeXml, buildVCard} from '../src/lib/machine-output.mjs';

const origin = 'https://example.test';
const physicianId = origin + '/#saeed-ghezelbash';
const clinicId = origin + '/clinic';
const sourceFixture = () => ({
  canonicalOrigin: origin,
  edition: '2026-10-14',
  graph: {
    '@context': {'@vocab': 'https://schema.org/'},
    '@graph': [
      {'@id': physicianId, '@type': ['Person', 'IndividualPhysician'], name: 'Saeed Ghezelbash', givenName: 'Saeed', familyName: 'Ghezelbash', email: ['mailto:doctor@example.test', 'research@example.test'], url: origin + '/'},
      {'@id': clinicId, '@type': ['MedicalClinic', 'Organization'], name: 'Example Clinic', email: 'mailto:clinic@example.test', url: origin + '/clinic'},
      {'@id': origin + '/graph.jsonld/dataset', '@type': 'Dataset', name: 'Example dataset', description: 'Example RDF facts', creator: {'@id': physicianId}, publisher: {'@id': physicianId}, license: 'https://creativecommons.org/licenses/by/4.0/', url: origin + '/', version: '1.0.0'},
    ],
  },
  machineResources: [
    {path: '/entity-facts.csv', mediaType: 'text/csv', distributionIri: origin + '/entity-facts.csv/download'},
    {path: '/graph.jsonld', mediaType: 'application/ld+json', distributionIri: origin + '/graph.jsonld/download'},
  ],
});

const soloPracticeFixture = () => {
  const source = sourceFixture();
  const person = source.graph['@graph'][0];
  const clinic = source.graph['@graph'][1];
  clinic['@type'] = ['PhysiciansOffice', 'LocalBusiness'];
  person.owns = {'@id': clinicId};
  person.practicesAt = {'@id': clinicId};
  return source;
};

const unfoldVCard = card => card.replace(/\r\n[ \t]/g, '').split('\r\n').filter(Boolean);

test('CSVW table notes retain the RDF reconstruction instructions as an annotation object', () => {
  const metadata = buildCsvMetadata(sourceFixture());
  assert.ok(Array.isArray(metadata.notes));
  assert.equal(metadata.notes.length, 1);
  assert.match(metadata.notes[0]['http://purl.org/dc/terms/description'],
    /Read object_kind, datatype and language together to reconstruct RDF terms/);
});

test('Croissant contributor references carry the actual Person or Organization graph type', () => {
  const source = sourceFixture();
  source.graph['@graph'][2].publisher = {'@id': clinicId};
  const before = structuredClone(source);
  const output = buildCroissant(source);
  assert.deepEqual(output.creator, {'@id': physicianId, '@type': 'https://schema.org/Person'});
  assert.deepEqual(output.publisher, {'@id': clinicId, '@type': 'https://schema.org/Organization'});
  assert.deepEqual(source, before, 'serialization must not alter the canonical graph');
});

test('Croissant preserves canonical Dataset RDF terms without language-tagging nonlinguistic metadata', () => {
  const source = sourceFixture();
  source.graph['@context'] = {
    '@vocab': 'https://schema.org/',
    url: {'@id': 'https://schema.org/url', '@type': '@id'},
    license: {'@id': 'https://schema.org/license', '@type': '@id'},
  };
  const dataset = source.graph['@graph'][2];
  dataset.datePublished = {'@value': '2026-07-25', '@type': 'http://www.w3.org/2001/XMLSchema#date'};
  dataset.dateModified = {'@value': source.edition, '@type': 'http://www.w3.org/2001/XMLSchema#date'};
  const result = spawnSync(process.env.PYTHON ?? 'python', ['-c', `
import json,sys,rdflib,mlcroissant
from pyld import jsonld
from rdflib.compare import isomorphic
from rdflib.namespace import XSD
value=json.load(sys.stdin)
g=rdflib.Graph().parse(data=json.dumps(value['source']),format='json-ld')
g.parse(data=json.dumps(value['croissant']),format='json-ld',publicID='${origin}/croissant.json')
dataset=rdflib.URIRef('${origin}/graph.jsonld/dataset'); schema=rdflib.Namespace('https://schema.org/')
assert set(g.objects(dataset,schema.url))=={rdflib.URIRef('${origin}/')},'Dataset URL must remain one canonical IRI'
assert set(g.objects(dataset,schema.license))=={rdflib.URIRef('https://creativecommons.org/licenses/by/4.0/')},'License must remain the same IRI'
for prop,date in [(schema.datePublished,'2026-07-25'),(schema.dateModified,'2026-10-14')]:
    assert set(g.objects(dataset,prop))=={rdflib.Literal(date,datatype=XSD.date)},str(prop)
croissant=rdflib.Graph().parse(data=json.dumps(value['croissant']),format='json-ld',publicID='${origin}/croissant.json')
expanded=jsonld.expand(value['croissant'],{'base':'${origin}/croissant.json'})
assert isomorphic(croissant,rdflib.Graph().parse(data=json.dumps(expanded),format='json-ld')),'PyLD expansion must preserve the Croissant RDF graph'
nonlinguistic={schema.url,schema.license,schema.identifier,schema.version,schema.propertyID,schema.value,schema.contentUrl,schema.encodingFormat,rdflib.URIRef('http://purl.org/dc/terms/conformsTo')}
assert not [(s,p,o) for s,p,o in croissant if p in nonlinguistic and isinstance(o,rdflib.Literal) and o.language],'Nonlinguistic metadata must not have a language tag'
for distribution in value['croissant']['distribution']:
    distribution.update(sha256='0'*64,contentSize='1 B')
reader=mlcroissant.Dataset(jsonld=value['croissant'])
assert not reader.metadata.ctx.issues.errors and not reader.metadata.ctx.issues.warnings
print('canonical Dataset terms preserved')
`], {input: JSON.stringify({source: source.graph, croissant: buildCroissant(source)}), encoding: 'utf8', timeout: 30000});
  assert.equal(result.status, 0, result.stderr || result.stdout);
});

test('vCard preserves multiple email addresses as separate addr-spec values', () => {
  const lines = unfoldVCard(buildVCard(sourceFixture(), 'physician'));
  assert.deepEqual(lines.filter(line => line.startsWith('EMAIL:')), ['EMAIL:doctor@example.test', 'EMAIL:research@example.test']);
});

test('clinic vCard declares organization kind and normalizes its single email address', () => {
  const lines = unfoldVCard(buildVCard(sourceFixture(), 'clinic'));
  assert.ok(lines.includes('KIND:org'));
  assert.ok(lines.includes('EMAIL:clinic@example.test'));
  assert.ok(lines.includes('ORG:Example Clinic'));
});

test('solo-practice clinic vCard resolves PhysiciansOffice through the physician relationship', () => {
  const lines = unfoldVCard(buildVCard(soloPracticeFixture(), 'clinic'));
  assert.ok(lines.includes('KIND:org'));
  assert.ok(lines.includes('FN:Example Clinic'));
  assert.ok(lines.includes('ORG:Example Clinic'));
  assert.ok(lines.includes('UID:' + clinicId));
});

test('knowledge XML resolves the solo-practice PhysiciansOffice without MedicalClinic typing', () => {
  const xml = buildKnowledgeXml(soloPracticeFixture());
  assert.ok(xml.includes('<clinic id="' + clinicId + '"><name>Example Clinic</name></clinic>'));
  assert.ok(!xml.includes('<clinic id=""><name></name></clinic>'));
});

test('knowledge XML projects each service provider and channel location from the graph', () => {
  const source = soloPracticeFixture();
  const physicalChannel = origin + '/in-person';
  const onlineChannel = origin + '/online';
  source.graph['@graph'].push(
    {'@id': physicalChannel, '@type': 'ServiceChannel', serviceLocation: {'@id': clinicId}},
    {'@id': onlineChannel, '@type': 'ServiceChannel', serviceUrl: origin + '/contact'},
    {'@id': origin + '/treatment', '@type': 'Service', name: 'Treatment & assessment', provider: {'@id': physicianId}, availableChannel: physicalChannel},
    {'@id': origin + '/consultation', '@type': ['Service'], name: 'Consultation', provider: [{'@id': physicianId}], availableChannel: [{'@id': onlineChannel}, {'@id': physicalChannel}]},
    {'@id': origin + '/online-only', '@type': 'Service', name: 'Online consultation', provider: physicianId, availableChannel: {'@id': onlineChannel}},
  );
  const xml = buildKnowledgeXml(source);
  const physical = `<availableChannel id="${physicalChannel}" serviceLocation="${clinicId}"/>`;
  const online = `<availableChannel id="${onlineChannel}"/>`;
  assert.ok(xml.includes(`<service id="${origin}/treatment" provider="${physicianId}">Treatment &amp; assessment${physical}</service>`));
  assert.ok(xml.includes(`<service id="${origin}/consultation" provider="${physicianId}">Consultation${online}${physical}</service>`));
  assert.ok(xml.includes(`<service id="${origin}/online-only" provider="${physicianId}">Online consultation${online}</service>`));
});

test('vCard folds long Unicode content at 75 UTF-8 octets without corrupting unfolded values', () => {
  const source = sourceFixture();
  const name = 'دکتر سعید قزلباش 🩺 '.repeat(12);
  source.graph['@graph'][0].name = name;
  const card = buildVCard(source, 'physician');
  assert.ok(card.endsWith('\r\n'));
  const physicalLines = card.split('\r\n').filter(Boolean);
  assert.ok(physicalLines.some(line => line.startsWith(' ')), 'long names require continuation lines');
  assert.ok(physicalLines.every(line => Buffer.byteLength(line, 'utf8') <= 75));
  assert.ok(unfoldVCard(card).includes('FN:' + name));
  assert.equal(Buffer.from(card, 'utf8').toString('utf8'), card);
});

test('DCAT distribution media types are IANA identifiers', () => {
  const ttl = buildDcatTurtle(sourceFixture());
  assert.match(ttl, /dcat:mediaType <https:\/\/www\.iana\.org\/assignments\/media-types\/text\/csv>/);
  assert.match(ttl, /dcat:mediaType <https:\/\/www\.iana\.org\/assignments\/media-types\/application\/ld\+json>/);
  assert.doesNotMatch(ttl, /dcat:mediaType "/);
});

test('DCAT emits exact caller-provided bytes and SHA-256 only for measured distributions', () => {
  const digest = '0123456789abcdef'.repeat(4);
  const stats = new Map([['/entity-facts.csv', {bytes: 12345, sha256: digest}]]);
  const ttl = buildDcatTurtle(sourceFixture(), stats);
  const measured = ttl.split('\n').find(line => line.startsWith('<' + origin + '/entity-facts.csv/download>'));
  const unmeasured = ttl.split('\n').find(line => line.startsWith('<' + origin + '/graph.jsonld/download>'));
  assert.match(measured, /dcat:byteSize "12345"\^\^<http:\/\/www\.w3\.org\/2001\/XMLSchema#decimal>/);
  assert.match(measured, /spdx:checksum \[ a spdx:Checksum ; spdx:algorithm spdx:checksumAlgorithm_sha256/);
  assert.ok(measured.includes('spdx:checksumValue "' + digest + '"^^<http://www.w3.org/2001/XMLSchema#hexBinary>'));
  assert.doesNotMatch(unmeasured, /dcat:byteSize|spdx:checksum/);
  assert.match(ttl, /@prefix spdx: <http:\/\/spdx\.org\/rdf\/terms#>/);
});


test('evidence snapshot binds observation dates, owners and issuers to their source records', () => {
  const source = sourceFixture();
  const linked = origin + '/linked';
  const unrelated = origin + '/unrelated';
  const observation = origin + '/observation';
  const issuer = origin + '/issuer';
  const graph = source.graph['@graph'];
  graph[0].subjectOf = [linked, unrelated];
  graph.push(
    {'@id': linked, sourceObservation: observation, owner: {'@id': physicianId}, issuedBy: {'@id': issuer}},
    {'@id': unrelated, sourceObservation: observation, author: [{'@id': physicianId}, {name: 'Unidentified coauthor'}],
      creator: {'@id': clinicId}, publisher: {'@id': issuer}, copyrightHolder: {'@id': physicianId}, verifiedAt: '2026-10-04',
      evidenceAssessment: {'@id': origin + '/assessment'}},
    {'@id': origin + '/assessment', about: {'@id': unrelated}, creator: {'@id': issuer}, publisher: {'@id': clinicId}},
    {'@id': observation, observationDate: {'@value': '2026-10-03'}, observedOnSource: {'@id': linked}},
  );
  const [documented, other] = buildEvidenceSnapshot(source).evidence;
  assert.equal(documented.observedAt, '2026-10-03');
  assert.deepEqual(documented.sourceObservation.observations, [{id: observation, observedAt: documented.observedAt}]);
  assert.equal(documented.sourceOwnership, 'subject-owned');
  assert.equal(documented.issuer, issuer);
  assert.deepEqual(documented.sourceAuthorIds, []);
  assert.deepEqual(other.sourceAuthorIds, [physicianId]);
  assert.deepEqual(other.sourceCreatorIds, [clinicId]);
  assert.deepEqual(other.sourcePublisherIds, [issuer]);
  assert.deepEqual(other.assessments[0].creatorIds, [issuer]);
  assert.deepEqual(other.assessments[0].publisherIds, [clinicId]);
  assert.deepEqual(other.ownerIds, []);
  assert.deepEqual(other.copyrightHolderIds, [physicianId]);
  assert.equal(other.observedAt, null);
  assert.equal(other.sourceOwnership, 'unknown');
  assert.equal(other.independence, 'unknown');
  assert.equal(other.verificationStatus, 'unassessed');
});


test('ORCID record observation preserves the scope and date of an account-holder assertion', async () => {
  const {default: receipts} = await import('../src/canonical/evidence-source-observations.json', {with: {type: 'json'}});
  const {SOURCE} = await import('../src/canonical/source.mjs');
  const [receipt] = receipts;
  const evidence = buildEvidenceSnapshot(SOURCE, receipts).evidence.find(record => record.id === receipt.evidenceIds[0]);
  assert.deepEqual(evidence.sourceObservation.observations, [receipt]);
  assert.equal(evidence.observedAt, '2026-12-05T18:02:27Z');
  assert.equal(receipt.recordModifiedAt, '2026-08-30T23:14:17.543Z');
  assert.equal(receipt.assertionSource.orcid, 'https://orcid.org/0009-0001-9346-8475');
  assert.equal(receipt.observedFields.roleTitle, 'Doctor of Medicine (MD)');
  assert.equal(evidence.sourceHashSha256, '2990460786651d333336221ccdc81e4b2085147b94bbf23eda0cbd0376acba20');
  assert.equal(evidence.issuer, null);
  assert.equal(evidence.verifiedAt, null);
  assert.equal(evidence.contentAssessment.status, 'unassessed');
  assert.equal(evidence.independence, 'unknown');
  assert.equal(evidence.verificationStatus, 'unassessed');
  assert.throws(() => buildEvidenceSnapshot(SOURCE, [{...receipt, url: 'https://example.test/'}]), /source URL differs/);
});


test('the IRIMC profile and credential share one issuing-register observation', async () => {
  const {default: receipts} = await import('../src/canonical/evidence-source-observations.json', {with: {type: 'json'}});
  const {SOURCE} = await import('../src/canonical/source.mjs');
  const rows = buildEvidenceSnapshot(SOURCE, receipts).evidence;
  const ids = ['evidence-irimc', 'irimc-credential-167430'].map(name => SOURCE.canonicalOrigin + '/' + name);
  const observations = ids.map(id => rows.find(row => row.id === id).sourceObservation.observations.find(record => record.assertionSource));
  assert.deepEqual(observations[0], observations[1]);
  const [receipt] = observations;
  assert.deepEqual(receipt.evidenceIds, ids);
  assert.equal(receipt.assertionSource.role, 'issuing-register');
  assert.equal(receipt.observedFields.registrationNumber, '167430');
  assert.equal(receipt.observedFields.licensedCity, 'کرمانشاه');
  assert.equal(receipt.sourceHashSha256, '37403746d230bd488651a73e310419627548b90445cc28036fbabe858227b5e8');
});
