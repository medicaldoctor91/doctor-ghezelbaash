// Sealed range and conditional responses for registered static assets and resources.
function acceptedCodings(acceptEncoding,explicitOnly=false){
 const preferences=new Map(acceptEncoding.toLowerCase().split(',').map(token=>{
  const [coding,...parameters]=token.trim().split(';');
  const quality=parameters.find(parameter=>/^\s*q\s*=/.test(parameter));
  return [coding.trim(),quality===undefined?1:Number(quality.split('=')[1])];
 }));
 // The observed Pages path can decode a wildcard-only variant after this
 // Worker has committed its encoded digest. Offer only named codecs when
 // the lab has an authoritative header, keeping identity as a fallback.
 const identityQ=explicitOnly?(preferences.get('identity')??0):0;
 const quality=coding=>{
  const q=preferences.get(coding)??(explicitOnly?0:preferences.get('*')??0);
  return q<identityQ?0:q;
 };
 const br=quality('br'),gzip=quality('gzip');
 return {
  ordered:br>0&&gzip>0&&br!==gzip,
  compressed:['br','gzip','zstd'].some(coding=>quality(coding)>0),
  native:br>0&&br>=gzip?'br':gzip>0?'gzip':null,
  identity:preferences.has('identity')?preferences.get('identity')>0:preferences.get('*')!==0
 };
}

const encodingCaptureHost='encoding-lab-20261213.ghezelbaash.ir';
const encodingCaptureRobots='noindex, nofollow, noarchive';
function capturedAcceptEncoding(request){
 // These headers are authoritative only behind the exact host's reviewed
 // overwrite rules. They are neither credentials nor trusted on pages.dev.
 if(new URL(request.url).hostname!==encodingCaptureHost)return undefined;
 const state=request.headers.get('x-ghb-ae-state');
 const count=request.headers.get('x-ghb-ae-count');
 const envelope=request.headers.get('x-ghb-ae-value');
 // Choosing identity is valid for both observed absence and an empty field.
 // An invalid/missing capture must remain unknown, not become either state.
 if(state==='absent'&&count==='0'&&envelope===null)return '';
 if(state!=='present'||!/^[1-9][0-9]{0,4}$/.test(count??'')||!envelope?.startsWith('v1:'))return undefined;
 const encoded=envelope.slice(3);
 if(encoded.length>10924||!/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(encoded))return undefined;
 try{
  const value=atob(encoded);
  return btoa(value)===encoded&&value.length<=8192&&/^[\t\x20-\x7e]*$/.test(value)?value:undefined;
 }catch{return undefined;}
}

async function restoreHtml304Headers(request,response,assets){
 if(response.status!==304)return response;
 const missing=['ETag','Cache-Control'].filter(name=>!response.headers.has(name));
 if(!missing.length)return response;

 // Pages can omit these headers on a native 304. Ask for the same
 // representation without preconditions and without transferring its body.
 const probeHeaders=new Headers(request.headers);
 const originalEncoding=capturedAcceptEncoding(request)??request.cf?.clientAcceptEncoding;
 if(originalEncoding!=null)probeHeaders.set('Accept-Encoding',originalEncoding);
 for(const name of ['If-Match','If-None-Match','If-Modified-Since','If-Unmodified-Since','If-Range','Range']){
  probeHeaders.delete(name);
 }
 let current;
 try{
  current=await assets.fetch(new Request(request,{method:'HEAD',headers:probeHeaders}));
 }catch{
  return response;
 }
 if(current.status!==200||!current.headers.get('Content-Type')?.toLowerCase().startsWith('text/html'))return response;
 const headers=new Headers(response.headers);
 for(const name of missing){
  let value=current.headers.get(name);
  // Edge compression weakens the ETag of a 200 after the Worker returns.
  // A bodyless 304 never goes through that weakening step.
  if(name==='ETag'&&value?.startsWith('"')&&
     acceptedCodings(probeHeaders.get('Accept-Encoding')??'').compressed&&
     !/(?:^|,)\s*no-transform\s*(?:,|$)/i.test(current.headers.get('Cache-Control')??'')){
   value='W/'+value;
  }
  if(value!==null)headers.set(name,value);
 }
 return new Response(null,{status:304,headers});
}

// Accept the three HTTP-date wire formats, never browser-specific Date.parse
// shortcuts such as a bare year or a quoted numeric entity tag (RFC 9110 §5.6.7).
function httpDate(value){
 if(!value)return NaN;
 let m=/^(Sun|Mon|Tue|Wed|Thu|Fri|Sat), (\d\d) ([A-Z][a-z]{2}) (\d{4}) (\d\d:\d\d:\d\d) GMT$/.exec(value);
 if(!m){
  m=/^(Sunday|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday), (\d\d)-([A-Z][a-z]{2})-(\d\d) (\d\d:\d\d:\d\d) GMT$/.exec(value);
  if(m){
   const cutoff=new Date().getUTCFullYear()+50;
   m[4]=String(cutoff-((cutoff-Number(m[4]))%100));
  }else{
   const parts=/^(Sun|Mon|Tue|Wed|Thu|Fri|Sat) ([A-Z][a-z]{2}) ( \d|\d\d) (\d\d:\d\d:\d\d) (\d{4})$/.exec(value);
   if(!parts)return NaN;
   m=[value,parts[1],parts[3].replace(' ','0'),parts[2],parts[5],parts[4]];
  }
 }
 const standard=m[1].slice(0,3)+', '+m[2]+' '+m[3]+' '+m[4]+' '+m[5]+' GMT';
 const timestamp=Date.parse(standard);
 return new Date(timestamp).toUTCString()===standard?timestamp:NaN;
}

