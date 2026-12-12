// Offline tests against the JavaScript and search data actually linked by the home page.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve, sep } from 'node:path';
import vm from 'node:vm';

const root = resolve(process.env.DIST_DIR || 'dist');
function read(href) {
  const path = resolve(root, '.' + new URL(href, 'https://www.ghezelbaash.ir/').pathname);
  assert.ok(path.startsWith(root + sep), 'resource outside dist');
  return readFileSync(path, 'utf8');
}
const home = read('/index.html');
function attr(tag, key) {
  const value = tag?.match(new RegExp('\\s' + key + '="([^"]*)"'))?.[1];
  assert.ok(value, 'Missing attribute ' + key);
  return value.replaceAll('&quot;', '"').replaceAll('&amp;', '&');
}
const widget = home.match(/<[^>]+\sid="guide-search"[^>]*>/)?.[0];
const script = home.match(/<script\s[^>]*\bid="site-runtime"[^>]*>/)?.[0];
const meta = home.match(/<meta\s[^>]*\bname="guide-search-resource"[^>]*>/)?.[0];
const source = read(attr(script, 'src'));
const { records, identity } = JSON.parse(read(attr(meta, 'content')));
const copy = JSON.parse(attr(widget, 'data-copy'));
const aliases = attr(widget, 'data-entity-aliases').split('|');

// The deployed script declares its pure search functions before the DOM bootstrap.
// Parse the entire file, then execute only those declarations, without a browser.
new vm.Script(source);
const bootstrap = source.search(/^\(\(\)\s*=>\s*\{/m);
assert.ok(bootstrap > 0, 'Unable to isolate reader search functions for the Node adapter');
const { createGuideSearch, guideIdentitySearchResult } = vm.runInNewContext(
  source.slice(0, bootstrap) + '\n({createGuideSearch, guideIdentitySearchResult})', {},
  { timeout: 1500 },
);
const engine = createGuideSearch({ aliases, stopWords: copy.stopWords, synonyms: copy.synonyms });
const index = engine.build(records);
function profile(query, locale) {
  return guideIdentitySearchResult(index, engine.queryInfo(query), identity, locale, engine.normalize);
}

test('Physician aliases, Persian digits and the public ORCID resolve to the local profile', () => {
  for (const query of ['دکتر سعید قزلباش', 'Dr. Saeed Ghezelbash', '۱۶۷۴۳۰', '0009-0001-9346-8475']) {
    const result = profile(query, 'fa-IR');
    assert.ok(result && result.text.includes('قزلباش'), query);
    assert.equal(new URL(result.href, 'https://www.ghezelbaash.ir/').pathname, '/');
  }
  for (const [locale, id] of Object.entries(identity.profiles)) {
    assert.equal(profile('۱۶۷۴۳۰', locale)?.id, id, locale);
  }
});

test('Persian and Arabic variants of a clinical query give the same relevant results', () => {
  const rank = query => {
    const q = engine.queryInfo(query);
    return index.map(item => ({ item, rank: engine.score(item, q) }))
      .filter(row => row.rank < 99).sort((a, b) => a.rank - b.rank);
  };
  const results = rank('بوتاکس');
  assert.ok(results.length && results[0].item.text.includes('بوتاکس'));
  assert.ok(results.slice(0, 10).some(({ item }) => item.href.split('#')[0] === '/botox'));
  assert.deepEqual(rank('بوتاكس').map(x => x.item.href), results.map(x => x.item.href));
  assert.equal(rank('qqzxxnonexistent').length, 0);
});

test('Adding the physician name to a service query keeps the service searchable', () => {
  const q = engine.queryInfo('دکتر سعید قزلباش فیلر');
  assert.ok(q.entity && !q.entityOnly && q.tokens.includes('فیلر'));
  assert.ok(!profile(q.original, 'fa-IR'));
  assert.ok(index.some(item => item.href.split('#')[0] === '/filler' && engine.score(item, q) < 99));
});
