import assert from 'node:assert/strict';
import test from 'node:test';
import {createHash} from 'node:crypto';
import {createMediaRangeWorker} from '../build/lib/media-range-worker.mjs';
const bytes=Uint8Array.from({length:128},(_,i)=>i);
const hex=createHash('sha256').update(bytes).digest('hex');
const digest=b=>'sha-256=:'+createHash('sha256').update(b).digest('base64')+':';
const etag=`"${hex}"`,url='https://www.ghezelbaash.ir/media/test.mp4';
const policy={headers:{'X-Content-Type-Options':'nosniff','Content-Signal':'search=yes'}};
const media={'/media/test.mp4':{bytes:bytes.length,sha256:hex,mediaType:'video/mp4'}};
function harness({legacy=false,corrupt=false,digestHeader=digest(bytes)}={}){
 const original=globalThis.caches;let cached,fetches=0,puts=0,cacheKey;
 const full=()=>new Response(bytes,{headers:{...(digestHeader===null?{}:{'Content-Digest':digestHeader}),'Last-Modified':'Tue, 20 Oct 2026 00:00:00 GMT','Content-Length':'128','ETag':etag,'Link':'<old>; rel=canonical'}});
 if(legacy)cached=full();
 globalThis.caches={default:{async match(k){cacheKey=k.url;return cached?.clone();},async put(k,r){puts++;cacheKey=k.url;cached=r;}}};
 const worker=createMediaRangeWorker(media,policy);
 const env={ASSETS:{async fetch(req){fetches++;assert.equal(req.headers.get('Range'),null);assert.equal(req.headers.get('Accept-Encoding'),'identity');return corrupt?new Response(new Uint8Array(128)):full();}}};
 return {async fetch(headers={},method='GET'){return worker.fetch(new Request(url,{headers,method}),env);},state:()=>({fetches,puts,cacheKey}),restore(){globalThis.caches=original;}};
}
for(const legacy of [false,true])test(`partial digests cover exact returned bytes (${legacy?'legacy cache':'cold upstream'})`,async()=>{
 const h=harness({legacy});try{
  for(const [range,start,end] of [['bytes=0-63',0,63],['bytes=-9',119,127],['bytes=120-',120,127],['bytes=120-999',120,127]]){
   const r=await h.fetch({Range:range});const actual=new Uint8Array(await r.arrayBuffer());assert.equal(r.status,206);assert.deepEqual(actual,bytes.slice(start,end+1));assert.equal(r.headers.get('Content-Digest'),digest(actual));assert.equal(r.headers.get('Content-Range'),`bytes ${start}-${end}/128`);assert.equal(r.headers.get('Content-Length'),String(end-start+1));assert.equal(r.headers.get('ETag'),etag);assert.equal(r.headers.get('X-Content-Type-Options'),'nosniff');assert.equal(r.headers.get('Link'),null);
  }
  assert.equal(h.state().fetches,legacy?0:1);assert.equal(h.state().puts,legacy?0:1);assert.equal(new URL(h.state().cacheKey).searchParams.get('sealed-media'),hex);
 }finally{h.restore();}
});
test('full GET, matching and mismatching If-Range preserve full digest and validators',async()=>{
 const h=harness();try{
  for(const headers of [{},{Range:'bytes=0-9','If-Range':'"different"'},{Range:'bytes=0-9','If-Range':'Mon, 19 Oct 2026 00:00:00 GMT'},{Range:'bytes=9-2'}]){
   const r=await h.fetch(headers);assert.equal(r.status,200);assert.deepEqual(new Uint8Array(await r.arrayBuffer()),bytes);assert.equal(r.headers.get('Content-Digest'),digest(bytes));assert.equal(r.headers.get('ETag'),etag);
  }
  for(const value of [etag,'Wed, 21 Oct 2026 00:00:00 GMT']){const r=await h.fetch({Range:'bytes=0-9','If-Range':value});assert.equal(r.status,206);assert.equal(r.headers.get('Content-Digest'),digest(bytes.slice(0,10)));}
 }finally{h.restore();}
});
test('empty HEAD, 304 and 416 never inherit a full-body Content-Digest',async()=>{
 const h=harness({legacy:true});try{
  for(const [headers,method,status] of [[{},'HEAD',200],[{'If-None-Match':etag},'GET',304],[{'If-Modified-Since':'Wed, 21 Oct 2026 00:00:00 GMT'},'GET',304],[{Range:'bytes=200-'},'GET',416]]){
   const r=await h.fetch(headers,method);assert.equal(r.status,status);assert.equal((await r.arrayBuffer()).byteLength,0);assert.equal(r.headers.get('Content-Digest'),null);assert.equal(r.headers.get('ETag'),etag);if(method==='HEAD')assert.equal(r.headers.get('Content-Length'),'128');if(status===416)assert.equal(r.headers.get('Content-Range'),'bytes */128');
  }
 }finally{h.restore();}
});
test('full video digests come from sealed metadata when upstream or cached headers omit or misstate them',async()=>{
 for(const legacy of [false,true])for(const digestHeader of [null,'sha-256=:obsolete:']){
  const h=harness({legacy,digestHeader});try{
   const full=await h.fetch();assert.equal(full.status,200);assert.equal(full.headers.get('Content-Digest'),digest(bytes));assert.deepEqual(new Uint8Array(await full.arrayBuffer()),bytes);
   const partial=await h.fetch({Range:'bytes=0-9'});assert.equal(partial.status,206);assert.equal(partial.headers.get('Content-Digest'),digest(bytes.slice(0,10)));
   await partial.arrayBuffer();
  }finally{h.restore();}
 }
});
test('sealed full-file verification still rejects wrong upstream bytes without caching',async()=>{
 const h=harness({corrupt:true});try{const r=await h.fetch({Range:'bytes=0-63'});assert.equal(r.status,502);assert.equal(h.state().puts,0);}finally{h.restore();}
});
test('nonmedia and non-GET/HEAD requests delegate unchanged',async()=>{
 const w=createMediaRangeWorker(media,policy);for(const req of [new Request('https://www.ghezelbaash.ir/'),new Request(url,{method:'POST'})]){let seen;const response=new Response('delegated');assert.equal(await w.fetch(req,{ASSETS:{fetch(r){seen=r;return response;}}}),response);assert.equal(seen,req);}
});

