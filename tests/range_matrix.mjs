import {createMediaRangeWorker} from '../dist/_worker.js';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const hash=(v,enc='hex')=>createHash('sha256').update(v).digest(enc);
const stamp='Wed, 21 Oct 2015 07:28:00 GMT', earlier='Wed, 21 Oct 2015 07:27:59 GMT',later='Wed, 21 Oct 2015 07:28:01 GMT';
let count=0;
for(const n of [1,8,31,256]) {
 const data=Buffer.from(Array.from({length:n},(_,i)=>i));
 const etag='"'+hash(data)+'"';
 const worker=createMediaRangeWorker({'/asset':{mediaType:'text/plain',bytes:n,sha256:hash(data)}});
 const env={ASSETS:{fetch(){return new Response(data,{headers:{Date:later,'Last-Modified':stamp}});}}};
 const test=async(h,expected,bytes)=>{
  const req=new Request('https://example.org/asset',{headers:h});
  const res=await worker.fetch(req,env);
  assert.equal(res.status,expected,JSON.stringify(h));
  const content=Buffer.from(await res.arrayBuffer());
  if(bytes) {
   assert.deepEqual(content,bytes);
   assert.equal(res.headers.get('Content-Digest'),'sha-256=:'+hash(bytes,'base64')+':');
   assert.equal(res.headers.get('Content-Length'),String(bytes.length));
  }else{
   assert.equal(content.byteLength,0);
   assert(!res.headers.has('Content-Digest'));
  }
  count++;
 };
 let saved;
 for(const mode of ['cold','no-range','native-range']){
  if(mode!='cold')globalThis.caches={default:{
   async put(req,res){saved=res;},
   async match(req){
    const range=req.headers.get('Range');
    if(!saved||mode=='no-range'||!range)return saved?.clone();
    const [_,a,b]=/^bytes=(\d+)-(\d+)$/.exec(range);
    const headers=new Headers(saved.headers);
    headers.set('Content-Range','bytes '+a+'-'+b+'/'+n);
    headers.set('Content-Length',String(+b+1-a));
    return new Response(data.subarray(+a,+b+1),{status:206,headers});
   }}};
  else delete globalThis.caches;
  for(const [range,normal,b] of [['0-',206,data],['0-1',206,data.subarray(0,2)],['0-0',206,data.subarray(0,1)],['-1',206,data.subarray(-1)],['-0',416],['0-123456789',206,data],[n+'-',416],[n-1+'-',206,data.subarray(-1)],['0-2,5-6',200,data]]){
   const hd={Range:'bytes='+range};
   for(const [cond,exp,buf] of [[{},normal,b],[{'If-Range':stamp},normal,b],[{'If-Range':later},200,data],[{'If-Range':earlier},200,data],[{'If-Range':etag},normal,b],[{'If-Range':'W/'+etag},200,data],[{'If-None-Match':'W/'+etag},304],[{'If-Match':'W/'+etag},412],[{'If-Match':etag},normal,b],[{'If-Unmodified-Since':earlier},412],[{'If-Modified-Since':stamp},304],[{'If-Modified-Since':'2032'},normal,b],[{'If-None-Match':'"old"','If-Modified-Since':stamp},normal,b],[{'If-Match':'"old"','If-None-Match':etag},412]]){
    await test({...hd,...cond},exp,buf);
   }
  }
 }
}
console.log('combinations passed:',count)
