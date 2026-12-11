import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {sha256Hex} from './lib/hash.mjs';

// Keep Pages' 100-rule budget without invoking the Function across the whole
// site. The Worker itself still checks exact registered asset and HTML paths.
const routePrefixes=[
 '/media/brand/','/media/images/clinic/','/media/images/physician/','/media/posters/','/media/videos/',
 '/aesthetic-','/botox','/thread-lift',
];

export function mediaWorkerPaths(source){
 const paths=[...new Set(source.graph['@graph'].flatMap(node=>{
  if(![].concat(node['@type']??[]).includes('MediaObject')||typeof node.contentUrl!=='string')return [];
  const url=new URL(node.contentUrl);
  return url.origin===source.canonicalOrigin&&/^\/media\/videos\/.+\.(?:mp4|webm)$/.test(url.pathname)?[url.pathname]:[];
 }))].sort();
 assert.equal(paths.length,8,'Exactly the eight canonical video encodings use the range Worker');
 return paths;
}
export async function renderMediaWorker({distDir,source}){
 const videoPaths=mediaWorkerPaths(source);
 const manifest=await fs.readFile(path.join(distDir,'content-digest-eligibility.json'),'utf8')
  .then(JSON.parse,error=>{if(error.code!=='ENOENT')throw error;return null;});
 const staticTypes={'.avif':'image/avif','.webp':'image/webp','.jpg':'image/jpeg','.jpeg':'image/jpeg',
  '.png':'image/png','.woff2':'font/woff2','.ico':'image/x-icon','.mp4':'video/mp4','.webm':'video/webm'};
 const types=new Map(videoPaths.map(name=>[name,staticTypes[path.extname(name)]]));
 for(const name of Object.keys(manifest?.eligible??{})) types.set(name,staticTypes[path.extname(name)]);
 if(manifest) for(const {path:name,mediaType} of [...source.machineResources,...source.delivery.releaseResources]) {
  if(name.endsWith('.html')||name==='/_headers.content-digest.pending')continue;
  types.set(name,mediaType);
 }
 const paths=[...types.keys()].sort();
 const htmlPaths=manifest?source.routes.resources.map(({path})=>path):[];
 const include=new Set([...paths,...htmlPaths]);
 if(manifest)for(const prefix of routePrefixes){
  const matching=[...include].filter(name=>name.startsWith(prefix));
  if(matching.length<2)continue;
  for(const name of matching)include.delete(name);
  include.add(prefix+'*');
 }
 assert.ok(include.size<=100,'Pages allows at most 100 Worker route rules');
 const media={};
 for(const name of paths){
  if(name==='/integrity-manifest.json'){
   // The manifest inventories _worker.js itself. Hash its served bytes at runtime.
   media[name]={mediaType:types.get(name),runtimeIdentity:true};
   continue;
  }
  const bytes=await fs.readFile(path.join(distDir,name.slice(1)));
  media[name]={bytes:bytes.length,sha256:sha256Hex(bytes),mediaType:types.get(name)};
 }
 const blocks=new Map((await fs.readFile(path.join(distDir,'_headers'),'utf8')).trim().split(/\n\s*\n/).map(block=>{
  const [pattern,...lines]=block.split('\n');
  return [pattern,Object.fromEntries(lines.filter(line=>!line.trimStart().startsWith('!')).map(line=>{
   const colon=line.indexOf(':');assert(colon>0,'Malformed asset header');
   return [line.slice(0,colon).trim(),line.slice(colon+1).trim()];
  }))];
 }));
 const headers=blocks.get('/*');assert(headers,'The range Worker requires global header policy');
 const pathHeaders=Object.fromEntries(paths.filter(name=>blocks.has(name)).map(name=>[name,blocks.get(name)]));
 const runtime=await fs.readFile(new URL('./lib/media-range-worker.mjs',import.meta.url),'utf8');
 return {worker:runtime+`\nexport default createMediaRangeWorker(${JSON.stringify(media)},${JSON.stringify({headers,pathHeaders,htmlPaths})});\n`,routes:JSON.stringify({version:1,include:[...include].sort(),exclude:[]},null,2)+'\n',media};
}
export async function materializeMediaWorker(options){
 const output=await renderMediaWorker(options);
 await fs.writeFile(path.join(options.distDir,'_worker.js'),output.worker);
 await fs.writeFile(path.join(options.distDir,'_routes.json'),output.routes);
 return {nativeVideoRangeFiles:Object.keys(output.media).length};
}
export async function verifyMediaWorker(options){
 const expected=await renderMediaWorker(options);
 assert.equal(await fs.readFile(path.join(options.distDir,'_worker.js'),'utf8'),expected.worker,'Sealed range Worker uses exactly the current video bytes');
 assert.equal(await fs.readFile(path.join(options.distDir,'_routes.json'),'utf8'),expected.routes,'Exact sealed asset routes invoke the range Worker');
 return {nativeVideoRangeFiles:Object.keys(expected.media).length};
}
