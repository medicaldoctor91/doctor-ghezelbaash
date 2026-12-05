import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import {parse} from 'parse5';

const origin = 'https://www.ghezelbaash.ir';
const normalize = text => text.normalize('NFC').replace(/\s+/gu, ' ').trim();
const attr = (node, key) => node?.attrs?.find(attr => attr.name === key)?.value;
const content = node => node.nodeName === '#text' ? node.value : (node.childNodes ?? []).map(content).join('');
function* descendants(node) {
  yield node;
  for (const child of node.childNodes ?? []) yield* descendants(child);
}
const isContentItem = node => {
  for (let parent = node.parentNode; parent; parent = parent.parentNode) {
    if (parent.tagName === 'nav' || attr(parent, 'class') === 'video-chapters') return false;
  }
  return true;
};
const dist = new URL('../dist/', import.meta.url);

test('authored guide list items and telephone are recoverable from their delivered route', () => {
  const passages = fs.readFileSync(new URL('clinical-passages.jsonl', dist), 'utf8').trim().split('\n').map(JSON.parse);
  for (const [suffix, expected] of [['en', 173], ['ar-iq', 159], ['ckb-iq', 170]]) {
    const route = 'aesthetic-guide-' + suffix;
    const document = [...descendants(parse(fs.readFileSync(new URL(route + '.html', dist), 'utf8')))];
    const article = document.find(node => node.tagName === 'article');
    const language = attr(article, 'lang');
    const authored = [...descendants(article)];
    const items = authored.filter(node => node.tagName === 'li' && isContentItem(node)).map(node => normalize(content(node)));
    assert.equal(items.length, expected, route);
    const ids = new Set(document.map(node => attr(node, 'id')).filter(Boolean));
    const local = passages.filter(row => row.sourceUrl === origin + '/' + route && row.language === language);
    let previous = -1;
    for (const item of items) {
      const index = local.findIndex((row, i) => i > previous && row.text.includes(item) && row.headingPath.length && ids.has(row.htmlId));
      assert.ok(index > previous, route + ' ordered list item: ' + item);
      previous = index;
    }
    const contact = authored.filter(node => (attr(node, 'href') ?? '').startsWith('tel:'));
    assert.ok(contact.length, route);
    for (const link of contact) {
      assert.ok(local.some(row => row.citedUrls.includes(attr(link, 'href')) && row.text.includes(normalize(content(link)))), route + ' telephone');
    }
    console.log(route, items.length, 'list items and', contact.length, 'telephone links');
  }
});
