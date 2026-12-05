import {AUTHORED_BODY as canonicalBody} from '../src/canonical/source.mjs';
import {SOURCE as canonicalSource} from '../src/canonical/source.mjs';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import {serializeCanonicalGraph} from '../src/lib/jsonld.mjs';
import {DOI_POLICY, websiteDoiPolicy} from '../src/lib/doi-policy.mjs';

import {
  serializeGraphAsNTriples, serializeEntityFactsCsv, htmlToMarkdown, htmlToPlainText,
  buildRetrievalRecords, serializeAnswersText, buildFactMap, buildKnowledgeXml, buildProvenanceGraph,
  buildVCard, buildLinkset, buildCsvMetadata, buildVoidTurtle, buildDcatTurtle, buildCroissantWithStats, buildDataPackage,
} from '../src/lib/machine-output.mjs';
import { buildEvidenceSnapshot } from '../src/lib/evidence-output.mjs';
import evidenceSourceObservations from '../src/canonical/evidence-source-observations.json' with {type: 'json'};
import { buildClinicalPassages, bindClinicalPassagesToDocuments, anchorClinicalPassages, assignStablePassageIds } from '../src/lib/clinical-passages.mjs';
import { buildShaclTurtle } from '../src/lib/shacl-output.mjs';
import {prepareEnrichment} from '../src/lib/entity-intent-enrichment.mjs';
import {extendEntityProvenance} from '../src/lib/entity-enrichment-provenance.mjs';
import {applyPhysicianAttestation} from '../src/lib/physician-review-attestation.mjs';