test('native HTML 304 recovers missing response headers from a body-free request with the same negotiation',async()=>{
 const htmlWorker=createMediaRangeWorker({}, {htmlPaths:['/botox']});
 const address='https://www.ghezelbaash.ir/botox?lang=fa';
 for(const [method,encoding,expectedETag] of [
  ['GET','br','W/"deployment-tag"'],['HEAD','gzip','W/"deployment-tag"'],
  ['HEAD','identity','"deployment-tag"'],['GET','gzip;q=0, br;q=0, zstd;q=0','"deployment-tag"'],
 ]){
  const request=new Request(address,{method,headers:{
   'Accept-Encoding':'br, gzip','Accept-Language':'fa','If-None-Match':expectedETag,
   'If-Modified-Since':'Wed, 21 Oct 2026 00:00:00 GMT','Range':'bytes=0-99',
  }});
  Object.defineProperty(request,'cf',{value:{clientAcceptEncoding:encoding}});
  let fetches=0;
  const response=await htmlWorker.fetch(request,{ASSETS:{fetch(input){
   if(++fetches===1){
    assert.equal(input,request);
    return new Response(null,{status:304,headers:{Vary:'Accept-Encoding','Content-Signal':'search=yes'}});
   }
   assert.equal(input.method,'HEAD');assert.equal(input.url,address);
   assert.equal(input.headers.get('Accept-Encoding'),encoding);
   assert.equal(input.headers.get('Accept-Language'),'fa');
   for(const name of ['If-None-Match','If-Modified-Since','Range'])assert.equal(input.headers.get(name),null);
   return new Response(null,{headers:{'Content-Type':'text/html; charset=utf-8',ETag:'"deployment-tag"',
    'Cache-Control':'public, max-age=0, must-revalidate','Content-Length':'90','X-Unrelated':'do not copy'}});
  }}});
  assert.equal(fetches,2);assert.equal(response.status,304);assert.equal(response.body,null);
  assert.equal(response.headers.get('ETag'),expectedETag);
  assert.equal(response.headers.get('Cache-Control'),'public, max-age=0, must-revalidate');
  assert.equal(response.headers.get('Content-Signal'),'search=yes');assert.equal(response.headers.get('Vary'),'Accept-Encoding');
  assert.equal(response.headers.get('Content-Length'),null);assert.equal(response.headers.get('X-Unrelated'),null);
 }
});

