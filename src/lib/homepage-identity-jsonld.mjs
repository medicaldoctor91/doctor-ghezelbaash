import {serializeInlineJsonLd} from './jsonld.mjs';

const origin = 'https://www.ghezelbaash.ir';
const base = origin + '/';
const schema = 'https://schema.org/';
const ontology = base + 'ontology/';
const standardPrefixes = {
  rdf: 'http://www.w3.org/1999/02/22-rdf-syntax-ns#',
  rdfs: 'http://www.w3.org/2000/01/rdf-schema#',
  owl: 'http://www.w3.org/2002/07/owl#',
  xsd: 'http://www.w3.org/2001/XMLSchema#',
  skos: 'http://www.w3.org/2004/02/skos/core#',
  prov: 'http://www.w3.org/ns/prov#',
  dcterms: 'http://purl.org/dc/terms/',
  sh: 'http://www.w3.org/ns/shacl#',
  dcat: 'http://www.w3.org/ns/dcat#',
  oa: 'http://www.w3.org/ns/oa#',
  foaf: 'http://xmlns.com/foaf/0.1/',
};
const prefixes = {...standardPrefixes, schema, kg: ontology, site: base};
const outputContext = {'@vocab': schema, '@base': base, ...standardPrefixes};
const sourceMetadata = {'@version': 1.1, '@vocab': schema, ...prefixes};
const globalReferences = new Set((
  'url image sameAs contentUrl thumbnailUrl license codeRepository serviceUrl hasMap additionalType ' +
  'target acquireLicensePage isBasedOn inDefinedTermSet relatedLink mainEntityOfPage author publisher ' +
  'creator provider reviewedBy logo primaryImageOfPage address geo thumbnail video hasCredential ' +
  'hasOccupation alumniOf medicalSpecialty nationality practicesAt founder location contactPoint ' +
  'breadcrumb mainEntity item'
).split(' ').map(term => schema + term));
const identityReferences = new Set([
  ...(
    'about affiliation areaServed containedInPlace hasCertification hasOfferCatalog hospitalAffiliation ' +
    'identifier isPartOf knowsAbout mainContentOfPage memberOf openingHoursSpecification owner owns ' +
    'publishingPrinciples specialty subjectOf workLocation'
  ).split(' ').map(term => schema + term),
  ...['authoredWork', 'hasProfessionalRecognition', 'holdsProfessionalRole', 'researchOutput']
    .map(term => ontology + term),
]);
const identitySubjects = new Set([
  'webpage', '#saeed-ghezelbash', 'dr-saeed-ghezelbash-aesthetic-clinic-kermanshah', 'website',
  'saeed-ghezelbash-research-education-and-clinical-decisions#webpage',
].map(term => base + term));
const absoluteIri = /^[A-Za-z][A-Za-z0-9+.-]*:/;
const valueKeywords = new Set(['@value', '@language', '@index']);

function expandIri(value, useVocabulary = false) {
  if (typeof value !== 'string' || !value) throw new Error('Expected a nonempty JSON-LD IRI');
  const colon = value.indexOf(':');
  if (colon !== -1) {
    const prefix = value.slice(0, colon);
    if (Object.hasOwn(prefixes, prefix)) return prefixes[prefix] + value.slice(colon + 1);
    if (absoluteIri.test(value) || value.startsWith('_:')) return value;
    throw new Error('Unexpected IRI syntax: ' + value);
  }
  if (useVocabulary && !value.startsWith('@')) return schema + value;
  throw new Error('Unexpected unresolved source IRI: ' + value);
}

function compactVocabulary(iri) {
  if (iri.startsWith(schema)) return iri.slice(schema.length);
  for (const [prefix, namespace] of Object.entries(standardPrefixes)) {
    if (iri.startsWith(namespace)) return prefix + ':' + iri.slice(namespace.length);
  }
  return iri;
}

function sourceCoercions(context) {
  const coercions = new Map();
  for (const [key, expected] of Object.entries(sourceMetadata)) {
    if (context?.[key] !== expected) throw new Error('Unexpected source context term: ' + key);
  }
  for (const [key, definition] of Object.entries(context)) {
    if (Object.hasOwn(sourceMetadata, key)) continue;
    if (key.startsWith('@') || definition?.['@type'] !== '@id' ||
        Object.keys(definition).some(property => property !== '@type' && property !== '@id')) {
      throw new Error('Unsupported source context mapping: ' + key);
    }
    const iri = Object.hasOwn(definition, '@id')
      ? expandIri(definition['@id'], true) : expandIri(key, true);
    coercions.set(key, iri);
  }
  return coercions;
}

function shorterReference(iri, predicate, isIdentitySubject) {
  const protectedReference = globalReferences.has(predicate) ||
    (isIdentitySubject && identityReferences.has(predicate));
  if (protectedReference || !iri.startsWith(base)) return iri;
  const relative = iri.slice(origin.length);
  if (!relative.startsWith('//') && new URL(relative, base).href === iri) return relative;
  return iri;
}

/** Keep the reviewed full graph in the homepage's active script and Reader payload. */
export function serializeHomepageIdentityGraph(graph) {
  if (!Array.isArray(graph?.['@graph']) || Object.keys(graph).some(key => key !== '@context' && key !== '@graph')) {
    throw new Error('Unexpected full homepage graph document');
  }
  const coercions = sourceCoercions(graph['@context']);
  function visit(value, predicate, coerced, isIdentitySubject = false) {
    if (Array.isArray(value)) return value.map(item => visit(item, predicate, coerced, isIdentitySubject));
    if (typeof value === 'string' && coerced) {
      return {'@id': shorterReference(expandIri(value), predicate, isIdentitySubject)};
    }
    if (!value || typeof value !== 'object') return value;
    const reference = Object.keys(value).length === 1 && Object.hasOwn(value, '@id');
    const result = Object.create(null);
    for (const [key, entry] of Object.entries(value)) {
      if (key === '@id') {
        const id = expandIri(entry);
        result[key] = reference ? shorterReference(id, predicate, isIdentitySubject) : id;
      } else if (key === '@type') {
        const type = term => compactVocabulary(expandIri(term, true));
        result[key] = Array.isArray(entry) ? entry.map(type) : type(entry);
      } else if (key === '@list' || key === '@set') {
        result[key] = visit(entry, predicate, coerced, isIdentitySubject);
      } else if (valueKeywords.has(key)) {
        result[key] = entry;
      } else {
        if (key.startsWith('@')) throw new Error('Unsupported homepage JSON-LD keyword: ' + key);
        const resolved = coercions.get(key) ?? expandIri(key, true);
        const outputKey = compactVocabulary(resolved);
        if (Object.hasOwn(result, outputKey)) throw new Error('Colliding homepage JSON-LD property: ' + outputKey);
        result[outputKey] = visit(entry, resolved, coercions.has(key), isIdentitySubject && predicate === undefined);
      }
    }
    return result;
  }
  const ids = new Set();
  const nodes = graph['@graph'].map(node => {
    const id = node?.['@id'];
    if (!absoluteIri.test(id ?? '') || expandIri(id) !== id || ids.has(id) || Object.keys(node).length === 1) {
      throw new Error('Expected a unique absolute canonical subject with defining properties: ' + id);
    }
    ids.add(id);
    return visit(node, undefined, false, identitySubjects.has(id));
  });
  return serializeInlineJsonLd({'@context': outputContext, '@graph': nodes});
}