const json = (value) => JSON.stringify(value) + '\n';
const sha256 = (value) => createHash('sha256').update(value).digest('hex');
const ensureParent = async (file) => fs.mkdir(path.dirname(file), { recursive: true });
const write = async (distDir, resourcePath, content) => {
  const file = path.join(distDir, resourcePath.replace(/^\//,''));
  await ensureParent(file); await fs.writeFile(file, content); return file;
};

async function collectStats(distDir, source) {
  const stats = new Map();
  for (const resource of source.machineResources) {
    const file = path.join(distDir, resource.path.replace(/^\//,''));
    try {
      const bytes = await fs.readFile(file);
      stats.set(resource.path, { bytes: bytes.byteLength, sha256: sha256(bytes) });
    } catch (error) { if (error.code !== 'ENOENT') throw error; }
  }
  return stats;
}

export async function materializeMachineResources({ source, authoredBody, distDir }) {
  if (!source?.graph?.['@graph'] || !Array.isArray(source.machineResources)) throw new Error('Canonical source and machine resource registry required');
  if (typeof authoredBody !== 'string' || !authoredBody.trim()) throw new Error('Complete authored body required');
  const outputs = new Map();
  outputs.set('/doi-policy.json', json(websiteDoiPolicy()));
  const graphTtl = serializeGraphAsNTriples(source.graph);
  for (const name of ['instruction_examples_fa_market_positioning.jsonl', 'market-positioning-evidence.json', 'positioning-strategy.json']) {
    outputs.set('/enrichment/' + name, await fs.readFile(new URL('../src/canonical/enrichment/' + name, import.meta.url), 'utf8'));
  }
  outputs.set('/graph.jsonld', serializeCanonicalGraph(source.graph) + '\n');
  outputs.set('/graph.ttl', graphTtl);
  outputs.set('/shapes.ttl', buildShaclTurtle(source));
  outputs.set('/entity-facts.csv', serializeEntityFactsCsv(source.graph));
  outputs.set('/entity-facts.csv-metadata.json', json(buildCsvMetadata(source)));
  const retrievalRecords = buildRetrievalRecords(source);
  outputs.set('/answers.txt', serializeAnswersText(retrievalRecords));
  outputs.set('/fact-map.json', json(buildFactMap(source, retrievalRecords)));
  outputs.set('/knowledge.xml', buildKnowledgeXml(source));
  outputs.set('/llms.txt', source.machineProjection.discoveryGuide.trimEnd() + '\n');
  outputs.set('/index.md', htmlToMarkdown(authoredBody));
  outputs.set('/llms-full.txt', `Canonical entity: ${source.canonicalOrigin}/#saeed-ghezelbash\nCanonical page: ${source.canonicalOrigin}/\nEdition: ${source.edition}\nZenodo collection (latest version): ${DOI_POLICY.concept.url}\nExact archived snapshot ${DOI_POLICY.currentArchive.packagingVersion}: ${DOI_POLICY.currentArchive.url}\n\n${htmlToPlainText(authoredBody)}\n`);
  outputs.set('/provenance.jsonld', json(buildProvenanceGraph(source, retrievalRecords)));
  outputs.set('/evidence-snapshot.json', json(buildEvidenceSnapshot(source, evidenceSourceObservations)));
  let clinicalPassages = buildClinicalPassages(source, authoredBody);
  const documents = new Map();
  for (const route of source.routes.resources) {
    try { documents.set(source.canonicalOrigin + route.path, await fs.readFile(path.join(distDir, route.path === '/' ? 'index.html' : route.path.slice(1) + '.html'), 'utf8')); }
    catch (error) { if (error.code !== 'ENOENT') throw error; }
  }
  if (documents.size === source.routes.resources.length) {
    clinicalPassages = bindClinicalPassagesToDocuments(source, clinicalPassages, documents);
    const original = new Map(documents);
    clinicalPassages = anchorClinicalPassages(clinicalPassages, documents);
    for (const [url, html] of documents) {
      if (html === original.get(url)) continue;
      const pathname = new URL(url).pathname;
      await fs.writeFile(path.join(distDir, pathname === '/' ? 'index.html' : pathname.slice(1) + '.html'), html);
    }
  }
  clinicalPassages = assignStablePassageIds(clinicalPassages);
  outputs.set('/clinical-passages.jsonl', clinicalPassages.map(json).join(''));
  // Preview the actual production materialization path. All descriptors and
  // integrity checks are generated AFTER this step, never patched after sealing.
  // A preview is not a released archive or physician-approved clinical review.
  const reviewedMode=process.env.ENTITY_ENRICHMENT_REVIEWED==='1';
  const previewMode=process.env.ENTITY_ENRICHMENT_PREVIEW==='1';
  if(reviewedMode&&previewMode)throw Error('Select one annotation materialization mode');
  if (reviewedMode||previewMode) {
    if (process.env.RELEASE_PLAN_PATH || process.env.PREPARE_RESERVED_DOI) throw Error('Integrated preview cannot execute an authorized publication build');
    if (documents.size !== source.routes.resources.length) throw Error('Integrated preview requires all built canonical pages');
    const rawConfig = await fs.readFile(new URL('../src/canonical/answer-enrichment.json', import.meta.url));
    const config = JSON.parse(rawConfig);
    const queryRows = (await fs.readFile(new URL('../src/canonical/query-matrix.jsonl', import.meta.url), 'utf8')).split(/\r?\n/).filter(x=>x.trim()).map(JSON.parse);
    let result = prepareEnrichment({graph:source.graph,factMap:buildFactMap(source,retrievalRecords),queryRows,passages:clinicalPassages,config});
    if(reviewedMode){
      const receipt=JSON.parse(await fs.readFile(new URL('../src/canonical/answer-enrichment-approval.json',import.meta.url),'utf8'));
      result=applyPhysicianAttestation(result,rawConfig,receipt,result.factMap.canonicalEntity);
    }
    if(result.report.queryConflicts.length || result.report.mappedAnswerCount!==retrievalRecords.length) throw Error('Incomplete integrated retrieval coverage');
    const factMap={...result.factMap,enrichment:{...result.factMap.enrichment,distributionStatus:reviewedMode?'physician-reviewed-current-distribution':'unpublished-integrated-preview',archiveDoi:null,clinicalReview:reviewedMode?'physician-reviewed':'pending-physician-review'},intentCoverage:result.coverage,enrichmentReport:result.report};
    outputs.set('/fact-map.json',json(factMap));
    outputs.set('/answers.txt',serializeAnswersText(factMap.records));
    outputs.set('/provenance.jsonld',json(extendEntityProvenance(buildProvenanceGraph(source,retrievalRecords),source.graph,factMap,config)));
    outputs.set('/clinical-passages.jsonl',result.passages.map(json).join(''));
    outputs.set('/llms.txt',outputs.get('/llms.txt').trimEnd()+'\n\n'+(reviewedMode?'Physician-approved current retrieval annotations: /fact-map.json and /provenance.jsonld identify the approving physician, exact configuration digest and approval scope. In the passage corpus, reviewedBy and lastReviewed describe the source page. annotationReviewStatus describes the separate passage annotation review. These current annotations are not part of the original immutable DOI snapshot.':'Unpublished integrated retrieval preview: /fact-map.json and /provenance.jsonld provide physician-centered answer attribution, intent vocabulary and proposed assertion-specific evidence; review status is explicit.')+'\n');
  }
  outputs.set('/physician-expertise.md', await fs.readFile(new URL('../src/canonical/physician-expertise.md', import.meta.url), 'utf8'));
  outputs.set('/doctor.vcf', buildVCard(source, 'physician'));
  outputs.set('/clinic.vcf', buildVCard(source, 'clinic'));
  outputs.set('/linkset.json', json(buildLinkset(source)));
  outputs.set('/void.ttl', buildVoidTurtle(source, graphTtl.split('\n').filter(Boolean).length));

  for (const [resourcePath, content] of outputs) await write(distDir, resourcePath, content);
  let stats = await collectStats(distDir, source);
  // Measure stable distributions before the catalogs that describe their hashes.
  // A DCAT self-checksum, or a checksum of a manifest that hashes DCAT, is cyclic.
  // The final release integrity manifest independently measures all three files.
  for (const catalogPath of ['/dcat.ttl', '/datapackage.json', '/croissant.json']) stats.delete(catalogPath);
  outputs.set('/dcat.ttl', buildDcatTurtle(source, stats));
  await write(distDir, '/dcat.ttl', outputs.get('/dcat.ttl'));
  stats = await collectStats(distDir, source);
  // Never hash stale/self-referential catalog output left by a prior run.
  stats.delete('/datapackage.json');stats.delete('/croissant.json');
  await write(distDir, '/datapackage.json', json(buildDataPackage(source, stats)));
  stats = await collectStats(distDir, source);
  stats.delete('/croissant.json');
  await write(distDir, '/croissant.json', json(buildCroissantWithStats(source, stats)));
  const paths = [...outputs.keys(), '/datapackage.json', '/croissant.json'];
  const declared = new Set(source.machineResources.map((resource) => resource.path));
  for (const resourcePath of paths) if (!declared.has(resourcePath)) throw new Error(`Materializer emitted undeclared resource: ${resourcePath}`);
  return { paths };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
  const source = canonicalSource;
  const authoredBody = canonicalBody;
  const distDir = path.resolve(process.argv[2] ?? path.join(root, 'dist'));
  console.log(JSON.stringify(await materializeMachineResources({ source, authoredBody, distDir }), null, 2));
}