test('HTML repair leaves successful, redirected, out-of-scope and complete native responses alone',async()=>{
 const base='https://www.ghezelbaash.ir';
 const htmlWorker=createMediaRangeWorker({}, {htmlPaths:['/botox']});
 for(const [pathname,method,status,headers,conditional] of [
  ['/botox','GET',200,{},true],['/botox','GET',308,{location:base+'/botox'},true],
  ['/botox','POST',304,{},true],['/botox.html','GET',304,{},true],['/botox-other','GET',304,{},true],
  ['/botox','GET',304,{},false],['/botox','GET',304,{ETag:'"current"','Cache-Control':'public'},true],
 ]){
  const request=new Request(base+pathname,{method,headers:conditional?{'If-None-Match':'"current"'}:{}});
  const asset=new Response(status===200?'pass through':null,{status,headers});
  const result=await htmlWorker.fetch(request,{ASSETS:{fetch(input){assert.equal(input,request);return asset;}}});
  assert.equal(result,asset);
 }
});

test('failed HTML header probes preserve the original native 304 without guessing validators',async()=>{
 const worker=createMediaRangeWorker({}, {htmlPaths:['/']});
 const condition=new Request('https://www.ghezelbaash.ir/',{headers:{'If-Modified-Since':'Wed, 21 Oct 2026 00:00:00 GMT'}});
 for(const probe of [()=>new Response(null,{status:502}),()=>{throw new Error('temporary failure');}]){
  const asset=new Response(null,{status:304,headers:{Vary:'Accept-Encoding'}});
  assert.equal(await worker.fetch(condition,{ASSETS:{fetch(request){return request===condition?asset:probe();}}}),asset);
 }
});

test('sealed portrait ranges and release resources use representation-specific headers', async () => {
 const fs = await import('node:fs/promises');
 const dist = new URL('../dist/',import.meta.url);
 const manifest = JSON.parse(await fs.readFile(new URL('content-digest-eligibility.json',dist),'utf8'));
 const portrait = Object.keys(manifest.eligible).find(name=>/portrait/i.test(name)&&/\.(avif|webp|jpg)$/.test(name));
 assert.ok(portrait);
 const {default:worker}=await import(new URL('_worker.js',dist));
 const env={ASSETS:{async fetch(request){
  const name=new URL(request.url).pathname;
  return new Response(await fs.readFile(new URL(name.slice(1),dist)));
 }}};
 const base='https://www.ghezelbaash.ir';
 const partial=await worker.fetch(new Request(base+portrait,{headers:{Range:'bytes=0-127'}}),env);
 assert.equal(partial.status,206);
 const bytes=new Uint8Array(await partial.arrayBuffer());
 assert.equal(bytes.length,128);
 assert.equal(partial.headers.get('Content-Digest'),digest(bytes));
 const routes=JSON.parse(await fs.readFile(new URL('_routes.json',dist),'utf8')).include;
 for(const name of ['/fact-map.json','/integrity-manifest.json','/release-provenance.json','/content-digest-eligibility.json']){
  assert.ok(routes.includes(name),name);
  const local=await fs.readFile(new URL(name.slice(1),dist));
  const full=await worker.fetch(new Request(base+name),env);
  assert.equal(full.status,200,name);
  assert.deepEqual(Buffer.from(await full.arrayBuffer()),local,name);
  const etag=full.headers.get('ETag');
  assert.equal(etag,'"'+createHash('sha256').update(local).digest('hex')+'"',name);
  const unchanged=await worker.fetch(new Request(base+name,{headers:{'If-None-Match':etag}}),env);
  assert.equal(unchanged.status,304,name);
  assert.equal(unchanged.headers.get('ETag'),etag,name);
  assert.equal(unchanged.headers.get('Content-Digest'),null,name);
  assert.equal((await unchanged.arrayBuffer()).byteLength,0,name);
 }
 const {SOURCE}=await import('../src/canonical/source.mjs');
 const includes=pathname=>routes.some(route=>route.endsWith('*')?pathname.startsWith(route.slice(0,-1)):pathname===route);
 assert.ok(routes.length<=100);
 assert.ok(!routes.includes('/*'));
 for(const {path} of SOURCE.routes.resources)assert.ok(includes(path),`HTML Worker route ${path}`);
 for(const name of Object.keys(manifest.eligible))assert.ok(includes(name),`Existing Worker route ${name}`);
});
