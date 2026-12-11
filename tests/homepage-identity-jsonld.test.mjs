import test from 'node:test';
import assert from 'node:assert/strict';
import {SOURCE} from '../src/canonical/source.mjs';
import {serializeHomepageIdentityGraph} from '../src/lib/homepage-identity-jsonld.mjs';
import {serializeCanonicalGraph} from '../src/lib/jsonld.mjs';

const base='https://www.ghezelbaash.ir/';
const personId=base+'#saeed-ghezelbash';
const custom=base+'ontology/';
const context=SOURCE.graph['@context'];
const serialize=nodes=>serializeHomepageIdentityGraph({'@context':context,'@graph':nodes});

test('homepage policy has identical content from authored and exported canonical graph',()=>{
  const canonical=serializeCanonicalGraph(SOURCE.graph);
  const a=JSON.parse(serializeHomepageIdentityGraph(SOURCE.graph));
  const b=JSON.parse(serializeHomepageIdentityGraph(JSON.parse(canonical)));
  assert.deepEqual(a,b);
  assert.deepEqual(new Set(a['@graph'].map(node=>node['@id'])),new Set(SOURCE.graph['@graph'].map(node=>node['@id'])));
  assert.equal(serializeCanonicalGraph(SOURCE.graph),canonical);
});

test('coerced node objects, non-HTTP IRIs and script-like free text survive',()=>{
  const freeText='site:kept and </script>';
  const output=serialize([{
    '@id':personId, '@type':'Person', name:freeText,
    isBasedOn:{'@type':'Thesis',name:'Example'}, sameAs:'tel:+98123456789',
  }]);
  assert.doesNotMatch(output,/<\/script>/);
  const [person]=JSON.parse(output)['@graph'];
  assert.equal(person.name,freeText);
  assert.deepEqual(person.isBasedOn,{'@type':'Thesis',name:'Example'});
  assert.deepEqual(person.sameAs,{'@id':'tel:+98123456789'});
});

test('only exact identity predicates protect direct references and unsafe paths remain absolute',()=>{
  const [person]=JSON.parse(serialize([{
    '@id':personId, '@type':'Person', authoredWork:'site:research',
    owner:{'@id':base+'valid-owner'}, 'kg:owner':{'@id':base+'different-owner'},
    mentions:[{'@id':base+'/different.example/a'},{'@id':base+'a/../b'},{'@id':base+'ordinary'}],
    subjectOf:{'@id':base+'related', '@type':'Article', owner:{'@id':base+'nested-owner'}},
  }]))['@graph'];
  assert.deepEqual(person[custom+'authoredWork'],{'@id':base+'research'});
  assert.deepEqual(person.owner,{'@id':base+'valid-owner'});
  assert.deepEqual(person[custom+'owner'],{'@id':'/different-owner'});
  assert.deepEqual(person.mentions,[{'@id':base+'/different.example/a'},{'@id':base+'a/../b'},{'@id':'/ordinary'}]);
  assert.equal(person.subjectOf['@id'],base+'related');
  assert.deepEqual(person.subjectOf.owner,{'@id':'/nested-owner'});
});

test('unexpected source contexts and predicate collisions fail closed',()=>{
  const subject={'@id':personId,'@type':'Person'};
  assert.throws(()=>serialize([{...subject,'@context':{'name':'https://example.org/name'}}]),/Unsupported homepage JSON-LD keyword/);
  assert.throws(()=>serialize([{...subject,name:'one','schema:name':'two'}]),/Colliding homepage JSON-LD property/);
  assert.throws(()=>serializeHomepageIdentityGraph({
    '@context':{...context,site:'https://example.org/'},'@graph':[subject],
  }),/Unexpected source context term: site/);
});
