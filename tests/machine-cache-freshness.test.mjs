import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const headers=readFileSync(new URL('../dist/_headers',import.meta.url),'utf8');
const groups=new Map(headers.trim().split(/\n\s*\n/).map(block=>{
  const [name,...lines]=block.split('\n');
  return [name,lines.join('\n')];
}));

test('stable public machine representations cannot retain prior graph after the next release',()=>{
  const paths=['/graph.jsonld','/graph.ttl','/entity-facts.csv','/shapes.ttl',
    '/provenance.jsonld','/dcat.ttl','/void.ttl','/croissant.json',
    '/answers.txt','/llms.txt','/sitemap.xml','/knowledge.xml'];
  for(const path of paths){
    const block=groups.get(path);
    assert.ok(block,'Missing cache policy for '+path);
    assert.match(block,/^  Cache-Control: public, max-age=0, must-revalidate$/m,
      path+' must not have a browser TTL');
    assert.match(block,/^  Cloudflare-CDN-Cache-Control: no-store$/m,
      path+' must explicitly bypass stale Cloudflare CDN cache');
  }
});

test('all content-hashed JS/CSS URLs remain immutable for performance',()=>{
  const block=groups.get('/assets/*');
  assert.ok(block,'Missing hashed asset cache rule');
  assert.match(block,/^  Cache-Control: public, max-age=31536000, immutable$/m);
  assert.doesNotMatch(block,/Cloudflare-CDN-Cache-Control:\s*no-store/);
});

test('the intentional full homepage HEAD script cache remains revalidated',()=>{
  const home=groups.get('/')??groups.get('/index.html');
  assert.ok(home,'Missing homepage rules');
  assert.match(home,/Cache-Control: public, max-age=0, must-revalidate/);
});

test('graph identity rewrite URLs must not offer hour-long stale copies',()=>{
  const patterns=[...groups.entries()].filter(([path])=>path.startsWith('/procedure-')||path.startsWith('/service-'));
  // The sealed _headers file may omit aliases to stay below Pages' 100-rule
  // limit. In that case the public rewrite is delivered by graph.jsonld.
  const redirects=readFileSync(new URL('../dist/_redirects',import.meta.url),'utf8');
  assert.match(redirects,/^\/procedure-botulinum-toxin-chronic-migraine \/graph\.jsonld 200$/m);
  assert.match(redirects,/^\/service-botulinum-toxin-chronic-migraine \/graph\.jsonld 200$/m);
  for(const [path,body] of patterns){
    assert.match(body,/Cloudflare-CDN-Cache-Control: no-store/,path);
    assert.match(body,/Cache-Control: public, max-age=0, must-revalidate/,path);
  }
});

test('sealed Pages rewrites resolve physician services, offers, catalog, recognitions and credentials to their exact graph',()=>{
  const dist=new URL('../dist/',import.meta.url);
  const graph=JSON.parse(readFileSync(new URL('graph.jsonld',dist),'utf8'));
  const nodes=new Map(graph['@graph'].map(node=>[node['@id'],node]));
  const origin='https://www.ghezelbaash.ir';
  const physician=nodes.get(origin+'/#saeed-ghezelbash');
  const rewrites=new Map(readFileSync(new URL('_redirects',dist),'utf8').trim().split('\n').map(line=>{
    const [path,target,status]=line.split(' ');
    return [path,{target,status}];
  }));
  const services=graph['@graph'].filter(node=>[].concat(node['@type']).includes('Service'));
  const recognitions=graph['@graph'].filter(node=>node.recognitionRecipient?.['@id']===physician['@id']);
  const groups=[services,physician.makesOffer,[physician.hasOfferCatalog],recognitions,physician.hasCredential];
  for(const group of groups){
    assert.ok(group.length);
    for(const {'@id':id} of group){
      const path=new URL(id).pathname;
      assert.equal(origin+path,id);
      assert.ok(nodes.has(id),id);
      assert.deepEqual(rewrites.get(path),{target:'/graph.jsonld',status:'200'},id);
    }
  }
  assert.ok(!rewrites.has('/procedure-that-does-not-exist'));
  assert.ok(!rewrites.has('/professional-recognition-that-does-not-exist'));
  for(const [path,{target}] of rewrites)if(target==='/graph.jsonld')assert.doesNotMatch(path,/[:*]/);
});
