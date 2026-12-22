// MINIFLARE_MODULE=/absolute/path/to/miniflare/dist/src/index.js node tests/worker_wire.mjs dist result.json [--browser]
// Uses actual HTTP wire bytes, native workerd encoding and its Cache API.
import assert from 'node:assert/strict';
import {request as httpRequest} from 'node:http';
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {gunzipSync,brotliDecompressSync} from 'node:zlib';
import {spawn} from 'node:child_process';
const {Miniflare,convertV4MiniflareOptions}=await import(process.env.MINIFLARE_MODULE||'miniflare');
const convert=convertV4MiniflareOptions??(options=>options);
const dist=resolve(process.argv[2]||'dist');
const output=process.argv[3];
const source=readFileSync(resolve(dist,'_worker.js'),'utf8');
const [registry]=JSON.parse('['+source.match(/export default createMediaRangeWorker\(([\s\S]*)\);/)[1]+']');
const sha=(value,encoding='hex')=>createHash('sha256').update(value).digest(encoding);
const codedTag=(path,coding)=>'W/"'+registry[path].sha256+'-'+coding+(registry[path].encodings?.[coding]?'-'+registry[path].encodings[coding].sha256:'')+'"';
const result={started_utc:new Date().toISOString(),worker_sha256:sha(source),scope:'Native workerd over localhost HTTP, raw compressed bytes and native cache. Accept-Encoding reaches the runtime unchanged here; this does not verify Cloudflare ingress preservation or billed CPU.',runs:[]};
const allEncoded=Object.keys(registry).filter(path=>registry[path].encodings);
// The local gateway unconditionally renegotiates automatic MIME types,
// even on 206 and 304 responses carrying no-transform. Check their full
// transfers here and verify ranges and empty responses at the Pages edge.
const paths=allEncoded.filter(path=>/\.(?:csv|jsonl|ttl)$/.test(path)||path==='/sbom.cdx.json');
for(const required of ['/entity-facts.csv','/clinical-passages.jsonl','/enrichment/instruction_examples_fa_market_positioning.jsonl',
 '/graph.jsonld','/graph.ttl','/graph.compact.jsonld','/provenance.jsonld','/sitemap.xml',
 '/linkset.json','/knowledge.xml','/editorial-answer-map.json'])
 assert.ok(allEncoded.includes(required), 'missing encoded resource '+required);
