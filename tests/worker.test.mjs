// Exercise the deployable module itself. ASSETS and the edge cache are local
// fixtures. These tests never call a remote host or claim to exercise the CDN.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import worker from '../dist/_worker.js';

const origin = 'https://www.ghezelbaash.ir';
const read = path => readFileSync(new URL('../dist' + path, import.meta.url));
const json = path => JSON.parse(read(path));
const hash = (data, format) => createHash('sha256').update(data).digest(format);
const etag = data => '"' + hash(data, 'hex') + '"';
const digest = data => 'sha-256=:' + hash(data, 'base64') + ':';
const lastModified = 'Wed, 21 Oct 2015 07:28:00 GMT';
const manifest = '/integrity-manifest.json';
const videos = Object.entries(json(manifest).files)
  .filter(([, file]) => file.mediaType.startsWith('video/'))
  .sort((a, b) => a[1].bytes - b[1].bytes);
assert.ok(videos.length, 'missing video media');
const video = videos[0][0];
const full = read(video);

function assets(request) {
  const path = new URL(request.url).pathname;
  if (request.method !== 'GET') return new Response(null, { status: 405 });
  // Pages supplies the full body to the range worker, even for a partial read.
  assert.equal(request.headers.get('Accept-Encoding'), 'identity');
  assert.equal(request.headers.has('Range'), false);
  assert.equal(request.headers.has('If-None-Match'), false);
  try {
    return new Response(read(path), { headers: { 'Last-Modified': lastModified } });
  } catch (error) {
    if (error.code === 'ENOENT') return new Response('not found', { status: 404 });
    throw error;
  }
}

function get(path, headers = {}, fetch = assets, method = 'GET') {
  return worker.fetch(new Request(new URL(path, origin), { method, headers }), { ASSETS: { fetch } });
}

async function checkBody(response, expected, status = 200) {
  assert.equal(response.status, status);
  assert.equal(response.headers.get('Content-Length'), String(expected.length));
  assert.equal(response.headers.get('Content-Digest'), digest(expected));
  assert.ok(Buffer.from(await response.arrayBuffer()).equals(expected), 'body mismatch');
}

test('full graph has the verified digest, media type, CORS and canonical URL', async () => {
  const graph = read('/graph.jsonld');
  const res = await get('/graph.jsonld?test=1');
  assert.match(res.headers.get('Content-Type'), /^application\/ld\+json\b/);
  assert.equal(res.headers.get('ETag'), etag(graph));
  assert.equal(res.headers.get('Access-Control-Allow-Origin'), '*');
  assert.match(res.headers.get('Link'), /<https:\/\/www\.ghezelbaash\.ir\/graph\.jsonld>; rel=canonical/);
  assert.match(res.headers.get('Cache-Control'), /must-revalidate/);
  assert.equal(res.headers.get('X-Content-Type-Options'), 'nosniff');
  await checkBody(res, graph);
});

test('manifest computes identity from the bytes returned on each read', async () => {
  const data = read(manifest);
  const res = await get(manifest);
  assert.equal(res.headers.get('ETag'), etag(data));
  await checkBody(res, data);
  const updated = Buffer.concat([data, Buffer.from('\n')]);
  const next = await get(manifest, { 'If-None-Match': etag(data) }, () => new Response(updated));
  assert.equal(next.headers.get('ETag'), etag(updated));
  await checkBody(next, updated);
});

test('all videos return correct partial bytes and a digest for only that range', async () => {
  for (const [path, meta] of videos) {
    const data = read(path);
    const res = await get(path, { Range: 'bytes=2-17', 'If-Range': etag(data) });
    assert.equal(res.headers.get('Accept-Ranges'), 'bytes');
    assert.equal(res.headers.get('Content-Range'), 'bytes 2-17/' + data.length);
    assert.equal(res.headers.get('ETag'), etag(data));
    assert.equal(res.headers.get('Content-Type'), meta.mediaType);
    await checkBody(res, data.subarray(2, 18), 206);
  }
});

test('suffix, open and clipped ranges select the last eight bytes', async () => {
  const end = full.length - 1;
  for (const range of ['-8', (end - 7) + '-', (end - 7) + '-' + (end + 10)]) {
    const res = await get(video, { Range: 'bytes=' + range });
    assert.equal(res.headers.get('Content-Range'), 'bytes ' + (end - 7) + '-' + end + '/' + full.length);
    await checkBody(res, full.subarray(-8), 206);
  }
});

