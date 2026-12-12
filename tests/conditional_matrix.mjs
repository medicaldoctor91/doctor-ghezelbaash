// node tests/conditional_matrix.mjs ../before/dist dist
// Exercise the actual exported factory with a fixed 36-byte text representation.
// Independent expectations are enumerated per coding, validator and interval.
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';
const hash=(d,f='hex')=>createHash('sha256').update(d).digest(f);
const data=Buffer.from('abcdefghijklmnopqrstuvwxyz0123456789'), path='/local.txt';
const sha=hash(data), tag='"'+sha+'"', wtag='W/'+tag, edge='W/"'+sha+'-edge"', stale='"unrelated"';
const later='Sun, 17 Jan 2021 05:35:11 GMT', modified='Sun, 17 Jan 2021 05:35:10 GMT', earlier='Sun, 17 Jan 2021 05:35:09 GMT';
const origin='https://test.invalid', at=origin+path;
const media={[path]:{sha256:sha,bytes:data.length,mediaType:'text/plain'}};
const headersForCache={'Last-Modified':modified,Date:later,ETag:tag,'Content-Length':String(data.length),'Content-Type':'text/plain'};
const ranges=[
  [null,200], ['bytes=4-9',206,4,9],['bytes=-2',206,34,35],['bytes=36-',416],['bytes=13-4',200],
];
const codings=[
  ['identity',false,true], ['br',true,true], ['gzip',true,true], ['zstd',true,true],
  ['gzip,identity;q=0',true,false], ['*;q=0',false,false], ['br;q=0, gzip;q=0, zstd;q=0,*;q=0.5',false,true],
];
// columns = value / strong identity match / passes on transformable full response
const matches=[[{},true,true],[{'If-Match':'*','If-Unmodified-Since':earlier},true,true],[{'If-Match':tag},true,false],
  [{'If-Match':wtag},false,false],[{'If-Match':'"other,withcomma", '+tag},true,false],[{'If-Unmodified-Since':earlier},false,false]];
// columns = value / validates identity / validates transformed / excludes identity on range
const exclusions=[
 [{},false,false,false],[{'If-None-Match':'*'},true,true,true],[{'If-None-Match':tag},true,false,true],[{'If-None-Match':wtag},true,false,true],
 [{'If-None-Match':'"a,b", '+wtag,'If-Modified-Since':later},true,false,true],[{'If-None-Match':edge},false,true,false],
 [{'If-None-Match':edge.slice(2)},false,true,false],[{'If-None-Match':edge+', '+tag},true,true,true],
 [{'If-None-Match':stale,'If-Modified-Since':later},false,false,false],[{'If-Modified-Since':modified},true,true,false],
];
const ifranges=[[null,true,true],[tag,true,true],[wtag,false,false],[edge,false,false],[stale,false,false],[modified,true,false]];
const warmCache={async match(req){
 const range=req.headers.get('Range');
 if(!range)return new Response(data,{headers:headersForCache});
 const [,a,b]=/^bytes=(\d+)-(\d+)$/.exec(range).map(Number);
 return new Response(data.subarray(a,b+1),{status:206,headers:{...headersForCache,'Content-Length':String(b-a+1),'Content-Range':'bytes '+a+'-'+b+'/'+data.length}});
},async put(){throw Error('cache miss')}};
const results=[];
assert.ok(process.argv.length >= 3, 'Pass one or more dist directories. The last one must pass.');
for(const input of process.argv.slice(2)){
 const file=resolve(input,'_worker.js'), {createMediaRangeWorker}=await import(file), worker=createMediaRangeWorker(media);
 const summary={worker:hash(readFileSync(file)),input,count:0,excludedIdentityConflicts:0,otherFailures:0,status:{},examples:[]};
 for(const warm of [false,true]){
  if(warm)globalThis.caches={default:warmCache};else delete globalThis.caches;
  const env={ASSETS:{fetch(req){if(warm)throw Error('unexpected origin');return new Response(data,{headers:{Date:later,'Last-Modified':modified}})}}};
  for(const method of ['GET','HEAD']) for(const [encoding,canTransform,allowRaw] of codings)
  for(const [range,rawStatus,start,end] of ranges) for(const [ifRange,permitsRaw,permitsEdge] of ifranges)
  for(const [match,mRaw,mEdge] of matches) for(const [none,nRaw,nEdge,excludeRaw] of exclusions){
    const headers={'Accept-Encoding':'br, gzip',...match,...none};
    if(range)headers.Range=range;
    if(ifRange)headers['If-Range']=ifRange;
    const req=new Request(at,{method,headers});req.cf={clientAcceptEncoding:encoding};
    const res=await worker.fetch(req,env), body=Buffer.from(await res.arrayBuffer()), h=k=>res.headers.get(k);
    const expected=(!canTransform&&!allowRaw)?406:!(canTransform?mEdge:mRaw)?412:(canTransform?nEdge:nRaw)?304:
      method==='HEAD'||!allowRaw||excludeRaw||!(canTransform?permitsEdge:permitsRaw)?200:rawStatus;
    const partial=expected===206, raw=!canTransform||partial||expected===416;
    const expectedData=method==='HEAD'?null:expected===200?data:partial?data.subarray(start,end+1):null;
    const expectedDigest=raw&&expectedData?'sha-256=:'+hash(expectedData,'base64')+':':null;
    const contentRange=partial?'bytes '+start+'-'+end+'/'+data.length:expected===416?'bytes */'+data.length:null;
    const conflict=excludeRaw&&(res.status===206||res.status===416)&&h('etag')===tag;
    const good=res.status===expected&&body.equals(expectedData??Buffer.alloc(0))&&h('content-digest')===expectedDigest&&h('content-range')===contentRange&&h('etag')===(raw?tag:edge)&&/accept-encoding/i.test(h('vary')??'');
    summary.count++;
    summary.status[res.status]=(summary.status[res.status]??0)+1;
    if(!good){
      if(conflict)summary.excludedIdentityConflicts++;else summary.otherFailures++;
      if(summary.examples.length<3||(!conflict&&summary.otherFailures<4))summary.examples.push({warm,method,encoding,headers,expected,status:res.status,etag:h('etag'),conflict});
    }
  }
 }
 results.push(summary);
 console.error(JSON.stringify({...summary,examples:undefined}));
}
console.log(JSON.stringify(results,null,2));
assert.ok(results.every(x=>!x.otherFailures));assert.ok(!results.at(-1).excludedIdentityConflicts);
