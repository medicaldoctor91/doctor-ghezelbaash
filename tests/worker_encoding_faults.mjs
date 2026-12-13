// MINIFLARE_MODULE=/absolute/path/to/miniflare/dist/src/index.js node tests/worker_encoding_faults.mjs dist result.json [--capture-host]
// Real workerd manual/native transfer and cache behavior with missing/corrupt derivatives.
import assert from 'node:assert/strict';
import {request as httpRequest} from 'node:http';
import {readFileSync,writeFileSync,mkdtempSync,mkdirSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {resolve,dirname} from 'node:path';
import {createHash} from 'node:crypto';
import {gzipSync,brotliCompressSync,gunzipSync,brotliDecompressSync} from 'node:zlib';
const {Miniflare,convertV4MiniflareOptions}=await import(process.env.MINIFLARE_MODULE||'miniflare');
const convert=convertV4MiniflareOptions??(options=>options);
const dist=resolve(process.argv[2]||'dist'),output=process.argv[3];
const captureHost=process.argv.includes('--capture-host')?'encoding-lab-20261213.ghezelbaash.ir':null;
const source=readFileSync(resolve(dist,'_worker.js'),'utf8').split('export default createMediaRangeWorker(')[0];
const sha=(data,format='hex')=>createHash('sha256').update(data).digest(format);
const data=Buffer.from('id,value\n'+'1,unchanged source byte semantics\n'.repeat(500));
const meta={bytes:data.length,sha256:sha(data),mediaType:'text/csv',encodings:{}};
const variants={gzip:gzipSync(data,{level:9}),br:brotliCompressSync(data)};
for(const [coding,bytes] of Object.entries(variants))meta.encodings[coding]={path:'/assets/encoded/probe-'+coding+'.'+sha(bytes).slice(0,12)+'.bin',bytes:bytes.length,sha256:sha(bytes),sourceSha256:meta.sha256};
const fixture=source+'export default createMediaRangeWorker('+JSON.stringify({'/probe.csv':meta})+');';
const result={started_utc:new Date().toISOString(),worker_logic_sha256:sha(source),capture_host:captureHost,scope:'Local native workerd HTTP, prepared bytes and automatic fallback, not Cloudflare ingress or billed CPU. Optional capture headers are simulated after the external transform boundary.',rows:[],cache_repairs:[]};
async function request(origin,headers={},method='GET'){
 return new Promise((resolvePromise,reject)=>{
  if(captureHost)headers={...headers,Host:captureHost,'x-ghb-ae-state':'present','x-ghb-ae-count':'1',
   'x-ghb-ae-value':'v1:'+Buffer.from(headers['Accept-Encoding']??'').toString('base64'),'Accept-Encoding':'gzip, br'};
  const req=httpRequest(new URL('/probe.csv',origin),{method,headers},res=>{
   const chunks=[];res.on('data',chunk=>chunks.push(chunk));res.on('error',reject);
   res.on('end',()=>resolvePromise({status:res.statusCode,headers:res.headers,body:Buffer.concat(chunks)}));
  });req.on('error',reject);req.end();
 });
}
const decode=r=>r.headers['content-encoding']==='gzip'?gunzipSync(r.body):brotliDecompressSync(r.body);
try{
 for(const failure of ['intact','missing','corrupt','bad-source']){
  const dir=mkdtempSync(resolve(tmpdir(),'encoded-fault-'));
  writeFileSync(resolve(dir,'probe.csv'),failure==='bad-source'?Buffer.alloc(data.length):data);
  for(const [coding,bytes] of Object.entries(variants)){
   const path=resolve(dir,'.'+meta.encodings[coding].path);mkdirSync(dirname(path),{recursive:true});
   if(failure!=='missing'&&failure!=='bad-source')writeFileSync(path,failure==='corrupt'?Buffer.alloc(bytes.length):bytes);
  }
  const mf=new Miniflare(convert({cf:false,host:'127.0.0.1',port:0,compatibilityDate:'2026-08-09',modules:true,script:fixture,serviceBindings:{ASSETS:{disk:{path:dir,writable:false}}}}));
  try{
   const origin=await mf.ready;
   for(const coding of ['gzip','br']){
    const variant=meta.encodings[coding],native='W/"'+meta.sha256+'-'+coding+'"',prepared='W/"'+meta.sha256+'-'+coding+'-'+variant.sha256+'"';
    const tag=failure==='intact'?prepared:native;
    let response,head;
    for(const [label,headers,method,status] of [
     ['cold',{},'GET',200],['warm',{},'GET',200],['HEAD',{},'HEAD',200],
     ['selected 304',{'If-None-Match':tag},'GET',304],
     ['other validator',{'If-None-Match':failure==='intact'?native:prepared},'GET',200],
     ['precondition order',{'If-Match':'"wrong"','If-None-Match':tag},'GET',412],
    ]){
     const r=await request(origin,{'Accept-Encoding':coding,...headers},method),h=r.headers;
     result.rows.push({failure,coding,label,method,status:r.status,headers:h,wire_bytes:r.body.length,wire_sha256:sha(r.body)});
     if(captureHost)assert.equal(h['x-robots-tag'],'noindex, nofollow, noarchive');
     assert.equal(r.status,failure==='bad-source'?502:status);
     if(failure==='bad-source'){assert.equal(h['content-digest'],undefined);continue;}
     assert.equal(h.etag,tag);
     if(status===200){
      assert.equal(h['content-encoding'],coding);
      if(method==='GET'){
       assert.ok(decode(r).equals(data));
       if(failure==='intact'){
        assert.ok(r.body.equals(variants[coding]));
        assert.equal(h['content-digest'],'sha-256=:'+sha(r.body,'base64')+':');
       }else assert.equal(h['content-digest'],undefined);
      }else assert.equal(r.body.length,0);
      if(label==='cold')response=r;
      if(method==='HEAD')head=r;
     }else{
      assert.equal(r.body.length,0);
      for(const name of ['content-encoding','content-digest'])assert.equal(h[name],undefined);
      // The HTTP server may frame an empty 412 with Content-Length: 0.
      if(h['content-length']!==undefined)assert.equal(h['content-length'],'0');
     }
    }
    if(failure!=='bad-source')for(const name of ['etag','content-encoding','content-length'])assert.equal(head.headers[name],response.headers[name],name+' GET/HEAD parity');
    if(failure==='intact'){
     const cache=(await mf.getCaches()).default,key=new Request(new URL('/probe.csv?sealed-encoding='+variant.sha256,captureHost?'http://'+captureHost:origin),{headers:{'Accept-Encoding':'identity'}});
     await cache.put(key,new Response(Buffer.alloc(variants[coding].length),{headers:{ETag:'"wrong"','Content-Length':String(variant.bytes),'Cache-Control':'public, max-age=60'}}));
     const repaired=await request(origin,{'Accept-Encoding':coding});
     assert.ok(repaired.body.equals(variants[coding]));
     result.cache_repairs.push({coding,pass:true});
    }
   }
  }finally{await mf.dispose();rmSync(dir,{recursive:true,force:true});}
 }
 result.pass=true;
}catch(error){result.pass=false;result.error=error.stack;throw error;}
finally{result.ended_utc=new Date().toISOString();if(output)writeFileSync(output,JSON.stringify(result,null,2));}
console.log(JSON.stringify({pass:result.pass,checks:result.rows.length,cache_repairs:result.cache_repairs.length}));
