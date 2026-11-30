import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { prepareEnrichment } from '../src/lib/entity-intent-enrichment.mjs';
import { extendEntityProvenance } from '../src/lib/entity-enrichment-provenance.mjs';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const [distArg='dist',outArg='entity-enrichment-candidate',queryArg='src/canonical/query-matrix.jsonl']=process.argv.slice(2);
const dist=path.resolve(root,distArg),out=path.resolve(root,outArg),queryPath=path.resolve(root,queryArg);
if(out===dist||out.startsWith(dist+path.sep)||dist.startsWith(out+path.sep)||out===root||!out.startsWith(root+path.sep))throw new Error('Candidate output must be an isolated directory inside the repository');
const readJSON=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const readJSONL=async p=>(await fs.readFile(p,'utf8')).split(/\r?\n/).filter(x=>x.trim()).map(JSON.parse);
const [graph,factMap,queryRows,passages,config,provenance]=await Promise.all([readJSON(path.join(dist,'graph.jsonld')),readJSON(path.join(dist,'fact-map.json')),readJSONL(queryPath),readJSONL(path.join(dist,'clinical-passages.jsonl')),readJSON(path.join(root,'src/canonical/answer-enrichment.json')),readJSON(path.join(dist,'provenance.jsonld'))]);
const result=prepareEnrichment({graph,factMap,queryRows,passages,config});
const enrichedProvenance=extendEntityProvenance(provenance,graph,result.factMap,config);
await fs.mkdir(out,{recursive:true});
const write=(name,value)=>fs.writeFile(path.join(out,name),JSON.stringify(value,null,2)+'\n');
const writeRows=(name,rows)=>fs.writeFile(path.join(out,name),rows.map(r=>JSON.stringify(r)).join('\n')+'\n');
await Promise.all([write('fact-map.json',result.factMap),writeRows('query-matrix.jsonl',result.queryRows),writeRows('clinical-passages.jsonl',result.passages),write('intent-coverage.json',result.coverage),write('enrichment-report.json',result.report),write('provenance.jsonld',enrichedProvenance)]);
const inputInventory={};
for(const name of ['graph.jsonld','fact-map.json','clinical-passages.jsonl','provenance.jsonld']){const bytes=await fs.readFile(path.join(dist,name));inputInventory[name]={bytes:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')}}
const outputNames=['fact-map.json','query-matrix.jsonl','clinical-passages.jsonl','intent-coverage.json','enrichment-report.json','provenance.jsonld'];
const inventory={};
for(const name of outputNames){const bytes=await fs.readFile(path.join(out,name));inventory[name]={bytes:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')}}
const checkoutCommit=execFileSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'}).trim();
await write('candidate-manifest.json',{schemaVersion:1,status:'unpublished-successor-candidate',canonicalEntity:factMap.canonicalEntity,canonicalContentBaseline:config.baseline,checkoutCommit,archiveDoi:null,clinicalReview:'pending-physician-review',inputs:inputInventory,files:inventory});
console.log(JSON.stringify(result.report,null,2));
