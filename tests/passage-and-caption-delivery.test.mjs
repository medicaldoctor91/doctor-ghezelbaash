import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import {parse} from 'parse5';

const dist = new URL('../dist/', import.meta.url);
const attr = (node, key) => node.attrs?.find(entry => entry.name === key)?.value;
const text = node => node.nodeName === '#text' ? node.value : (node.childNodes ?? []).map(text).join('');
const normalize = value => value.normalize('NFC').replace(/\s+/gu, ' ').trim();

function* walk(node) {
  yield node;
  for (const child of node.childNodes ?? []) yield* walk(child);
}

test('published passage anchors contain the cited text and timed video passages identify the source cue', () => {
  const localRecords = Map.groupBy(
    fs.readFileSync(new URL('clinical-passages.jsonl', dist), 'utf8').trimEnd().split('\n').map(JSON.parse),
    row => new URL(row.sourceUrl).pathname,
  );
  for (const [path, rows] of localRecords) {
    const file = (path.slice(1) || 'index') + '.html';
    const nodes = [...walk(parse(fs.readFileSync(new URL(file, dist), 'utf8')))];
    const byId = new Map(nodes.map(node => [attr(node, 'id'), node]));
    for (const row of rows) {
      const element = byId.get(row.htmlId);
      assert.ok(element && normalize(text(element)).includes(row.text), row.htmlUrl);
    }
    if (!path.startsWith('/video-saeed-')) continue;
    const sections = nodes.filter(node => ['video-transcript', 'video-chapters'].includes(attr(node, 'class')));
    let count = 0;
    for (const section of sections) {
      const transcript = attr(section, 'class') === 'video-transcript';
      for (const link of walk(section)) {
        if (link.tagName !== 'a') continue;
        const href = new URL(attr(link, 'href'), rows[0].sourceUrl);
        const row = rows.find(row => row.mediaCue?.kind === (transcript ? 'transcript' : 'chapter') &&
          row.citedUrls.includes(href.href) && row.text === normalize(text(link.childNodes.find(node => node.tagName === 'span'))));
        assert.ok(row, href.href);
        assert.equal(row.mediaCue.startSeconds, Number(href.searchParams.get('t')));
        if (transcript) {
          assert.equal(row.mediaCue.endSeconds, Number(attr(link, 'data-transcript-end')));
          assert.equal(row.mediaCue.speaker, attr(link, 'data-speaker') ?? null);
        }
        count++;
      }
    }
    assert.ok(count > 0, path);
    assert.equal(rows.filter(row => row.mediaCue).length, count);
  }
});

test('each focused page with video captions resolves every caption to the exact canonical VTT track', () => {
  const graph = JSON.parse(fs.readFileSync(new URL('graph.jsonld', dist)))['@graph'];
  const tracks = new Map(graph.filter(node => node['@type'] === 'VideoObject').flatMap(node => (node.caption ?? []).map(track => [track['@id'], track])));
  let checked = 0;
  for (const file of fs.readdirSync(dist).filter(file => file.endsWith('.html') && file !== 'index.html')) {
    const html = fs.readFileSync(new URL(file, dist), 'utf8');
    if (!html.includes('.vtt')) continue;
    const nodes = [...walk(parse(html))];
    for (const script of nodes.filter(n => n.tagName === 'script' && attr(n, 'type') === 'application/ld+json')) {
      const page = JSON.parse(text(script))['@graph'] ?? [];
      for (const video of page.filter(n => n['@type'] === 'VideoObject')) {
        for (const canonical of graph.find(n => n['@id'] === video['@id']).caption ?? []) {
          assert.ok(video.caption?.some(ref => ref['@id'] === canonical['@id']), file);
          const track = page.find(n => n['@id'] === canonical['@id']);
          assert.ok(track, canonical['@id']);
          for (const key of ['@type', 'contentUrl', 'encodingFormat', 'inLanguage'])
            assert.equal(track[key], canonical[key], file + ' ' + key);
          assert.ok(nodes.some(node => node.tagName === 'track' &&
            new URL(attr(node, 'src'), video['@id']).href === track.contentUrl && attr(node, 'srclang') === track.inLanguage), file);
          checked++;
        }
      }
    }
  }
  assert.equal(tracks.size, 5);
  assert.equal(checked, 10);
});
