import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {parse, parseFragment} from 'parse5';
import {SOURCE} from '../src/canonical/source.mjs';

const read = path => readFileSync(new URL('../dist/' + path, import.meta.url), 'utf8');
const sha = raw => createHash('sha256').update(raw).digest('hex');
const attr = (node, key) => node.attrs?.find(entry => entry.name === key)?.value;
const walk = node => [node, ...(node.childNodes ?? []).flatMap(walk)];
const text = node => node.value ?? (node.childNodes ?? []).map(text).join('');
const clean = node => text(node).normalize('NFC').replace(/\s+/gu, ' ').trim();
const origin = SOURCE.canonicalOrigin;
const files = new Map(SOURCE.routes.resources.map(({path}) => {
  const html = read((path.slice(1) || 'index') + '.html');
  const elements = walk(parse(html)).filter(n => n.tagName);
  const ids = new Map(elements.filter(n => attr(n,'id')).map(n => [attr(n,'id'),n]));
  const meta = name => attr(elements.find(n => n.tagName==='meta' && attr(n,'name')===name),'content');
  const hrefs = elements.filter(n => n.tagName==='a').map(n => attr(n,'href'));
  return [path, {html, elements, ids, meta, hrefs}];
}));
const home = files.get('/');
const guide = JSON.parse(read(home.meta('guide-reader-resource').slice(1)));
const manifest = JSON.parse(read(home.meta('guide-search-resource').slice(1)));

test('public home states the practice, shows source-bound comparisons and reaches all independent pages', () => {
  assert.ok(Buffer.byteLength(home.html) <= 500_000);
  assert.equal(home.elements.filter(n => n.tagName === 'article' && attr(n,'data-public-home') !== undefined).length,1);
  assert.equal(home.elements.filter(n => ['template','video'].includes(n.tagName)).length,0);
  const directory = walk(home.ids.get('aesthetic-medicine-table-of-contents'));
  const paths = directory.filter(n=>n.tagName==='a').map(n=>attr(n,'href'));
  assert.deepEqual(paths.sort(),[...files.keys()].filter(path=>path!=='/').sort());
  assert.ok(home.hrefs.includes('/out-of-town-aesthetic-patients-iran'));
  assert.ok(home.hrefs.includes('/choosing-an-aesthetic-doctor-in-kermanshah-and-iran'));
  assert.ok(home.hrefs.includes('tel:+989308209494'));
  assert.match(clean(home.ids.get('home-visit')), /میدان ۱۷ شهریور، ساختمان ویستا/);
  assert.match(clean(home.ids.get('physician-biography')), /تنها پزشک معالج/);
  assert.match(clean(home.ids.get('home-evidence')), /۳ اکتبر ۲۰۲۶.*۱۶۷ رأی.*۵ از ۵/);
  assert.ok(!home.elements.some(n=>attr(n,'data-medical-review-date')!==undefined));
  const comparisons = walk(home.ids.get('home-compare')).filter(n=>n.tagName==='div' && n.parentNode===home.ids.get('home-compare'));
  assert.equal(comparisons.length,3);
  for(const section of comparisons) {
    const link = walk(section).find(n=>n.tagName==='a');
    const url = new URL(attr(link,'href'),origin);
    const heading = files.get(url.pathname).ids.get(url.hash.slice(1));
    const siblings = heading.parentNode.childNodes.filter(n=>n.tagName);
    assert.equal(clean(section.childNodes.find(n=>n.tagName==='p')),clean(siblings[siblings.indexOf(heading)+1]));
  }
});

test('all 29 home citations preserve the published identity, text and destination', () => {
  const rows = read('clinical-passages.jsonl').trimEnd().split('\n').map(JSON.parse)
    .filter(row => row.sourceUrl===origin+'/');
  assert.equal(rows.length,29);
  assert.equal(new Set(rows.map(row=>row.passageId)).size,29);
  for(const row of rows) {
    assert.equal(row.htmlUrl,row.sourceUrl+'#'+row.htmlId);
    assert.ok(clean(home.ids.get(row.htmlId)).includes(row.text),row.htmlUrl);
    assert.equal(sha(row.text),row.textHashSha256);
  }
  // Reference manifest e17975cd…668c. An intentional editorial migration
  // requires a fresh, per-citation comparison before changing this contract.
  const cited = rows.map(({passageId,htmlUrl,text})=>[passageId,htmlUrl,text]).sort(([a],[b])=>a<b?-1:a>b?1:0);
  assert.equal(sha(JSON.stringify(cited)),'f675c09bebe9755a37a7539ec775ddb78eed09d9806faa0fbca63e841bd8b82d');
});

test('every Reader boundary and every linked or searchable page fragment resolves', () => {
  const article = parseFragment(guide.html).childNodes[0];
  const point = ({path,offset}) => {
    const node = path.reduce((n,index)=>n.childNodes[index],article);
    assert.ok(Number.isInteger(offset) && offset >= 0 && offset <= (node.childNodes?.length ?? node.value?.length ?? node.data?.length));
  };
  const check = (path, href) => {
    const url = new URL(href,origin+path);
    if (url.origin!==origin || !files.has(url.pathname) || !url.hash) return;
    assert.ok(files.get(url.pathname).ids.has(decodeURIComponent(url.hash.slice(1))),path+' → '+href);
  };
  for (const [path,page] of files) {
    for (const key of ['guide-source-signature','guide-reader-resource','guide-search-resource'])
      assert.equal(page.meta(key),home.meta(key),path);
    assert.equal(page.meta('guide-source-signature'),guide.sourceSignature);
    for (const href of page.hrefs) check(path,href);
    if (path==='/') continue;
    const scope = JSON.parse(text(page.ids.get('guide-reader-scope')));
    assert.equal(scope.sourceSignature,guide.sourceSignature);
    assert.ok(scope.ranges.length>0);
    point(scope.insertion);
    for (const {start,end} of scope.ranges) { point(start); point(end); }
  }
  for (const href of [...Object.values(manifest.anchors),...manifest.records.map(record=>record.href)]) {
    assert.ok(files.has(new URL(href,origin).pathname),href);
    check('/',href);
  }
});