test('unsatisfiable video range has length information and no digest', async () => {
  const res = await get(video, { Range: 'bytes=' + full.length + '-' });
  assert.equal(res.status, 416);
  assert.equal(res.headers.get('Content-Range'), 'bytes */' + full.length);
  assert.equal(res.headers.get('Content-Length'), '0');
  assert.equal(res.headers.has('Content-Digest'), false);
  assert.equal(res.body, null);
});

test('stale If-Range or weak entity tag returns the entire current file', async () => {
  for (const tag of ['"stale"', 'W/' + etag(full)]) {
    const res = await get(video, { Range: 'bytes=0-5', 'If-Range': tag });
    assert.equal(res.headers.has('Content-Range'), false);
    await checkBody(res, full);
  }
});

test('HEAD returns representation length and ETag without a body digest', async () => {
  const res = await get(video, { Range: 'bytes=0-1' }, assets, 'HEAD');
  assert.equal(res.status, 200);
  assert.equal(res.headers.get('Content-Length'), String(full.length));
  assert.equal(res.headers.get('ETag'), etag(full));
  assert.equal(res.headers.has('Content-Digest'), false);
  assert.equal(res.headers.has('Content-Range'), false);
  assert.equal(res.body, null);
});

test('conditional GET preempts Range, If-None-Match takes priority over date', async () => {
  for (const headers of [{ 'If-None-Match': '"older", W/' + etag(full) },
                         { 'If-None-Match': '*' }, { 'If-Modified-Since': lastModified }]) {
    const res = await get(video, { ...headers, Range: 'bytes=1-2' });
    assert.equal(res.status, 304);
    assert.equal(res.headers.get('ETag'), etag(full));
    assert.match(res.headers.get('Cache-Control'), /must-revalidate/);
    for (const name of ['Content-Range', 'Content-Digest', 'Content-Length']) {
      assert.equal(res.headers.has(name), false);
    }
    assert.equal(res.body, null);
  }
  const res = await get(video, { 'If-None-Match': '"older"', 'If-Modified-Since': lastModified });
  await checkBody(res, full);
});

test('mismatched registered bytes fail closed, missing assets stay 404', async () => {
  const wrong = Buffer.from(full);
  wrong[0] ^= 1;
  const res = await get(video, {}, () => new Response(wrong));
  assert.equal(res.status, 502);
  assert.equal(res.headers.get('Cache-Control'), 'no-store');
  const missing = await get(video, {}, () => new Response(null, { status: 404 }));
  assert.equal(missing.status, 404);
  const unknown = await get('/media/videos/absent.webm', {}, () => new Response(null, { status: 404 }));
  assert.equal(unknown.status, 404);
});

test('native HTML 304 recovers missing fields via an unconditional HEAD', async () => {
  const cache = 'public, max-age=0, must-revalidate';
  for (const [encoding, expected] of [['br, gzip', 'W/"abc"'], ['br;q=0, identity', '"abc"']]) {
    const req = new Request(origin + '/', { headers: { 'If-None-Match': expected, Range: 'bytes=1-2' } });
    req.cf = { clientAcceptEncoding: encoding };
    const methods = [];
    const res = await worker.fetch(req, { ASSETS: { fetch(request) {
      methods.push(request.method);
      if (request.method === 'GET') return new Response(null, { status: 304, headers: { Vary: 'Accept-Encoding' } });
      assert.equal(request.headers.has('If-None-Match'), false);
      assert.equal(request.headers.has('Range'), false);
      assert.equal(request.headers.get('Accept-Encoding'), encoding);
      return new Response(null, { headers: { 'Content-Type': 'text/html', 'Cache-Control': cache, ETag: '"abc"' } });
    } } });
    assert.deepEqual(methods, ['GET', 'HEAD']);
    assert.equal(res.status, 304);
    assert.equal(res.body, null);
    assert.equal(res.headers.get('ETag'), expected);
    assert.equal(res.headers.get('Cache-Control'), cache);
    assert.equal(res.headers.get('Vary'), 'Accept-Encoding');
  }
});