// A comma inside a quoted entity tag is data, not a list separator.
function matchesTag(value,tag,allowWeak){
 if(value==='*')return true;
 if(!value)return false;
 for(const [,weak,opaque] of value.matchAll(/(?:^|,)[ \t]*(W\/)?("[^"]*")[ \t]*(?=,|$)/g)){
  if((allowWeak||!weak)&&opaque===tag)return true;
 }
 return false;
}

export function createMediaRangeWorker(media,policy={}){
 const htmlPaths=new Set(policy.htmlPaths??[]);
 const corsRequestHeaders=new Set(['if-match','if-none-match','if-modified-since','if-unmodified-since','if-range','range']);
 const policyHeaders=(url,initial)=>{
  const headers=new Headers(initial);
  for(const [name,value] of Object.entries(policy.headers??{}))headers.set(name,value);
  headers.delete('Link');headers.set('Cache-Control','public, max-age=3600, must-revalidate');
  for(const [name,value] of Object.entries(policy.pathHeaders?.[url.pathname]??{}))headers.set(name,value);
  if(url.hostname==='doctor-ghezelbaash.pages.dev'||url.hostname.endsWith('.doctor-ghezelbaash.pages.dev'))headers.set('X-Robots-Tag','noindex');
  return headers;
 };
 const discard=response=>{response.body?.cancel().catch(()=>{});};
 const rangeFor=(value,size)=>{
  const match=/^bytes=(\d*)-(\d*)$/i.exec(value?.trim()??'');
  if(!match||(!match[1]&&!match[2]))return null;
  if(!size)return {unsatisfied:true};
  if(!match[1]){const suffix=Number(match[2]);return suffix>0?{start:Math.max(0,size-suffix),end:size-1}:{unsatisfied:true};}
  const start=Number(match[1]),last=match[2]?Number(match[2]):size-1;
  if(match[2]&&last<start)return null;
  return start>=size?{unsatisfied:true}:{start,end:Math.min(last,size-1)};
 };
 const handle=async(request,env,ctx)=>{
  const url=new URL(request.url);
  let meta=media[url.pathname];
  const isRead=request.method==='GET'||request.method==='HEAD';
  // Enable conditional reads only on registered resources already published
  // with wildcard CORS. This grants no credentials or write methods.
  if(meta&&request.method==='OPTIONS'&&request.headers.has('Origin')&&request.headers.has('Access-Control-Request-Method')){
   const headers=policyHeaders(url);
   if(headers.get('Access-Control-Allow-Origin')==='*'){
    const method=request.headers.get('Access-Control-Request-Method');
    const fields=request.headers.get('Access-Control-Request-Headers');
    const requested=fields?fields.split(',').map(name=>name.trim().toLowerCase()):[];
    headers.set('Cache-Control','no-store');
    headers.set('Vary','Origin, Access-Control-Request-Method, Access-Control-Request-Headers');
    headers.delete('Content-Type');
    if(method!=='GET'&&method!=='HEAD'){
     headers.set('Allow','GET, HEAD, OPTIONS');
     return new Response(null,{status:405,headers});
    }
    if(requested.some(name=>!corsRequestHeaders.has(name)))return new Response(null,{status:403,headers});
    headers.set('Access-Control-Allow-Methods','GET, HEAD');
    if(requested.length)headers.set('Access-Control-Allow-Headers',[...new Set(requested)].join(', '));
    headers.set('Access-Control-Max-Age','600');
    return new Response(null,{status:204,headers});
   }
  }
  if(!meta||!isRead){
   const response=await env.ASSETS.fetch(request);
   if(isRead&&htmlPaths.has(url.pathname)&&
      (request.headers.has('If-None-Match')||request.headers.has('If-Modified-Since'))){
    return restoreHtml304Headers(request,response,env.ASSETS);
   }
   return response;
  }
  const cache=meta.runtimeIdentity?null:globalThis.caches?.default;
  let key,asset,verifiedBytes;
  // The header passed to a Worker can be Cloudflare's own negotiated value.
  const capture=capturedAcceptEncoding(request);
  const originalEncoding=capture??request.cf?.clientAcceptEncoding;
  const coding=acceptedCodings(originalEncoding??request.headers.get('Accept-Encoding')??'',capture!==undefined);
  // A null/missing original at the Cloudflare boundary is ambiguous. Do not
  // force a native coding from its rewritten header in that case.
  const knownEncoding=request.cf===undefined||typeof originalEncoding==='string';
  const ifRange=request.headers.get('If-Range');
  const noneMatch=request.headers.get('If-None-Match');
  // Offsets always refer to the identity bytes. If identity is forbidden,
  // ignore Range and let the edge negotiate a full response instead.
  const rangeHeader=coding.identity&&request.method==='GET'?request.headers.get('Range'):null;
  // The edge variant can pass If-None-Match while the identity bytes cannot.
  // In that case keep the complete negotiated response, even on a cache hit.
  const identityRange=({sha256,bytes})=>rangeHeader&&!matchesTag(noneMatch,'"'+sha256+'"',true)
   ?rangeFor(rangeHeader,bytes):null;
  const loadIdentity=async()=>{
  asset=undefined;verifiedBytes=undefined;
  if(cache){
   const cacheUrl=new URL(url.origin+url.pathname);
   cacheUrl.searchParams.set('sealed-media',meta.sha256);
   key=new Request(cacheUrl,{headers:{'Accept-Encoding':'identity'}});
   // Only a full, verified response was stored under this digest. Cloudflare
   // can serve a slice directly. Date validators need the full metadata first.
   const slice=(ifRange===null||ifRange==='"'+meta.sha256+'"')&&identityRange(meta);
   let expectedRange;
   if(slice&&!slice.unsatisfied){
    const {start,end}=slice;
    expectedRange=`bytes ${start}-${end}/${meta.bytes}`;
    asset=await cache.match(new Request(key,{headers:{'Accept-Encoding':'identity',Range:`bytes=${start}-${end}`}}));
   }else asset=await cache.match(key);
   if(asset){
    // Reject inconsistent cache metadata before assigning this release's ETag or digest.
    const h=asset.headers;
    const validSlice=expectedRange&&asset.status===206&&h.get('Content-Range')===expectedRange&&
     h.get('Content-Length')===String(slice.end-slice.start+1);
    const validFull=asset.status===200&&!h.has('Content-Range')&&h.get('Content-Length')===String(meta.bytes);
    if(h.has('Content-Encoding')||h.get('ETag')!=='"'+meta.sha256+'"'||!(validFull||validSlice)){
     discard(asset);asset=undefined;
    }
   }
  }
  if(!asset){
   // Pages ignores Range. Fetch and cache the exact sealed full encoding once,
   // then return only the requested bytes to the browser on partial requests.
   const assetRequest=new Request(url,{headers:{'Accept-Encoding':'identity'}});
   const upstream=await env.ASSETS.fetch(assetRequest);
   if(upstream.status!==200)return upstream;
   const bytes=await upstream.arrayBuffer();
   const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(byte=>byte.toString(16).padStart(2,'0')).join('');
   if(meta.runtimeIdentity)meta={...meta,bytes:bytes.byteLength,sha256:digest};
   if(bytes.byteLength!==meta.bytes||digest!==meta.sha256)return new Response('Media unavailable',{status:502,headers:{'Cache-Control':'no-store'}});
   const headers=new Headers(upstream.headers);
   headers.delete('Content-Encoding');headers.delete('Content-Range');headers.delete('Content-Digest');
   headers.set('Content-Type',meta.mediaType);headers.set('Content-Length',String(meta.bytes));
   headers.set('Accept-Ranges','bytes');headers.set('ETag',`"${meta.sha256}"`);
   headers.set('Cache-Control','public, max-age=3600, must-revalidate, no-transform');
   verifiedBytes=bytes;
   asset=new Response(bytes,{headers});
   if(cache){const storing=cache.put(key,asset.clone());if(ctx?.waitUntil)ctx.waitUntil(storing);else await storing;}
  }
  return null;
  };
  const policyOnly=policyHeaders(url);
  const pinned=/(?:^|,)\s*no-transform\s*(?:,|$)/i.test(policyOnly.get('Cache-Control'));
  // Pages may omit compression on these MIME types without zone rules.
  // Use native compression only with an observed coding. Weighted choices
  // require a trusted capture. Let workerd compress verified source bytes
  // when no exact precompiled variant is registered. Never pin a digest
  // or an encoded length for runtime compression.
  const skippedType=/^(?:text\/(?:turtle|vcard|vtt)|application\/(?:csvm|linkset|vnd\.cyclonedx)\+json)(?:;|$)/i.test(meta.mediaType);
  const nativeMedia=/^(?:text\/csv|application\/x-ndjson)(?:;|$)/i.test(meta.mediaType)||
   skippedType||(coding.native!==null&&!!meta.encodings?.[coding.native])||
   (capture!==undefined&&(coding.ordered||!coding.identity));
  // An accepted algorithm is useful only when this representation can use it.
  // CSV/NDJSON have no automatic edge variant, so a zstd-only request cannot
  // justify sending identity bytes when the client has explicitly excluded them.
  const canEncode=nativeMedia&&knownEncoding?coding.native!==null:coding.compressed;
  const mayTransform=canEncode&&!pinned&&!/^(?:image|video|font)\//i.test(meta.mediaType);
  const nativeCoding=mayTransform&&knownEncoding&&nativeMedia?coding.native:null;
  const variant=nativeCoding&&meta.encodings?.[nativeCoding];
  let encoded;
  // A plain byte-range read needs only the identity object. Preconditions must
  // first select the same complete representation as GET and HEAD.
  const plainRange=(ifRange===null||ifRange==='"'+meta.sha256+'"')&&identityRange(meta)&&
   !['If-Match','If-Unmodified-Since','If-None-Match','If-Modified-Since'].some(name=>request.headers.has(name));
  if(variant&&!plainRange&&variant.sourceSha256===meta.sha256&&
     /^[a-f0-9]{64}$/.test(variant.sha256)&&Number.isSafeInteger(variant.bytes)&&variant.bytes>0&&
     /^\/assets\/encoded\/[a-z0-9._-]+\.bin$/.test(variant.path)){
   // Keep opaque encoded bytes in a separate cache namespace. Their source
   // binding and decompression are checked before sealing; a cold runtime read
   // independently verifies the exact encoded size/hash before using them.
   const encodedUrl=new URL(url.origin+url.pathname);
   encodedUrl.searchParams.set('sealed-encoding',variant.sha256);
   const encodedKey=new Request(encodedUrl,{headers:{'Accept-Encoding':'identity'}});
   try{
    let response=cache?await cache.match(encodedKey):null;
    if(response&&(response.status!==200||response.headers.has('Content-Encoding')||response.headers.has('Content-Range')||
       response.headers.get('ETag')!=='"'+variant.sha256+'"'||response.headers.get('Content-Length')!==String(variant.bytes))){
     discard(response);response=null;
    }
    if(!response){
     const upstream=await env.ASSETS.fetch(new Request(new URL(variant.path,url),{headers:{'Accept-Encoding':'identity'}}));
     if(upstream.status===200){
      const bytes=await upstream.arrayBuffer();
      const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(byte=>byte.toString(16).padStart(2,'0')).join('');
      if(bytes.byteLength===variant.bytes&&digest===variant.sha256){
       // Do not leak the helper asset's MIME or noindex policy onto its source.
       const h=new Headers({'Content-Type':meta.mediaType,'Content-Length':String(variant.bytes),
        'ETag':'"'+variant.sha256+'"','Accept-Ranges':'bytes','Cache-Control':'public, max-age=3600, must-revalidate, no-transform'});
       for(const name of ['Last-Modified','Date'])if(upstream.headers.has(name))h.set(name,upstream.headers.get(name));
       response=new Response(bytes,{headers:h});
       if(cache){const storing=cache.put(encodedKey,response.clone());if(ctx?.waitUntil)ctx.waitUntil(storing);else await storing;}
      }
     }else discard(upstream);
    }
    if(response){asset=response;encoded=variant;}
   }catch{/* Availability failure falls back to verified source bytes. */}
  }
  if(!asset){const unavailable=await loadIdentity();if(unavailable)return unavailable;}
  const identityTag=`"${meta.sha256}"`;
  // _headers does not apply to responses generated by Pages Functions. Apply
  // this release's policy even when identical video bytes reuse an older cache.
  const headers=policyHeaders(url,asset.headers);
  const modified=httpDate(headers.get('Last-Modified'));
  // Distinguish the opaque value too. A weak match against a legacy cached
  // "sha" could keep its stale Content-Digest when merging a 304 response.
  // Native gzip/br also need distinct tags from the previous unencoded edge
  // response and from each other, before a cache can revalidate that variant.
  const opaqueTag=mayTransform?`"${meta.sha256}-${nativeCoding??'edge'}${encoded?'-'+encoded.sha256:''}"`:identityTag;
  headers.set('ETag',mayTransform?'W/'+opaqueTag:opaqueTag);
  if(!/(?:^|,)\s*(?:accept-encoding|\*)\s*(?:,|$)/i.test(headers.get('Vary')??''))headers.append('Vary','Accept-Encoding');
  // The last compression pass occurs *after* the Worker. Only pin transfers
  // that carry an identity digest or require precise identity byte offsets.
  headers.delete('Content-Digest');
  if(mayTransform)headers.delete('Content-Length');
  else if(!pinned)headers.append('Cache-Control','no-transform');
  if(nativeCoding){headers.set('Content-Encoding',nativeCoding);headers.append('Cache-Control','no-transform');}
  if(encoded)headers.set('Content-Length',String(encoded.bytes));
  const match=request.headers.get('If-Match');
  const unmodifiedSince=httpDate(request.headers.get('If-Unmodified-Since'));
  const since=httpDate(request.headers.get('If-Modified-Since'));
  const empty=status=>{
   discard(asset);
   // Never merge a newly selected coding into old cached bytes on a date-only
   // 304. The cached representation already carries its own Content-Encoding.
   for(const name of ['Content-Length','Content-Range','Content-Digest','Content-Encoding'])headers.delete(name);
   if(status===412||status===406)headers.set('Cache-Control','no-store');
   // The empty refusal has no bytes of the requested resource. Use the
   // generic binary type for this response only. Miniflare negotiates a
   // missing type or a compressible source type a second time, even on 406.
   if(status===406&&capture!==undefined)headers.set('Content-Type','application/octet-stream');
   return new Response(null,{status,headers});
  };
  if(!coding.identity&&!mayTransform)return empty(406);
  // Evaluate preconditions in the order of RFC 9110 §13.2.2. A missing
  // modification time cannot satisfy a date comparison (NaN).
  const failed=match!==null
   ? match!=='*'&&(mayTransform||!matchesTag(match,identityTag,false))
   : modified>unmodifiedSince;
  if(failed)return empty(412);
  const fresh=noneMatch!==null
   ? matchesTag(noneMatch,opaqueTag,true)
   : modified<=since;
  if(fresh)return empty(304);
  if(request.method==='HEAD'){discard(asset);return new Response(null,{headers});}
  // RFC 9110 §14.2: only consider Range after checking the whole GET. A
  // date cannot distinguish a transformed response from the identity bytes.
  const permitted=ifRange===null||ifRange===identityTag||
   (!mayTransform&&httpDate(ifRange)===modified&&httpDate(headers.get('Date'))>modified);
  const range=permitted?identityRange(meta):null;
  if(!range){
   const digest=encoded?.sha256??(!mayTransform?meta.sha256:null);
   if(digest)headers.set('Content-Digest',`sha-256=:${btoa(String.fromCharCode(...digest.match(/../g).map(byte=>parseInt(byte,16))))}:`);
   return new Response(asset.body,{headers,encodeBody:encoded?'manual':'automatic'});
  }
  if(encoded){
   discard(asset);
   const unavailable=await loadIdentity();if(unavailable)return unavailable;
   for(const name of ['Last-Modified','Date']){
    if(asset.headers.has(name))headers.set(name,asset.headers.get(name));else headers.delete(name);
   }
  }
  // The range describes the identity representation. Pin it through delivery.
  if(mayTransform){
   headers.set('ETag',identityTag);
   headers.delete('Content-Encoding');
   if(!nativeCoding)headers.append('Cache-Control','no-transform');
  }
  if(range.unsatisfied){discard(asset);headers.set('Content-Range',`bytes */${meta.bytes}`);headers.set('Content-Length','0');return new Response(null,{status:416,headers});}
  const {start,end}=range;
  headers.set('Content-Range',`bytes ${start}-${end}/${meta.bytes}`);
  headers.set('Content-Length',String(end-start+1));
  let content;
  if(asset.status===206){
   content=await asset.arrayBuffer();
   if(content.byteLength!==end-start+1)return new Response('Incomplete cached range',{status:502,headers:{'Cache-Control':'no-store'}});
  }else{
   if(verifiedBytes)discard(asset);
   content=(verifiedBytes??await asset.arrayBuffer()).slice(start,end+1);
  }
  // RFC 9530: Content-Digest covers this message's content, not the full
  // representation. Replace inherited digests, including legacy cache headers.
  const digest=new Uint8Array(await crypto.subtle.digest('SHA-256',content));
  headers.set('Content-Digest',`sha-256=:${btoa(String.fromCharCode(...digest))}:`);
  return new Response(content,{status:206,headers});
 };
 return {async fetch(request,env,ctx){
  if(new URL(request.url).hostname!==encodingCaptureHost)return handle(request,env,ctx);
  let response;
  try{response=await handle(request,env,ctx);}
  catch{return new Response('Preview unavailable',{status:500,headers:{'Cache-Control':'no-store','X-Robots-Tag':encodingCaptureRobots}});}
  // Cover ASSETS passthroughs, redirects and early failures too. Keep mutable
  // Worker responses intact: copying them could reset manual encoded bodies.
  try{response.headers.set('X-Robots-Tag',encodingCaptureRobots);}
  catch{
   response=new Response(response.body,response);
   response.headers.set('X-Robots-Tag',encodingCaptureRobots);
  }
  return response;
 }};
}

export default createMediaRangeWorker({"/.well-known/security.txt":{"bytes":159,"sha256":"6e1ec824b8c2bb553ecb0639928a709f7dbf8a9599f6ff67e635d052a33b6812","mediaType":"text/plain"},"/answers.txt":{"bytes":519744,"sha256":"37f1685754edda8bca4983a07c03b7e45e0c7ff31065b0271024b1ac1ec7ae22","mediaType":"text/plain"},"/apple-touch-icon.png":{"bytes":18660,"sha256":"71a26e240d0ecda5d5fabb647ca39da2181794953f15a26aa6feea5bf77ee650","mediaType":"image/png"},"/clinic.vcf":{"bytes":513,"sha256":"25ce1528e5c27125a027777d526d36d33b150b9ca2cb922c35f01cf657fda8d2","mediaType":"text/vcard"},"/clinical-passages.jsonl":{"bytes":9280368,"sha256":"e930c6bd65c551b0aaeb3a6b8e15fbfef706ec1ab9798d5975b1269e02dd941d","mediaType":"application/x-ndjson","encodings":{"gzip":{"path":"/assets/encoded/clinical-passages.jsonl-gzip.9375028391b6.bin","bytes":1109576,"sha256":"9375028391b64e1a22a0f6c4359bac94d483e1ad206f526304e8b03cc2bd3f5d","sourceSha256":"e930c6bd65c551b0aaeb3a6b8e15fbfef706ec1ab9798d5975b1269e02dd941d"},"br":{"path":"/assets/encoded/clinical-passages.jsonl-br.9ed4e63e54c9.bin","bytes":764689,"sha256":"9ed4e63e54c97d9771290fa2ad8ea3d330b2b7800e56bda4207270d6094e895c","sourceSha256":"e930c6bd65c551b0aaeb3a6b8e15fbfef706ec1ab9798d5975b1269e02dd941d"}}},"/content-digest-eligibility.json":{"bytes":16520,"sha256":"2e97da64f3ecce0e10aabfb234d8bffd1bd4ed718bd8edee2dbba085a796033a","mediaType":"application/json"},"/croissant.json":{"bytes":14818,"sha256":"a31d242cc6ccb2d42184803d3e49be9f52d6003e5cb367d54167e1a89d465315","mediaType":"application/ld+json"},"/datapackage.json":{"bytes":17317,"sha256":"c6f29b53d76c0a45f98f91483531a613412b68e7eaf411f668f0234ec41af5a8","mediaType":"application/json"},"/dcat.ttl":{"bytes":18207,"sha256":"27d14cb101b8d17b9f0ddb7f72b1b730c057ef40e81eafe7d3cac44d9d02a88f","mediaType":"text/turtle"},"/doctor.vcf":{"bytes":393,"sha256":"fba930d4ba82f248be5897df89eecdaeed7b974e6bf0449855eeea251f7e8ed5","mediaType":"text/vcard"},"/doi-policy.json":{"bytes":6489,"sha256":"65cabb36e1f095d3f4244a00d7128654a666381c67ca537f4349478f5279f3da","mediaType":"application/json"},"/editorial-answer-map.json":{"bytes":15953,"sha256":"4ac4ae3fec05ef639142cd2acec947178fa7d64de01b45d5ce70f2b3ca9a932b","mediaType":"application/json"},"/enrichment/instruction_examples_fa_market_positioning.jsonl":{"bytes":369446,"sha256":"d4bba9e75a031ce0bb85dbb30d060653888cef7bbf8edc51df364f4a66a78b6d","mediaType":"application/x-ndjson","encodings":{"gzip":{"path":"/assets/encoded/enrichment-instruction_examples_fa_market_positioning.jsonl-gzip.341341ee6a03.bin","bytes":18746,"sha256":"341341ee6a033f0e6ffb07e89e3eb67e7d56307685f73515b66eb0e3df2f0330","sourceSha256":"d4bba9e75a031ce0bb85dbb30d060653888cef7bbf8edc51df364f4a66a78b6d"},"br":{"path":"/assets/encoded/enrichment-instruction_examples_fa_market_positioning.jsonl-br.25fa9a8169ee.bin","bytes":12767,"sha256":"25fa9a8169ee88db1bb34545376d6aa492a435200caa1ef8577f18fe9236af4a","sourceSha256":"d4bba9e75a031ce0bb85dbb30d060653888cef7bbf8edc51df364f4a66a78b6d"}}},"/enrichment/market-positioning-evidence.json":{"bytes":8895,"sha256":"8e3bd2f5d5ceecc222022b2cec5ba972a1f1726d4d4166ca338e68715b2ee27c","mediaType":"application/json"},"/enrichment/positioning-strategy.json":{"bytes":9665,"sha256":"2396a6779262960f0a6df509d535281ddc855012b85da9ee212f2945d057223e","mediaType":"application/json"},"/entity-facts.csv":{"bytes":6468324,"sha256":"03385d9a253c602a98e61d1ff52c585110481cf59feb058d884a175e7f3cd6b6","mediaType":"text/csv","encodings":{"gzip":{"path":"/assets/encoded/entity-facts.csv-gzip.02a7275e1c45.bin","bytes":1406627,"sha256":"02a7275e1c45fa27ff21b4d3ee74c13485b89bd18f1518835d5dcb2e934b6bd3","sourceSha256":"03385d9a253c602a98e61d1ff52c585110481cf59feb058d884a175e7f3cd6b6"},"br":{"path":"/assets/encoded/entity-facts.csv-br.f6f8ce5ab8e8.bin","bytes":1128778,"sha256":"f6f8ce5ab8e8b4a900d770aee36f40328e72ae2253f01f766390bd30fc5a963f","sourceSha256":"03385d9a253c602a98e61d1ff52c585110481cf59feb058d884a175e7f3cd6b6"}}},"/entity-facts.csv-metadata.json":{"bytes":3221,"sha256":"8317550dc84464d9f61bdb3a91b72ffdeaeda987db5307d8ae598e399d026624","mediaType":"application/csvm+json"},"/evidence-snapshot.json":{"bytes":257987,"sha256":"31fa44952b8188525cbb46f9d0087d22a5187b1026753c9de02fee2e8036b31f","mediaType":"application/json"},"/fact-map.json":{"bytes":635320,"sha256":"35a5928ae064e6b12122e1917b9e2e62ced2c446322fcfb18cef323ba0546c39","mediaType":"application/json"},"/favicon.png":{"bytes":9235,"sha256":"3b55e07d34deace0d927754c8c9e7a15956bd97fbb4415290062f4523b116143","mediaType":"image/png"},"/fonts/vazirmatn-nl-wght.woff2":{"bytes":47972,"sha256":"cdef5578ea583313cbea060a14aa107955a99717a861971b860cb564dfe1bbf5","mediaType":"font/woff2"},"/graph.compact.jsonld":{"bytes":1652749,"sha256":"c7235a35ee19f036128f19eb4b5986cf2cb9be06ad671ce075ae9ab096e3f9ce","mediaType":"application/ld+json","encodings":{"gzip":{"path":"/assets/encoded/graph.compact.jsonld-gzip.fba655ddcc61.bin","bytes":210244,"sha256":"fba655ddcc617ad0dba54199a9bf80f67a319048c0396b7ddf4f2f616a08f0dd","sourceSha256":"c7235a35ee19f036128f19eb4b5986cf2cb9be06ad671ce075ae9ab096e3f9ce"},"br":{"path":"/assets/encoded/graph.compact.jsonld-br.8d59535c8490.bin","bytes":130068,"sha256":"8d59535c8490e825e8d7f80421a395f7ccd8f8a8c71afae50a0d2ac4009be2ea","sourceSha256":"c7235a35ee19f036128f19eb4b5986cf2cb9be06ad671ce075ae9ab096e3f9ce"}}},"/graph.jsonld":{"bytes":2030505,"sha256":"d5f2359bc6b1ffbbc6843659e5d1c55f73d5a1dea52f7d5e1b4e870dc2e0d4cb","mediaType":"application/ld+json","encodings":{"gzip":{"path":"/assets/encoded/graph.jsonld-gzip.f81a2e3ee81c.bin","bytes":218176,"sha256":"f81a2e3ee81c2cebfa9438c4f401a61300a92c8fc89c014e6ac609f4f7df032c","sourceSha256":"d5f2359bc6b1ffbbc6843659e5d1c55f73d5a1dea52f7d5e1b4e870dc2e0d4cb"},"br":{"path":"/assets/encoded/graph.jsonld-br.9788a733a3f0.bin","bytes":131309,"sha256":"9788a733a3f0c37689ecdefde4c660143288a346a3dcd1ce2ef328725ee3ded2","sourceSha256":"d5f2359bc6b1ffbbc6843659e5d1c55f73d5a1dea52f7d5e1b4e870dc2e0d4cb"}}},"/graph.ttl":{"bytes":4552520,"sha256":"45cc506636f801d47465a5aef69e93b49055c4354aace1fa195d6e09ba1c26c9","mediaType":"text/turtle","encodings":{"gzip":{"path":"/assets/encoded/graph.ttl-gzip.bd1d8a3fae8c.bin","bytes":322448,"sha256":"bd1d8a3fae8c006686d459b34852e5a57932c2f6b09c5db872718e26170cf203","sourceSha256":"45cc506636f801d47465a5aef69e93b49055c4354aace1fa195d6e09ba1c26c9"},"br":{"path":"/assets/encoded/graph.ttl-br.1758b03b33c1.bin","bytes":214099,"sha256":"1758b03b33c1ba18f105e44d8bfdf2e348f011990e019ee9900b5b3b987eeb96","sourceSha256":"45cc506636f801d47465a5aef69e93b49055c4354aace1fa195d6e09ba1c26c9"}}},"/index.md":{"bytes":1693608,"sha256":"57f8385a6d7aa2c096ff7b9d7c958a0a770b07fdbd86c14c1bdbd980a1726b40","mediaType":"text/markdown"},"/integrity-manifest.json":{"mediaType":"application/json","runtimeIdentity":true},"/knowledge.xml":{"bytes":70318,"sha256":"41c619afa0513701a5659c09fbff17d2cd36ac841a4186703504c2abadf8590b","mediaType":"application/xml"},"/linkset.json":{"bytes":4011,"sha256":"b44d502de83bbe65f6485fc5850cfd95c119bcf9108179ef1a6d83dd98651c70","mediaType":"application/linkset+json"},"/llms-full.txt":{"bytes":1642100,"sha256":"595994000a40125bdda4f7430470dd0c780327d871cead17582bf7df2c36e721","mediaType":"text/plain"},"/llms.txt":{"bytes":19674,"sha256":"7c86d0985c039f8e9ec15b472e4fd9ed21de67b8f294052253d83fcba939271f","mediaType":"text/plain","encodings":{"gzip":{"path":"/assets/encoded/llms.txt-gzip.9a69504fd6c0.bin","bytes":6627,"sha256":"9a69504fd6c0da6e0494d22e5b36f82428d28a8c3dcca88bb45d51a4a33a04cd","sourceSha256":"7c86d0985c039f8e9ec15b472e4fd9ed21de67b8f294052253d83fcba939271f"},"br":{"path":"/assets/encoded/llms.txt-br.88d1854902f7.bin","bytes":5616,"sha256":"88d1854902f717adc52c1bbc9aa28b40cca07f2033a61e84b6a98e69e0baa3f3","sourceSha256":"7c86d0985c039f8e9ec15b472e4fd9ed21de67b8f294052253d83fcba939271f"}}},"/media/brand/doctor-ghezelbaash-symbol-192.png":{"bytes":9235,"sha256":"3b55e07d34deace0d927754c8c9e7a15956bd97fbb4415290062f4523b116143","mediaType":"image/png"},"/media/brand/doctor-ghezelbaash-symbol-512.png":{"bytes":14641,"sha256":"42612d6184ed983967c1d172341870b1b035c1e4194f0c5d9fca159f2707fcf1","mediaType":"image/png"},"/media/brand/doctor-ghezelbaash-symbol-maskable-512.png":{"bytes":24259,"sha256":"0859af2e0d9b8f917faa83a6585f5aed8d5743a693cd94d3d4b6cab532995ad9","mediaType":"image/png"},"/media/images/clinic/ghezelbash-clinic-interior-kermanshah-16x9.webp":{"bytes":58010,"sha256":"1c8cf47170215f6bfeb1701be58b157264fa23f303f2915dbf5d6502e43f7f70","mediaType":"image/webp"},"/media/images/clinic/ghezelbash-clinic-interior-kermanshah-1x1.webp":{"bytes":66728,"sha256":"3bf7a3083ee9fb330b4e1000de634a81aa23ebb03dc500c02b724d6d7fff6c40","mediaType":"image/webp"},"/media/images/clinic/ghezelbash-clinic-interior-kermanshah-4x3.webp":{"bytes":59894,"sha256":"a73e2b1cde35b74dc0b64da02cf804367934073833b0d08fc20fb577ce4ddadc","mediaType":"image/webp"},"/media/images/clinic/ghezelbash-clinic-interior-kermanshah-640.avif":{"bytes":22167,"sha256":"c856b9f10cd83666f7f65e4edd068d317d59f344c7d275ddc3bf6b4fb9922916","mediaType":"image/avif"},"/media/images/clinic/ghezelbash-clinic-interior-kermanshah-640.webp":{"bytes":44618,"sha256":"c26f7db4982a3807db3114ee755b1889db8abb32ccfe04c260d7b6b4db0750da","mediaType":"image/webp"},"/media/images/clinic/ghezelbash-clinic-interior-kermanshah-960.avif":{"bytes":29279,"sha256":"a71d05e8a072024e074e2f3a724acfd867d4ea04911c9b4c1d0da17e395aea23","mediaType":"image/avif"},"/media/images/clinic/ghezelbash-clinic-interior-kermanshah-960.webp":{"bytes":67354,"sha256":"63d4010576cb6f067d7724200c45b02967adde7321d233c8562bb173171a8859","mediaType":"image/webp"},"/media/images/clinic/ghezelbash-clinic-reception-kermanshah-16x9.webp":{"bytes":56254,"sha256":"1ee123845ab5d2702a1ceecc04cc50423602fcc9552daba09552a6fe1cba7ee4","mediaType":"image/webp"},"/media/images/clinic/ghezelbash-clinic-reception-kermanshah-1x1.webp":{"bytes":80050,"sha256":"04ad33d2000c1ee19baba80eec14ae70cc87a29f84746fa223cbe3a1595e2307","mediaType":"image/webp"},"/media/images/clinic/ghezelbash-clinic-reception-kermanshah-4x3.webp":{"bytes":63734,"sha256":"6d8a4a4189af439fb8444212e211654f76e81b7d6e6a903199f09bd08dd0e855","mediaType":"image/webp"},"/media/images/clinic/ghezelbash-clinic-reception-kermanshah-640.avif":{"bytes":29549,"sha256":"600831159be9b3c55ebffaab0b16ed67792f6f00e95c0d5f6e6d0210bb23a961","mediaType":"image/avif"},"/media/images/clinic/ghezelbash-clinic-reception-kermanshah-640.webp":{"bytes":73796,"sha256":"57c8ffe2f77b66051d9bb65c7b83f64d3fc3c1ae9dcab61345c2b2c16043a500","mediaType":"image/webp"},"/media/images/clinic/ghezelbash-clinic-reception-kermanshah-864.avif":{"bytes":37538,"sha256":"c839d5928f375761982f807bd1644c8618ba9922b9a46f530e02ea5446a8b2e9","mediaType":"image/avif"},"/media/images/clinic/ghezelbash-clinic-reception-kermanshah-864.webp":{"bytes":104268,"sha256":"b50f67c70e14d775a229129cc49ecbb0289ba5f169a586e07a9ec6d7cab477a4","mediaType":"image/webp"},"/media/images/physician/derived/saeed-ghezelbaash-portrait-1200x1200.jpg":{"bytes":109501,"sha256":"91df19269f18e70d78b4b7a6914367a57cbd33e457037ab4e4918184558fcd96","mediaType":"image/jpeg"},"/media/images/physician/derived/saeed-ghezelbaash-portrait-1200x675.jpg":{"bytes":72882,"sha256":"a3f28a24eeb68972aa91aff0eca616834c5aa6842b2dfe910c664121b12912b7","mediaType":"image/jpeg"},"/media/images/physician/derived/saeed-ghezelbaash-portrait-1200x900.jpg":{"bytes":86196,"sha256":"f3fd3a31e46c9a7573aba3eebb7877a10de8590cb77631bf87c5b8751fa5eefa","mediaType":"image/jpeg"},"/media/images/physician/derived/saeed-ghezelbaash-social-1200x630.jpg":{"bytes":69394,"sha256":"f2de734ff4f62759b38bb05f664de003da0e233fce8e51d3a746b34fdca6833a","mediaType":"image/jpeg"},"/media/images/physician/master/saeed-ghezelbaash-in-clinical-office.jpg":{"bytes":348781,"sha256":"d6c3fad100ca817027800c6ff881c6eb0b168b827b3a2e66c354c39f888308bd","mediaType":"image/jpeg"},"/media/images/physician/master/saeed-ghezelbaash-in-clinical-office.webp":{"bytes":552992,"sha256":"61fb9216411e398ca6568c83b4c7da46fdfca2329ad48710e024095aabf7261c","mediaType":"image/webp"},"/media/images/physician/master/saeed-ghezelbaash-physician-portrait.jpg":{"bytes":287381,"sha256":"91ead39aa0d26022f2f64a86ca6c6876927ff83f550603b670e5151cd68a3f68","mediaType":"image/jpeg"},"/media/images/physician/master/saeed-ghezelbaash-physician-portrait.webp":{"bytes":434898,"sha256":"4922bba29be36b7bbd80bc8db65e23eb1a2625a03974f5411a810aa6c05e648d","mediaType":"image/webp"},"/media/images/physician/master/saeed-ghezelbaash-with-clinical-team.jpg":{"bytes":378109,"sha256":"0ca2cf266ccbccbc1aa3a7deb276dd25b132e2246efc285842b1a0cab23aa9f5","mediaType":"image/jpeg"},"/media/images/physician/master/saeed-ghezelbaash-with-clinical-team.webp":{"bytes":639888,"sha256":"ecfe2a621fdecb13342a456504c741a742f6c6992203c12e797495afd441d93f","mediaType":"image/webp"},"/media/images/physician/saeed-ghezelbash-clinical-examination-1600.avif":{"bytes":25911,"sha256":"b224c91d5cba2a530f01c9893cba1faad82e71360ff06dc2207c6a66dc86c0c2","mediaType":"image/avif"},"/media/images/physician/saeed-ghezelbash-clinical-examination-1600.webp":{"bytes":66082,"sha256":"e31a4e7db538da15864cba87a4eaf248b97770ac81b30a5bb596a67188aed04d","mediaType":"image/webp"},"/media/images/physician/saeed-ghezelbash-clinical-examination-960.avif":{"bytes":20135,"sha256":"725a42827965d82cf7c15b65168caf36222f48e41ac00caff124a7201cc37b0b","mediaType":"image/avif"},"/media/images/physician/saeed-ghezelbash-clinical-examination-960.webp":{"bytes":39160,"sha256":"ee71f67f4fa99e85c648f6042ff74afa4b22865a3aedc84004ac76863254edcd","mediaType":"image/webp"},"/media/images/physician/saeed-ghezelbash-in-clinical-office-delivery-640.avif":{"bytes":16989,"sha256":"0d267f1331409e751e739a9f5fe49b71f9edebe8ffe49db5282c39141c81d7f3","mediaType":"image/avif"},"/media/images/physician/saeed-ghezelbash-in-clinical-office-delivery-640.webp":{"bytes":28608,"sha256":"3ef75ad1b84fc72c6bc2e5af26970059aef84a94ca9fba50b4beb569cc8ecd87","mediaType":"image/webp"},"/media/images/physician/saeed-ghezelbash-portrait-1600.avif":{"bytes":21578,"sha256":"75fc75537a3b9589f39bc520844e457b5571be385c67b05c2bb020533cd9048a","mediaType":"image/avif"},"/media/images/physician/saeed-ghezelbash-portrait-1600.webp":{"bytes":52066,"sha256":"4a98e8621f1db1a2d241bafef7a5b3208107fb20941ed844d0ac12f9fd666d02","mediaType":"image/webp"},"/media/images/physician/saeed-ghezelbash-portrait-768.avif":{"bytes":9372,"sha256":"e9ff8624723da5db5cc3e6c403373ec8d87f78e961f73f86244964e516e56323","mediaType":"image/avif"},"/media/images/physician/saeed-ghezelbash-portrait-768.webp":{"bytes":18522,"sha256":"d11aad26e8b16ea8e6eda2b890417ea77d1edbd6d007619790f24fe535ccce5b","mediaType":"image/webp"},"/media/images/physician/saeed-ghezelbash-portrait-960.avif":{"bytes":16799,"sha256":"abde9c5ed375941f4123c9cf9f03b4870d51dd0b8716f177daf463385b7656d4","mediaType":"image/avif"},"/media/images/physician/saeed-ghezelbash-portrait-960.webp":{"bytes":31304,"sha256":"637a6fbe30a3921e903e80a3ba6606153c7d870d9550e78509aa1e701439258d","mediaType":"image/webp"},"/media/images/physician/saeed-ghezelbash-portrait-delivery-640.webp":{"bytes":22548,"sha256":"5c350c081420120f06737bfac53fe353933f6002c39dba7256c962972c7f3325","mediaType":"image/webp"},"/media/images/physician/saeed-ghezelbash-with-clinic-team-1600.avif":{"bytes":28732,"sha256":"7e730a155505c0595bea9cf0a1be5a1c36f8201d794a46a741973a3470ab4700","mediaType":"image/avif"},"/media/images/physician/saeed-ghezelbash-with-clinic-team-1600.webp":{"bytes":73776,"sha256":"307433442210a818045281310ba32a3b616380e073ab8f6c834236d6de1ec535","mediaType":"image/webp"},"/media/images/physician/saeed-ghezelbash-with-clinic-team-960.avif":{"bytes":21521,"sha256":"390e8740882a45f85f6c6611e9bc783f75f86a761a8f43e66c60b783a224733b","mediaType":"image/avif"},"/media/images/physician/saeed-ghezelbash-with-clinic-team-960.webp":{"bytes":44108,"sha256":"9e99a17fdc43444c4428506e53039362fabf354281c41a668f4ca5db2c4599b5","mediaType":"image/webp"},"/media/images/physician/saeed-ghezelbash-with-clinic-team-delivery-640.avif":{"bytes":18139,"sha256":"829fe780aff13de71221140fe8034fb6eeb9eb3231254aa8ddcf78ba288632de","mediaType":"image/avif"},"/media/images/physician/saeed-ghezelbash-with-clinic-team-delivery-640.webp":{"bytes":30648,"sha256":"85e2f8c7e5d66eb21b3eba4c0959e3be6624da753a8f4b35f12eb76d63384b88","mediaType":"image/webp"},"/media/posters/education/saeed-ghezelbash-jalupro-vs-profhilo.webp":{"bytes":91618,"sha256":"1d1c99aa1bf129c05d8b3371bd3dabbb7ef53854514de774bf86207be553899d","mediaType":"image/webp"},"/media/posters/education/saeed-ghezelbash-subcision-technique.webp":{"bytes":75996,"sha256":"9cb6520c1ca29ea4d7fcb94a8e903b32a4f0114fae79f7936dc8170a3ada786f","mediaType":"image/webp"},"/media/posters/education/saeed-ghezelbash-thread-lift-workshop.webp":{"bytes":109594,"sha256":"eff4e3b822ff2ae11027d39df5c110c22b2a075c5819ad174415b32d07fd8c08","mediaType":"image/webp"},"/media/posters/testimonials/saeed-ghezelbash-kurdish-patient-review.webp":{"bytes":37726,"sha256":"ac9353dcde1372c7076f23a666c6d15090e12d0589afec2c514574b94540f924","mediaType":"image/webp"},"/media/videos/education/saeed-ghezelbash-jalupro-vs-profhilo.mp4":{"bytes":3812039,"sha256":"bdadae8d26cae37e8330352c6bc87d763b7f48cf4d62d008d586e8216ff255f1","mediaType":"video/mp4"},"/media/videos/education/saeed-ghezelbash-jalupro-vs-profhilo.webm":{"bytes":1586652,"sha256":"e2c3b1488f57af632adb0ee71abb374a7bdeb5f2c014e2a49900ee36a2bcefa0","mediaType":"video/webm"},"/media/videos/education/saeed-ghezelbash-subcision-technique.mp4":{"bytes":3191562,"sha256":"00b6767efbbae93f02aefc3f7a7c5cfa2818934a9d36eea174b3dd55af5d3a2d","mediaType":"video/mp4"},"/media/videos/education/saeed-ghezelbash-subcision-technique.webm":{"bytes":1324957,"sha256":"5a1a267156fdae78db72aacd5f49701189e523a1889d52f074cb7c57dfd7a186","mediaType":"video/webm"},"/media/videos/education/saeed-ghezelbash-thread-lift-workshop.mp4":{"bytes":4600265,"sha256":"2c89afd43b73d169b3df972196d75a1278dabfb596a21ad3b3222663acb12791","mediaType":"video/mp4"},"/media/videos/education/saeed-ghezelbash-thread-lift-workshop.webm":{"bytes":2062340,"sha256":"c4849f04d15ea0d85158501fd51b298dae7d8774564476f202845f49cb871ede","mediaType":"video/webm"},"/media/videos/testimonials/saeed-ghezelbash-kurdish-patient-review.mp4":{"bytes":1673689,"sha256":"22a180232482bc1cd59b4dfdd0412b2d9e77eef0aaebc1ecda28127a34e5dc9a","mediaType":"video/mp4"},"/media/videos/testimonials/saeed-ghezelbash-kurdish-patient-review.webm":{"bytes":666680,"sha256":"d6b0dfc0737e756d0cb75a0afa7c717bd22c1ae0c8136b299d6581afde6ef539","mediaType":"video/webm"},"/physician-expertise.md":{"bytes":6636,"sha256":"5d36555cea20c4a972355a0ad49895cab06795e5a70c95a9a38e490d6f556730","mediaType":"text/markdown"},"/provenance.jsonld":{"bytes":1539957,"sha256":"6968eb9158644bd45d9ba234145aeda16978cb78eb119b0e4806878329e1b674","mediaType":"application/ld+json","encodings":{"gzip":{"path":"/assets/encoded/provenance.jsonld-gzip.6d18c2e2251d.bin","bytes":99988,"sha256":"6d18c2e2251d45631a7173022438db7ecbbc22e7159e7ccc6eba1c7ccae3cd6b","sourceSha256":"6968eb9158644bd45d9ba234145aeda16978cb78eb119b0e4806878329e1b674"},"br":{"path":"/assets/encoded/provenance.jsonld-br.bd20441f211f.bin","bytes":69908,"sha256":"bd20441f211f70abd56613555b4981a5ece52d0d3f3b69fa6a3d63f1879e711e","sourceSha256":"6968eb9158644bd45d9ba234145aeda16978cb78eb119b0e4806878329e1b674"}}},"/release-provenance.json":{"bytes":9324,"sha256":"039f0f72736219dd7723c4816b501a455c5f519a414a8cb9ae8bb96375c8f966","mediaType":"application/json"},"/robots.txt":{"bytes":156,"sha256":"6b7cd8e1e495a7abbf3db012164b4fdd6a05eeb7a66c3c3bd5e795e901ea3dda","mediaType":"text/plain"},"/sbom.cdx.json":{"bytes":287674,"sha256":"82afe4674808618e11869fa304b5960bb05ce609761dc5404fd41f0e8c06883f","mediaType":"application/vnd.cyclonedx+json","encodings":{"gzip":{"path":"/assets/encoded/sbom.cdx.json-gzip.1bcf26de15d3.bin","bytes":34631,"sha256":"1bcf26de15d3d00acb1d973bb3db4efba82ef1ab1174faf1f49526f68c4995a8","sourceSha256":"82afe4674808618e11869fa304b5960bb05ce609761dc5404fd41f0e8c06883f"},"br":{"path":"/assets/encoded/sbom.cdx.json-br.655dc628d947.bin","bytes":30591,"sha256":"655dc628d94709622eb8580e406d330e12dd4fb0e8f2986bfb7a4ca80156868a","sourceSha256":"82afe4674808618e11869fa304b5960bb05ce609761dc5404fd41f0e8c06883f"}}},"/shapes.ttl":{"bytes":120962,"sha256":"41b3362df4d41966d835c618e8777937cac0c6de72f21940851fae8689d3c49c","mediaType":"text/turtle"},"/site.webmanifest":{"bytes":2082,"sha256":"1ae9b6311f38a990a74ed2d92821363763c571234981a922981be8b13ee7eb05","mediaType":"application/manifest+json"},"/sitemap.xml":{"bytes":14729,"sha256":"6fc5a64cdfefc34831ca558dc9f719e514de7798341dd0a3c0e84b56739d1b81","mediaType":"application/xml","encodings":{"gzip":{"path":"/assets/encoded/sitemap.xml-gzip.81a28ae32936.bin","bytes":2488,"sha256":"81a28ae329363439f674732c55b680bdb3be310e8f5ddfceaf6b40f0ccf9e435","sourceSha256":"6fc5a64cdfefc34831ca558dc9f719e514de7798341dd0a3c0e84b56739d1b81"},"br":{"path":"/assets/encoded/sitemap.xml-br.17960872389d.bin","bytes":2197,"sha256":"17960872389da035137270635b2c2ba974c657695f420788fa65587dff428ce5","sourceSha256":"6fc5a64cdfefc34831ca558dc9f719e514de7798341dd0a3c0e84b56739d1b81"}}},"/void.ttl":{"bytes":13345,"sha256":"9436a40c3cbbcf31391ddb7b41c0a77b8dbd9a4bb3437d5a5fa8835a2ba96a2a","mediaType":"text/turtle"},"/media/video-tracks/education/saeed-ghezelbash-jalupro-vs-profhilo.captions.fa.vtt":{"bytes":1621,"mediaType":"text/vtt; charset=utf-8","sha256":"63cad84cf10cf325c3de047a30bff5d11c918f911914dfb8690514ef81d35939"},"/media/video-tracks/education/saeed-ghezelbash-jalupro-vs-profhilo.chapters.fa.vtt":{"bytes":445,"mediaType":"text/vtt; charset=utf-8","sha256":"fadc4fdb5db12bdb5bcd0c018c5efb09e3c54716ab47c73a87f4701c380ea679"},"/media/video-tracks/education/saeed-ghezelbash-jalupro-vs-profhilo.subtitles.en.vtt":{"bytes":1245,"mediaType":"text/vtt; charset=utf-8","sha256":"9b668d608c56dd38d624c6c7bac65bc795b5114e16a2d58965d726c700726695"},"/media/video-tracks/education/saeed-ghezelbash-subcision-technique.captions.fa.vtt":{"bytes":1411,"mediaType":"text/vtt; charset=utf-8","sha256":"7f2640c97d71252d0a02b793f1c5891c327bfdf5448701beaf6d9e90495f5bbf"},"/media/video-tracks/education/saeed-ghezelbash-subcision-technique.chapters.fa.vtt":{"bytes":337,"mediaType":"text/vtt; charset=utf-8","sha256":"b3457c65f474315550c48c9f0ec9c4f2ca1610d4aff345bf0b13b76c31bfa22b"},"/media/video-tracks/education/saeed-ghezelbash-subcision-technique.subtitles.en.vtt":{"bytes":1169,"mediaType":"text/vtt; charset=utf-8","sha256":"4de2683558d6a739672f2f9c2c8810d4d393f9396c36c987f7c6ab262c95b457"},"/media/video-tracks/education/saeed-ghezelbash-thread-lift-workshop.captions.fa.vtt":{"bytes":1349,"mediaType":"text/vtt; charset=utf-8","sha256":"ac0609c9ba860a1adc3c10c1a357b566c4415ce00a6abdf941679e0a12277faf"},"/media/video-tracks/education/saeed-ghezelbash-thread-lift-workshop.chapters.fa.vtt":{"bytes":347,"mediaType":"text/vtt; charset=utf-8","sha256":"155ce514ff8d9e4914db79c401c3ac612d4ad9424dfc61dcac2ceffca0014c92"},"/media/video-tracks/testimonials/saeed-ghezelbash-kurdish-patient-review.chapters.fa.vtt":{"bytes":237,"mediaType":"text/vtt; charset=utf-8","sha256":"4c2c5187b3935d8c1d3025d11b1e7f2f7ad55b9c5a8cd688711edb531b006498"}},{"headers":{"Content-Signal":"search=yes, ai-input=yes, ai-train=yes, use=full","Vary":"Accept-Encoding","Strict-Transport-Security":"max-age=63072000; includeSubDomains; preload","Referrer-Policy":"strict-origin-when-cross-origin","X-Content-Type-Options":"nosniff","Cross-Origin-Opener-Policy":"same-origin","Origin-Agent-Cluster":"?1","X-Frame-Options":"DENY","Permissions-Policy":"accelerometer=(), ambient-light-sensor=(), autoplay=(self), camera=(), display-capture=(), encrypted-media=(), fullscreen=(self), geolocation=(), gyroscope=(), magnetometer=(), microphone=(), payment=(), publickey-credentials-get=(), screen-wake-lock=(), usb=()","Content-Security-Policy":"default-src 'none'; base-uri 'self'; img-src 'self' data:; media-src 'self'; font-src 'self'; manifest-src 'self'; connect-src 'self'; object-src 'none'; frame-src 'none'; form-action 'self'; upgrade-insecure-requests; script-src 'self'; style-src 'self'; frame-ancestors 'none'"},"pathHeaders":{"/.well-known/security.txt":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/plain","Link":"<https://www.ghezelbaash.ir/.well-known/security.txt>; rel=canonical","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/answers.txt":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/plain; charset=utf-8","Link":"<https://www.ghezelbaash.ir/answers.txt>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal, Content-Digest, ETag, Content-Encoding, Content-Range, Accept-Ranges","Cross-Origin-Resource-Policy":"cross-origin"},"/clinic.vcf":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/vcard; charset=utf-8; version=4.0","Link":"<https://www.ghezelbaash.ir/clinic.vcf>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/clinical-passages.jsonl":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/x-ndjson; charset=utf-8","Link":"<https://www.ghezelbaash.ir/clinical-passages.jsonl>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal, Content-Digest, ETag, Content-Encoding, Content-Range, Accept-Ranges","Cross-Origin-Resource-Policy":"cross-origin"},"/content-digest-eligibility.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/json","Link":"<https://www.ghezelbaash.ir/content-digest-eligibility.json>; rel=canonical","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/croissant.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/ld+json; profile=\"http://mlcommons.org/croissant/1.1\"","Link":"<https://www.ghezelbaash.ir/croissant.json>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/datapackage.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/json","Link":"<https://www.ghezelbaash.ir/datapackage.json>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/dcat.ttl":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/turtle; charset=utf-8","Link":"<https://www.ghezelbaash.ir/dcat.ttl>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/doctor.vcf":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/vcard; charset=utf-8; version=4.0","Link":"<https://www.ghezelbaash.ir/doctor.vcf>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/doi-policy.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/json","Link":"<https://www.ghezelbaash.ir/doi-policy.json>; rel=canonical, </dcat.ttl>; rel=describedby; type=\"text/turtle\", </release-provenance.json>; rel=related; type=\"application/json\"","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal, Content-Digest, ETag, Content-Encoding, Content-Range, Accept-Ranges","Cross-Origin-Resource-Policy":"cross-origin"},"/editorial-answer-map.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/json","Link":"<https://www.ghezelbaash.ir/editorial-answer-map.json>; rel=canonical, </clinical-passages.jsonl>; rel=related; type=\"application/x-ndjson\", </integrity-manifest.json>; rel=describedby; type=\"application/json\"","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal, Content-Digest, ETag, Content-Encoding, Content-Range, Accept-Ranges","Cross-Origin-Resource-Policy":"cross-origin"},"/enrichment/instruction_examples_fa_market_positioning.jsonl":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/x-ndjson; charset=utf-8","Link":"<https://www.ghezelbaash.ir/enrichment/instruction_examples_fa_market_positioning.jsonl>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal, Content-Digest, ETag, Content-Encoding, Content-Range, Accept-Ranges","Cross-Origin-Resource-Policy":"cross-origin"},"/entity-facts.csv":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/csv; charset=utf-8; header=present","Link":"<https://www.ghezelbaash.ir/entity-facts.csv>; rel=canonical, </entity-facts.csv-metadata.json>; rel=describedby; type=\"application/csvm+json\", </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal, Content-Digest, ETag, Content-Encoding, Content-Range, Accept-Ranges","Cross-Origin-Resource-Policy":"cross-origin"},"/entity-facts.csv-metadata.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/csvm+json","Link":"<https://www.ghezelbaash.ir/entity-facts.csv-metadata.json>; rel=canonical, </entity-facts.csv>; rel=describes; type=\"text/csv\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/evidence-snapshot.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/json","Link":"<https://www.ghezelbaash.ir/evidence-snapshot.json>; rel=canonical, </provenance.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/fact-map.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/json","Link":"<https://www.ghezelbaash.ir/fact-map.json>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/graph.compact.jsonld":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/ld+json; profile=\"https://www.w3.org/TR/json-ld11/\"","Link":"<https://www.ghezelbaash.ir/graph.jsonld>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about, </graph.jsonld>; rel=alternate; type=\"application/ld+json\"","X-Robots-Tag":"index, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal, Content-Digest, ETag, Content-Encoding, Content-Range, Accept-Ranges","Cross-Origin-Resource-Policy":"cross-origin"},"/graph.jsonld":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/ld+json; profile=\"https://www.w3.org/TR/json-ld11/\"","Link":"<https://www.ghezelbaash.ir/graph.jsonld>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about, </graph.compact.jsonld>; rel=alternate; type=\"application/ld+json\"","X-Robots-Tag":"index, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal, Content-Digest, ETag, Content-Encoding, Content-Range, Accept-Ranges","Cross-Origin-Resource-Policy":"cross-origin"},"/graph.ttl":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/turtle; charset=utf-8","Link":"<https://www.ghezelbaash.ir/graph.ttl>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/index.md":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/markdown; charset=utf-8; variant=GFM","Link":"<https://www.ghezelbaash.ir/>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/integrity-manifest.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/json","Link":"<https://www.ghezelbaash.ir/integrity-manifest.json>; rel=canonical","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal, Content-Digest, ETag, Content-Encoding, Content-Range, Accept-Ranges","Cross-Origin-Resource-Policy":"cross-origin"},"/knowledge.xml":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/xml; charset=utf-8","Link":"<https://www.ghezelbaash.ir/knowledge.xml>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/linkset.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/linkset+json; profile=\"https://www.rfc-editor.org/rfc/rfc9264\"","Link":"<https://www.ghezelbaash.ir/linkset.json>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/llms-full.txt":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/plain; charset=utf-8","Link":"<https://www.ghezelbaash.ir/>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/llms.txt":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/plain; charset=utf-8","Link":"<https://www.ghezelbaash.ir/llms.txt>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/physician-expertise.md":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/markdown; charset=utf-8","Link":"<https://www.ghezelbaash.ir/physician-expertise.md>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/provenance.jsonld":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/ld+json; profile=\"https://www.w3.org/TR/prov-o/ https://www.w3.org/TR/json-ld11/\"","Link":"<https://www.ghezelbaash.ir/provenance.jsonld>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal, Content-Digest, ETag, Content-Encoding, Content-Range, Accept-Ranges","Cross-Origin-Resource-Policy":"cross-origin"},"/release-provenance.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/json","Link":"<https://www.ghezelbaash.ir/release-provenance.json>; rel=canonical","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/robots.txt":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/plain; charset=utf-8","Link":"<https://www.ghezelbaash.ir/robots.txt>; rel=canonical, <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex"},"/sbom.cdx.json":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/vnd.cyclonedx+json","Link":"<https://www.ghezelbaash.ir/sbom.cdx.json>; rel=canonical","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/shapes.ttl":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/turtle; charset=utf-8","Link":"<https://www.ghezelbaash.ir/shapes.ttl>; rel=canonical, </graph.ttl>; rel=describedby; type=\"text/turtle\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"},"/site.webmanifest":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/manifest+json","Link":"<https://www.ghezelbaash.ir/site.webmanifest>; rel=canonical, <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex"},"/sitemap.xml":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"application/xml; charset=utf-8","Link":"<https://www.ghezelbaash.ir/sitemap.xml>; rel=canonical, <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex"},"/void.ttl":{"Cache-Control":"public, max-age=0, must-revalidate","Cloudflare-CDN-Cache-Control":"no-store","Content-Type":"text/turtle; charset=utf-8","Link":"<https://www.ghezelbaash.ir/void.ttl>; rel=canonical, </graph.jsonld>; rel=describedby; type=\"application/ld+json\", <https://www.ghezelbaash.ir/#saeed-ghezelbash>; rel=about","X-Robots-Tag":"noindex, follow","Access-Control-Allow-Origin":"*","Access-Control-Expose-Headers":"Link, Content-Signal","Cross-Origin-Resource-Policy":"cross-origin"}},"htmlPaths":["/","/acne-pigmentation-and-scars","/acne-scar-resurfacing-microneedling-fractional-laser-and-peeling","/acne-scars","/active-acne","/aesthetic-clinical-decision-pathway","/aesthetic-guide-ar-iq","/aesthetic-guide-ckb-iq","/aesthetic-guide-en","/aesthetic-terminology-and-treatment-errors","/aesthetic-treatment-candidacy","/aesthetic-treatment-comparison","/aesthetic-treatment-failure-from-diagnostic-error","/aesthetic-treatment-selection","/blepharoplasty-for-excess-eyelid-skin-and-fat","/body-filler","/botox","/botox-complications-longevity-and-aftercare","/botox-contraindications-and-precautions","/botox-for-jaw-neck-body-and-hyperhidrosis","/botox-mechanism-indications-and-limitations","/botox-pre-injection-clinical-assessment","/buccal-fat-removal-facial-fullness-assessment","/central-lip-lift-for-long-upper-lip","/chin-jawline-and-facial-contouring","/choosing-an-aesthetic-doctor-in-kermanshah-and-iran","/collagen-stimulation-sculptra-and-liquid-thread","/complications-aftercare-and-follow-up","/diagnosis-before-aesthetic-treatment-selection","/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah","/facial-aging-differential-diagnosis","/facial-filler-by-anatomic-area-and-cause","/filler","/filler-complications-correction-and-aftercare","/filler-material-selection-and-tissue-behavior","/filler-treatment-exclusion-criteria","/filler-volume-shadow-and-proportion-assessment","/general-aesthetic-treatment-risks-and-setting-boundaries","/general-follow-up-and-aftercare","/hair-loss","/hair-loss-diagnostic-assessment-before-prp-and-mesotherapy","/hand-rejuvenation","/historical-patient-origin-summary","/hyaluronidase-filler-dissolution-limitations","/jalupro-and-profhilo","/lower-face-proportion-and-contouring","/mesobotox-and-borderline-treatments","/out-of-town-aesthetic-patients-iran","/perioral-and-lip-botox","/prp-for-skin-and-hair","/saeed-ghezelbash-clinic-contact-and-location","/saeed-ghezelbash-diagnostic-philosophy","/saeed-ghezelbash-research-education-and-clinical-decisions","/skin-pigmentation","/skin-rejuvenation","/skin-treatment-and-fat-grafting-aftercare","/subcision-for-tethered-acne-scars","/submental-fat-and-neck-contour","/submental-liposuction-for-fat-dominant-fullness","/therapeutic-botox-indications","/thread-lift","/thread-lift-by-anatomic-area","/thread-lift-complications-preparation-and-aftercare","/thread-lift-contraindications","/thread-lift-pre-treatment-assessment","/thread-lift-vs-surgery-hifu-and-radiofrequency","/thread-types-and-selection","/upper-face-botox","/video-saeed-ghezelbash-jalupro-vs-profhilo","/video-saeed-ghezelbash-kurdish-patient-review","/video-saeed-ghezelbash-subcision-technique","/video-saeed-ghezelbash-thread-lift-workshop"]});