async function request(origin,path,headers={},method='GET'){
 return new Promise((resolve,reject)=>{
  const started=performance.now();
  const req=httpRequest(new URL(path,origin),{method,headers},response=>{
   const chunks=[];response.on('data',chunk=>chunks.push(chunk));response.on('error',reject);
   response.on('end',()=>resolve({status:response.statusCode,headers:response.headers,body:Buffer.concat(chunks),elapsed_ms:performance.now()-started}));
  });req.on('error',reject);req.end();
 });
}
const decode=response=>response.headers['content-encoding']==='br'?brotliDecompressSync(response.body):response.headers['content-encoding']==='gzip'?gunzipSync(response.body):response.body;
for(const date of ['2026-08-09','2026-08-31']){
 const mf=new Miniflare(convert({cf:false,host:'127.0.0.1',port:0,compatibilityDate:date,modules:true,script:source,serviceBindings:{ASSETS:{disk:{path:dist,writable:false}}}}));
 const run={date,rows:[],native_cache:[]};result.runs.push(run);
 try{
  const origin=await mf.ready;
  async function check(path,label,encoding,headers={},method='GET',expected=200,bodyExpected){
   const data=readFileSync(dist+path);const response=await request(origin,path,{'Accept-Encoding':encoding,...headers},method);
   const h=response.headers;
   const row={path,label,encoding,method,status:response.status,wire_bytes:response.body.length,wire_sha256:sha(response.body),headers:h,elapsed_ms:response.elapsed_ms};run.rows.push(row);
   assert.equal(response.status,expected,JSON.stringify(row));
   if(method==='HEAD'||[204,304,403,405,406,412,416].includes(expected))assert.equal(response.body.length,0,label);
   else assert.ok(decode(response).equals(bodyExpected??data),'decoded bytes mismatch: '+label);
   if(h['content-digest'])assert.equal(h['content-digest'],'sha-256=:'+sha(response.body,'base64')+':','wire digest mismatch');
   if(expected===200&&method==='GET'&&['gzip','br'].includes(encoding)){
    assert.equal(h['content-encoding'],encoding);assert.ok(response.body.length<data.length,'no transfer saving');
    const variant=registry[path].encodings?.[encoding];
    if(variant){
     assert.ok(response.body.equals(readFileSync(dist+variant.path)),'manual encoding changed the compiled bytes');
     assert.equal(h['content-digest'],'sha-256=:'+sha(response.body,'base64')+':');
     assert.equal(Number(h['content-length']),variant.bytes);
    }else assert.equal(h['content-digest'],undefined);
    assert.equal(h.etag,codedTag(path,encoding));
   }
   if(expected===206||encoding==='identity')assert.equal(h['content-encoding'],undefined);
   if(h['content-length']&&method!=='HEAD'&&expected!==304)assert.equal(Number(h['content-length']),response.body.length);
   return response;
  }
  for(const path of allEncoded.filter(path=>!paths.includes(path))){
   for(const coding of ['identity','gzip','br']){
    for(const phase of ['cold-or-initial','warm'])await check(path,phase,coding);
    const head=await check(path,'HEAD',coding,{},'HEAD');
    assert.equal(head.headers['content-encoding'],coding==='identity'?undefined:coding);
    if(coding!=='identity')assert.equal(Number(head.headers['content-length']),registry[path].encodings[coding].bytes);
   }
  }
  for(const path of paths){
   const data=readFileSync(dist+path),strong='"'+sha(data)+'"',oldEdge='W/"'+sha(data)+'-edge"';
   for(const encoding of ['identity','gzip','br']){
    const weak=encoding==='identity'?strong:codedTag(path,encoding);
    for(const temperature of ['cold-or-initial','warm'])await check(path,temperature,encoding);
    const head=await check(path,'HEAD',encoding,{},'HEAD');
    assert.equal(head.headers['content-encoding'],encoding==='identity'?undefined:encoding);
    if(registry[path].encodings?.[encoding])assert.equal(Number(head.headers['content-length']),registry[path].encodings[encoding].bytes,'HEAD must describe the same verified variant as GET');
    assert.ok(head.headers['last-modified'],'native asset must provide a date for this regression probe');
    const dated=await check(path,'date-only revalidation',encoding,{'If-Modified-Since':head.headers['last-modified']},'GET',304);
    assert.equal(dated.headers['content-encoding'],undefined,'304 must not relabel cached bytes');
    await check(path,'identity range',encoding,{Range:'bytes=3-39','If-Range':strong},'GET',206,data.subarray(3,40));
    await check(path,'matching validator',encoding,{'If-None-Match':encoding==='identity'?strong:weak},'GET',304);
    await check(path,'If-Match precedence',encoding,{'If-Match':'"wrong"','If-None-Match':encoding==='identity'?strong:weak},'GET',412);
   }
   for(const encoding of ['gzip','br']){
    const coded=await check(path,'identity forbidden: full compressed',encoding+', identity;q=0',{Range:'bytes=3-39'},'GET',200);
    assert.equal(coded.headers['content-encoding'],encoding);assert.equal(coded.headers['content-range'],undefined);
    await check(path,'unsatisfiable identity range',encoding,{Range:'bytes='+data.length+'-'},'GET',416);
    const current=codedTag(path,encoding),other=codedTag(path,encoding==='gzip'?'br':'gzip'),oldNative='W/"'+sha(data)+'-'+encoding+'"';
    for(const tag of [...new Set([oldEdge,other,oldNative,current])]){
     for(const method of ['GET','HEAD']){
      const r=await check(path,'variant validator '+tag,encoding,{'If-None-Match':tag},method,tag===current?304:200);
      assert.equal(r.headers['content-encoding'],tag===current?undefined:encoding);
     }
     await check(path,'weak If-Range '+tag,encoding,{Range:'bytes=3-39','If-Range':tag},'GET',200);
     await check(path,'weak If-Match '+tag,encoding,{'If-Match':tag,Range:'bytes=3-39'},'GET',412);
    }
   }
   await check(path,'all encodings forbidden','*;q=0',{},'GET',406);
   // Only the listed file types are guaranteed to lack automatic edge zstd.
   // Preserve the complete exclusion matrix for CSV and NDJSON.
   if (/\.(csv|jsonl)$/.test(path)) {
    for(const encoding of ['zstd, identity;q=0','deflate, identity;q=0','gzip;q=0, br;q=0, *;q=1, identity;q=0']){
     for(const method of ['GET','HEAD'])for(const range of [false,true]){
      const rejected=await check(path,'unavailable coding with identity excluded',encoding,range?{Range:'bytes=3-39'}:{},method,406);
      assert.equal(rejected.headers['content-encoding'],undefined);
      assert.equal(rejected.headers['content-range'],undefined);
      assert.equal(rejected.headers['content-digest'],undefined);
      assert.equal(rejected.headers['cache-control'],'no-store');
     }
    }
    for(const encoding of ['zstd','gzip;q=0, br;q=0, *;q=1']){
     const raw=await check(path,'unavailable coding with identity permitted',encoding);
     assert.equal(raw.headers['content-encoding'],undefined);
     assert.equal(raw.headers.etag,strong);
     assert.equal(raw.headers['content-digest'],'sha-256=:'+sha(data,'base64')+':');
     assert.match(raw.headers['cache-control'],/no-transform/);
     await check(path,'unavailable coding identity range',encoding,{Range:'bytes=3-39'},'GET',206,data.subarray(3,40));
    }
   } else {
    await check(path,'unavailable deflate with identity excluded','deflate, identity;q=0',{},'GET',406);
   }
   const cache=(await mf.getCaches()).default;
   const cached=await cache.match(new Request(new URL(path+'?sealed-media='+sha(data),origin),{headers:{'Accept-Encoding':'identity'}}));
   assert.ok(cached,'verified identity cache missing');
   const cachedBody=Buffer.from(await cached.arrayBuffer());
   assert.equal(cached.headers.has('Content-Encoding'),false);assert.ok(cachedBody.equals(data),'encoded transfer polluted identity cache');
   run.native_cache.push({path,bytes:cachedBody.length,sha256:sha(cachedBody),identity:true});
   for(const [coding,variant] of Object.entries(registry[path].encodings??{})){
    const raw=await cache.match(new Request(new URL(path+'?sealed-encoding='+variant.sha256,origin),{headers:{'Accept-Encoding':'identity'}}));
    assert.ok(raw,'verified encoded cache missing');
    assert.equal(raw.headers.has('Content-Encoding'),false,'opaque internal cache must not decode its stored bytes');
    const bytes=Buffer.from(await raw.arrayBuffer());
    assert.equal(sha(bytes),variant.sha256);assert.equal(bytes.length,variant.bytes);
    run.native_cache.push({path,coding,bytes:bytes.length,sha256:sha(bytes),identity:false});
   }
  }
  for(const [path,method,fields,expected] of [
   ['/answers.txt','GET','if-none-match',204],['/integrity-manifest.json','HEAD','if-match,if-range,range',204],
   ['/entity-facts.csv','GET','if-modified-since',204],['/answers.txt','POST','if-match',405],['/answers.txt','GET','authorization',403],
  ]){
   const response=await request(origin,path,{Origin:'https://reader.example','Access-Control-Request-Method':method,'Access-Control-Request-Headers':fields},'OPTIONS');
   run.rows.push({path,label:'CORS preflight '+method+' '+fields,status:response.status,headers:response.headers,wire_bytes:response.body.length});
   assert.equal(response.status,expected);assert.equal(response.body.length,0);assert.equal(response.headers['access-control-allow-credentials'],undefined);
  }
  if(process.argv.includes('--browser')&&date==='2026-08-09'){
   const browserOutput=output?resolve(output).replace(/\.json$/,'.browser.json'):null;
   await new Promise((resolvePromise,reject)=>{
    const child=spawn('python3',[new URL('./worker_cors_browser.py',import.meta.url).pathname,origin.href,...(browserOutput?[browserOutput]:[])],{stdio:'inherit'});
    child.on('error',reject);child.on('exit',code=>code===0?resolvePromise():reject(Error('CORS browser exited '+code)));
   });
   run.browser=browserOutput;
  }
  run.pass=true;
 }catch(error){run.pass=false;run.error=error.stack;throw error;}
 finally{await mf.dispose();result.ended_utc=new Date().toISOString();if(output)writeFileSync(output,JSON.stringify(result,null,2));}
}
console.log(JSON.stringify({worker_sha256:result.worker_sha256,runs:result.runs.map(run=>({date:run.date,pass:run.pass,checks:run.rows.length,identity_cache_checks:run.native_cache.length,browser:run.browser}))}));