test('native complete 304 is preserved, non-HTML probes cannot supply a validator', async () => {
  const headers = { 'If-None-Match': '"abc"' };
  const complete = new Response(null, { status: 304, headers: { ETag: '"abc"', 'Cache-Control': 'no-cache' } });
  const methods = [];
  const native = await get('/', headers, req => { methods.push(req.method); return complete; });
  assert.equal(native.status, 304);
  assert.equal(native.headers.get('ETag'), '"abc"');
  assert.equal(native.headers.get('Cache-Control'), 'no-cache');
  assert.deepEqual(methods, ['GET']);
  const incomplete = new Response(null, { status: 304 });
  const res = await get('/', headers, req => req.method === 'GET' ? incomplete :
    new Response(null, { headers: { 'Content-Type': 'text/plain', ETag: '"wrong"' } }));
  assert.equal(res.status, 304);
  assert.equal(res.headers.has('ETag'), false);
});

test('preview responses stay noindex and production responses permit graph indexing', async () => {
  for (const host of ['doctor-ghezelbaash.pages.dev', 'test.doctor-ghezelbaash.pages.dev']) {
    const res = await get('https://' + host + '/graph.jsonld', {}, assets, 'HEAD');
    assert.equal(res.headers.get('X-Robots-Tag'), 'noindex');
  }
  const res = await get('/graph.jsonld', {}, assets, 'HEAD');
  assert.doesNotMatch(res.headers.get('X-Robots-Tag') ?? '', /\bnoindex\b/);
});

test('cached video is keyed by its digest and cannot bypass preview or range policy', async t => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'caches');
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, 'caches', previous);
    else delete globalThis.caches;
  });
  const entries = new Map();
  const cache = {
    async match(request) { return entries.get(request.url)?.clone(); },
    async put(request, response) {
      assert.equal(new URL(request.url).searchParams.get('sealed-media'), hash(full, 'hex'));
      // Simulate a stored response from before the current header policy.
      response.headers.set('Link', '</obsolete>; rel=canonical');
      response.headers.set('Content-Digest', 'obsolete');
      entries.set(request.url, response);
    },
  };
  Object.defineProperty(globalThis, 'caches', { value: { default: cache }, configurable: true });
  const path = 'https://preview.doctor-ghezelbaash.pages.dev' + video;
  await checkBody(await get(path + '?first'), full);
  assert.equal(entries.size, 1);
  const res = await get(path + '?again', { Range: 'bytes=0-1' }, () => assert.fail('cache miss'));
  assert.equal(res.headers.get('X-Robots-Tag'), 'noindex');
  assert.equal(res.headers.has('Link'), false);
  await checkBody(res, full.subarray(0, 2), 206);
});

// Declarative check only. Native Pages rewrites run outside the Worker.
test('local VideoObject IRIs resolve to graph aliases, with separate playable pages', () => {
  const rules = read('/_redirects').toString().split(/\r?\n/)
    .map(line => line.trim().split(/\s+/));
  const routes = json('/_routes.json');
  const matches = (paths, path) => paths.some(rule =>
    rule.endsWith('*') ? path.startsWith(rule.slice(0, -1)) : path === rule);
  const nodes = json('/graph.jsonld')['@graph'].filter(node =>
    [node['@type']].flat().includes('VideoObject'));
  assert.ok(nodes.length, 'no VideoObject entries');
  for (const node of nodes) {
    const id = new URL(node['@id'], origin);
    if (id.origin !== origin || id.hash) continue;
    const aliases = rules.filter(([path]) => path === id.pathname);
    assert.deepEqual(aliases, [[id.pathname, '/graph.jsonld', '200']], id.href);
    assert.ok(!matches(routes.include, id.pathname) || matches(routes.exclude, id.pathname),
      'Worker shadows native rewrite ' + id.href);
    const page = new URL(node.url, origin);
    const media = new URL(node.contentUrl, origin);
    assert.notEqual(page.pathname, id.pathname);
    if (page.origin === origin) {
      const watch = read(page.pathname + '.html').toString();
      assert.ok(watch.includes(id.href), 'missing video identity on ' + page.href);
    }
    if (media.origin === origin) {
      assert.ok(videos.some(([path]) => path === media.pathname), 'missing video ' + media.href);
    }
  }
});
