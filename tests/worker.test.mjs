// Exercise the deployable module itself. ASSETS and the edge cache are local
// fixtures. These tests never call a remote host or claim to exercise the CDN.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { gunzipSync, brotliDecompressSync, gzipSync, brotliCompressSync } from 'node:zlib';
import worker, { createMediaRangeWorker } from '../dist/_worker.js';

const origin = 'https://www.ghezelbaash.ir';
const read = path => readFileSync(new URL('../dist' + path, import.meta.url));
const json = path => JSON.parse(read(path));
const hash = (data, format) => createHash('sha256').update(data).digest(format);
const etag = data => '"' + hash(data, 'hex') + '"';
const edgeTag = data => 'W/"' + hash(data, 'hex') + '-edge"';
const nativeTag = (data, coding) => 'W/"' + hash(data, 'hex') + '-' + coding + '"';
const [registry] = JSON.parse('[' + read('/_worker.js').toString().match(/export default createMediaRangeWorker\(([\s\S]*)\);/)[1] + ']');
const encodedTag = (path, coding) => 'W/"' + registry[path].sha256 + '-' + coding + '-' + registry[path].encodings[coding].sha256 + '"';
const transferred = (path, coding) => registry[path].encodings?.[coding] ? read(registry[path].encodings[coding].path) : read(path);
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

const graphs = ['/graph.jsonld', '/graph.compact.jsonld'];

const publicData = [...graphs, '/sitemap.xml', '/answers.txt', '/entity-facts.csv', '/clinical-passages.jsonl',
                    '/enrichment/instruction_examples_fa_market_positioning.jsonl',
                    '/provenance.jsonld', manifest];

test('public data exposes validators/ranges and pins digests only for known exact transfer bytes', async () => {
  for (const path of publicData) {
    const data = read(path);
    for (const coding of ['identity', 'gzip', 'br', 'zstd']) {
      const res = await get(path, { 'Accept-Encoding': coding, Origin: 'https://reader.example' });
      assert.equal(res.headers.get('Access-Control-Allow-Origin'), '*');
      const exposed = res.headers.get('Access-Control-Expose-Headers').toLowerCase().split(/,\s*/);
      for (const field of ['content-digest', 'etag', 'content-encoding', 'content-range', 'accept-ranges']) {
        assert.ok(exposed.includes(field), path + ' hides ' + field);
      }
      assert.match(res.headers.get('Vary'), /\bAccept-Encoding\b/i);
      if (coding === 'identity' || (coding === 'zstd' && /\.(?:csv|jsonl)$/.test(path))) {
        assert.match(res.headers.get('Cache-Control'), /no-transform/);
        assert.equal(res.headers.get('ETag'), etag(data));
        await checkBody(res, data);
      } else {
        assert.equal(res.status, 200);
        const native = !!registry[path].encodings?.[coding];
        if (native) {
          assert.equal(res.headers.get('Content-Encoding'), coding);
          assert.match(res.headers.get('Cache-Control'), /no-transform/);
        } else {
          assert.equal(res.headers.has('Content-Encoding'), false);
          assert.doesNotMatch(res.headers.get('Cache-Control'), /no-transform/);
        }
        assert.equal(res.headers.get('ETag'), native ? encodedTag(path, coding) : edgeTag(data));
        if (native) {
          const bytes = transferred(path, coding);
          await checkBody(res, bytes);
          assert.ok((coding === 'gzip' ? gunzipSync(bytes) : brotliDecompressSync(bytes)).equals(data));
        } else {
          assert.ok(!res.headers.has('Content-Digest') && !res.headers.has('Content-Length'));
          // Automatic edge compression is tested in the real runtime separately.
          assert.ok(Buffer.from(await res.arrayBuffer()).equals(data));
        }
      }
    }
  }
});

function encodedFixture() {
  const path = '/small.csv', data = Buffer.from('id,value\n' + '1,exact scientific fixture\n'.repeat(50));
  const entry = { bytes: data.length, sha256: hash(data, 'hex'), mediaType: 'text/csv', encodings: {} };
  const files = new Map([[path, data]]);
  for (const [coding, bytes] of [['gzip', gzipSync(data, { level: 9 })], ['br', brotliCompressSync(data)]]) {
    const sha = hash(bytes, 'hex'), name = '/assets/encoded/small.csv-' + coding + '.' + sha.slice(0, 12) + '.bin';
    entry.encodings[coding] = { path: name, bytes: bytes.length, sha256: sha, sourceSha256: entry.sha256 };
    files.set(name, bytes);
  }
  const instance = createMediaRangeWorker({ [path]: entry });
  const calls = [];
  const fetch = request => {
    const name = new URL(request.url).pathname;
    calls.push(name);
    assert.equal(request.headers.get('Accept-Encoding'), 'identity');
    assert.equal(request.headers.has('Range'), false);
    return new Response(files.get(name), { headers: {
      'Last-Modified': lastModified, Date: 'Wed, 21 Oct 2015 07:28:01 GMT',
      'Content-Type': 'application/octet-stream', 'X-Robots-Tag': 'noindex',
    } });
  };
  const request = (headers = {}, method = 'GET', load = fetch) => instance.fetch(new Request(origin + path, { method, headers }), { ASSETS: { fetch: load } });
  return { path, data, entry, files, instance, calls, fetch, request };
}

const captureOrigin = 'https://encoding-lab-20261213.ghezelbaash.ir';
const captureRobots = 'noindex, nofollow, noarchive';
const captureHeaders = (value, count = '1') => value === null
  ? { 'x-ghb-ae-state': 'absent', 'x-ghb-ae-count': '0' }
  : { 'x-ghb-ae-state': 'present', 'x-ghb-ae-count': count,
      'x-ghb-ae-value': 'v1:' + Buffer.from(value, 'latin1').toString('base64') };
function captureRequest(path, headers = {}, cf = {}, method = 'GET', host = captureOrigin) {
  const request = new Request(host + path, { method, headers: { 'Accept-Encoding': 'gzip, br', ...headers } });
  request.cf = cf;
  return request;
}

test('exact-host capture restores rejected codings and identity-excluded full responses', async () => {
  const fixture = encodedFixture(), { instance, path, fetch, files, entry } = fixture;
  for (const value of ['*;q=0', 'zstd, identity;q=0']) for (const method of ['GET', 'HEAD']) {
    const response = await instance.fetch(captureRequest(path, captureHeaders(value), {}, method), { ASSETS: { fetch } });
    assert.equal(response.status, 406);
    assert.equal(response.body, null);
    assert.equal(response.headers.get('X-Robots-Tag'), captureRobots);
    assert.equal(response.headers.has('Content-Encoding'), false);
  }
  const response = await instance.fetch(captureRequest(path, {
    ...captureHeaders('gzip, identity;q=0'), Range: 'bytes=2-9'
  }, { clientAcceptEncoding: 'gzip' }), { ASSETS: { fetch } });
  assert.equal(response.headers.get('Content-Encoding'), 'gzip');
  assert.equal(response.headers.has('Content-Range'), false);
  assert.equal(response.headers.get('X-Robots-Tag'), captureRobots);
  await checkBody(response, files.get(entry.encodings.gzip.path));
});

test('capture keeps q preferences and ordered duplicate-coding policy intact', async () => {
  const { instance, path, fetch, files, entry, data } = encodedFixture();
  for (const [value, count, coding] of [
    ['gzip;q=0.75, br;q=0.25', '1', 'gzip'],
    ['gzip;q=0.25, br;q=0.75', '1', 'br'],
    ['gzip;q=0,gzip;q=1', '2', 'gzip'],
    ['gzip;q=1,gzip;q=0', '2', null],
    [',gzip', '2', 'gzip'],
  ]) {
    const response = await instance.fetch(captureRequest(path, captureHeaders(value, count),
      { clientAcceptEncoding: 'gzip, br' }), { ASSETS: { fetch } });
    assert.equal(response.headers.get('Content-Encoding'), coding, value);
    await checkBody(response, coding ? files.get(entry.encodings[coding].path) : data);
  }
});

test('observed absence and empty capture choose verified identity, including HEAD and ranges', async () => {
  const { instance, path, fetch, data } = encodedFixture();
  for (const value of [null, '']) {
    const headers = captureHeaders(value), cf = { clientAcceptEncoding: 'gzip, br' };
    const response = await instance.fetch(captureRequest(path, headers, cf), { ASSETS: { fetch } });
    assert.equal(response.headers.has('Content-Encoding'), false);
    assert.equal(response.headers.get('ETag'), etag(data));
    await checkBody(response, data);
    const head = await instance.fetch(captureRequest(path, headers, cf, 'HEAD'), { ASSETS: { fetch } });
    assert.equal(head.status, 200);
    assert.equal(head.body, null);
    assert.equal(head.headers.get('Content-Length'), String(data.length));
    assert.equal(head.headers.get('ETag'), etag(data));
    const partial = await instance.fetch(captureRequest(path, { ...headers, Range: 'bytes=2-9' }, cf), { ASSETS: { fetch } });
    assert.equal(partial.headers.has('Content-Encoding'), false);
    await checkBody(partial, data.subarray(2, 10), 206);
  }
});

test('invalid capture state, counts and payload retain the existing platform fallback', async () => {
  const { instance, path, fetch, entry, files, data } = encodedFixture();
  const valid = captureHeaders('*;q=0');
  for (const headers of [
    {}, { ...valid, 'x-ghb-ae-state': 'invalid' },
    { ...valid, 'x-ghb-ae-state': 'present, absent' },
    { ...valid, 'x-ghb-ae-count': '0' }, { ...valid, 'x-ghb-ae-count': '01' },
    { ...valid, 'x-ghb-ae-count': '1, 2' }, { ...valid, 'x-ghb-ae-count': '-1' },
    { ...valid, 'x-ghb-ae-count': '1.0' }, { ...valid, 'x-ghb-ae-count': '100000' },
    { 'x-ghb-ae-state': 'absent', 'x-ghb-ae-count': '1' },
    { ...captureHeaders(null), 'x-ghb-ae-value': 'v1:' },
    { ...valid, 'x-ghb-ae-value': 'v1:Zh==' },
    { ...valid, 'x-ghb-ae-value': valid['x-ghb-ae-value'] + ', v1:' },
    { ...valid, 'x-ghb-ae-value': 'not-base64' },
    captureHeaders('a'.repeat(8193)), captureHeaders('\xff'),
  ]) {
    const response = await instance.fetch(captureRequest(path, headers, { clientAcceptEncoding: 'br' }), { ASSETS: { fetch } });
    assert.equal(response.headers.get('Content-Encoding'), 'br', JSON.stringify(headers).slice(0, 100));
    await checkBody(response, files.get(entry.encodings.br.path));
  }
  for (const cf of [{}, { clientAcceptEncoding: null }]) {
    const response = await instance.fetch(captureRequest(path, { ...valid, 'x-ghb-ae-count': '0' }, cf), { ASSETS: { fetch } });
    assert.equal(response.headers.has('Content-Encoding'), false);
    assert.equal(response.headers.get('ETag'), edgeTag(data));
    assert.equal(response.headers.has('Content-Digest'), false);
    assert.ok(Buffer.from(await response.arrayBuffer()).equals(data));
  }
});

test('well-formed capture headers are ignored outside the exact experimental hostname', async () => {
  const { instance, path, fetch, entry, files } = encodedFixture();
  for (const host of [origin, 'https://16362eda.doctor-ghezelbaash.pages.dev',
    'https://encoding-lab-20261213.ghezelbaash.ir.example', 'https://other.ghezelbaash.ir']) {
    const response = await instance.fetch(captureRequest(path, captureHeaders('*;q=0'),
      { clientAcceptEncoding: 'br' }, 'GET', host), { ASSETS: { fetch } });
    assert.equal(response.headers.get('Content-Encoding'), 'br');
    if (host === origin) assert.equal(response.headers.has('X-Robots-Tag'), false);
    await checkBody(response, files.get(entry.encodings.br.path));
  }
});

test('HTML 304 metadata restoration uses exact-host capture and keeps invalid fallback', async () => {
  const instance = createMediaRangeWorker({}, { htmlPaths: ['/'] });
  for (const [headers, host, expectedEncoding, expectedTag] of [
    [captureHeaders(null), captureOrigin, '', '"html"'],
    [captureHeaders(''), captureOrigin, '', '"html"'],
    [captureHeaders('gzip;q=0, br;q=0, identity'), captureOrigin, 'gzip;q=0, br;q=0, identity', '"html"'],
    [captureHeaders('br;q=0.25, gzip;q=0.75'), captureOrigin, 'br;q=0.25, gzip;q=0.75', 'W/"html"'],
    [{ ...captureHeaders(''), 'x-ghb-ae-count': '0' }, captureOrigin, 'gzip', 'W/"html"'],
    [captureHeaders(''), origin, 'gzip', 'W/"html"'],
  ]) {
    const seen = [];
    const response = await instance.fetch(captureRequest('/', { ...headers, 'If-None-Match': '"html"', Range: 'bytes=0-1' },
      { clientAcceptEncoding: 'gzip' }, 'GET', host), { ASSETS: { fetch(request) {
      seen.push(request.method);
      if (request.method === 'GET') return new Response(null, { status: 304 });
      assert.equal(request.headers.get('Accept-Encoding'), expectedEncoding);
      assert.equal(request.headers.has('If-None-Match'), false);
      assert.equal(request.headers.has('Range'), false);
      return new Response(null, { headers: { 'Content-Type': 'text/html', ETag: '"html"', 'Cache-Control': 'public, max-age=0' } });
    } } });
    assert.deepEqual(seen, ['GET', 'HEAD']);
    assert.equal(response.status, 304);
    assert.equal(response.body, null);
    assert.equal(response.headers.get('ETag'), expectedTag);
    assert.equal(response.headers.get('X-Robots-Tag'), host === captureOrigin ? captureRobots : null);
  }
});

test('the whole experimental hostname stays noindex across ASSETS, redirects and failures', async () => {
  const passthrough = createMediaRangeWorker({});
  for (const status of [200, 404, 503]) {
    const response = await passthrough.fetch(captureRequest('/unregistered'), { ASSETS: {
      fetch: () => new Response('fixture', { status, headers: { 'X-Robots-Tag': 'index, follow' } })
    } });
    assert.equal(response.status, status);
    assert.equal(await response.text(), 'fixture');
    assert.equal(response.headers.get('X-Robots-Tag'), captureRobots);
  }
  const redirect = await passthrough.fetch(captureRequest('/redirect'), { ASSETS: {
    fetch: () => Response.redirect(origin + '/', 302)
  } });
  assert.equal(redirect.status, 302);
  assert.equal(redirect.headers.get('Location'), origin + '/');
  assert.equal(redirect.headers.get('X-Robots-Tag'), captureRobots);
  const fail = () => { throw new Error('fixture unavailable'); };
  const error = await passthrough.fetch(captureRequest('/error'), { ASSETS: { fetch: fail } });
  assert.equal(error.status, 500);
  assert.equal(error.headers.get('X-Robots-Tag'), captureRobots);
  assert.equal(error.headers.get('Cache-Control'), 'no-store');
  await assert.rejects(passthrough.fetch(new Request(origin + '/error'), { ASSETS: { fetch: fail } }), /fixture unavailable/);
  const { instance, path } = encodedFixture();
  const invalid = await instance.fetch(captureRequest(path, captureHeaders('')), { ASSETS: { fetch: () => new Response('wrong bytes') } });
  assert.equal(invalid.status, 502);
  assert.equal(invalid.headers.get('X-Robots-Tag'), captureRobots);
});

test('encoded GET and HEAD select verified byte identity before validators, including cache hits', async t => {
  const old = Object.getOwnPropertyDescriptor(globalThis, 'caches'), saved = new Map();
  t.after(() => old ? Object.defineProperty(globalThis, 'caches', old) : delete globalThis.caches);
  Object.defineProperty(globalThis, 'caches', { configurable: true, value: { default: {
    async match(key) { return saved.get(key.url)?.clone(); },
    async put(key, response) {
      assert.equal(response.headers.has('Content-Encoding'), false);
      assert.equal(response.status, 200);
      saved.set(key.url, response);
    },
  } } });
  const fixture = encodedFixture(), { request, data, entry, calls, files } = fixture;
  for (const coding of ['gzip', 'br']) {
    const variant = entry.encodings[coding], bytes = files.get(variant.path), headers = { 'Accept-Encoding': coding };
    const response = await request(headers), tag = response.headers.get('ETag');
    assert.equal(response.headers.get('Content-Type'), 'text/csv');
    assert.equal(response.headers.has('X-Robots-Tag'), false, 'internal helper policy must not mark the canonical source noindex');
    assert.equal(response.headers.get('Content-Encoding'), coding);
    assert.notEqual(tag, nativeTag(data, coding));
    assert.notEqual(tag, etag(data));
    await checkBody(response, bytes);
    const head = await request(headers, 'HEAD');
    for (const name of ['ETag', 'Content-Encoding', 'Content-Length', 'Content-Type', 'Last-Modified']) assert.equal(head.headers.get(name), response.headers.get(name));
    assert.equal(head.body, null);
    assert.equal(head.headers.has('Content-Digest'), false);
    for (const [conditions, status] of [[{ 'If-None-Match': tag }, 304], [{ 'If-Match': tag, 'If-None-Match': '*' }, 412]]) {
      const empty = await request({ ...headers, ...conditions });
      assert.equal(empty.status, status);
      for (const name of ['Content-Encoding', 'Content-Length', 'Content-Digest', 'Content-Range']) assert.equal(empty.headers.has(name), false);
    }
    const ignored = await request({ ...headers, Range: 'bytes=2-9', 'If-Range': tag });
    assert.equal(ignored.status, 200, 'a weak encoded If-Range tag cannot authorize identity offsets');
    await checkBody(ignored, bytes);
    const oldNative = await request({ ...headers, 'If-None-Match': nativeTag(data, coding) });
    assert.equal(oldNative.status, 200, 'native cached bytes need replacement before the new encoded digest is usable');
    await checkBody(oldNative, bytes);
  }
  assert.deepEqual(calls, [entry.encodings.gzip.path, entry.encodings.br.path], 'full encoded reads never fetch/hash the much larger identity file');
  const ranged = await request({ 'Accept-Encoding': 'gzip', Range: 'bytes=2-9', 'If-Range': etag(data) });
  assert.equal(ranged.headers.has('Content-Encoding'), false);
  await checkBody(ranged, data.subarray(2, 10), 206);
  assert.equal(calls.at(-1), fixture.path);
  assert.equal(saved.size, 3, 'identity and both raw encoded variants occupy distinct verified cache keys');
});

test('missing, corrupt or unavailable encoded assets fall back coherently for GET, HEAD and revalidation', async () => {
  for (const coding of ['gzip', 'br']) for (const failure of ['missing', 'corrupt', 'network']) {
    const { request, data, entry, fetch } = encodedFixture();
    const variant = entry.encodings[coding], selected = { 'Accept-Encoding': coding };
    const load = req => {
      if (new URL(req.url).pathname === variant.path) {
        if (failure === 'network') throw new Error('test unavailable');
        return failure === 'missing' ? new Response('absent', { status: 404 }) : new Response(Buffer.alloc(variant.bytes));
      }
      return fetch(req);
    };
    const head = await request(selected, 'HEAD', load), response = await request(selected, 'GET', load);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('ETag'), nativeTag(data, coding));
    assert.equal(response.headers.get('Content-Encoding'), coding);
    for (const name of ['ETag', 'Content-Encoding', 'Content-Length', 'Content-Digest']) assert.equal(head.headers.get(name), response.headers.get(name));
    assert.equal(response.headers.has('Content-Length'), false);
    assert.equal(response.headers.has('Content-Digest'), false);
    // Node does not apply automatic encoding. workerd wire checks prove the
    // fallback actually compresses; these checks prove its metadata selection.
    assert.ok(Buffer.from(await response.arrayBuffer()).equals(data));
    const preparedTag = 'W/"' + entry.sha256 + '-' + coding + '-' + variant.sha256 + '"';
    assert.equal((await request({ ...selected, 'If-None-Match': preparedTag }, 'GET', load)).status, 200);
    assert.equal((await request({ ...selected, 'If-None-Match': nativeTag(data, coding) }, 'GET', load)).status, 304);
    const invalid = await request(selected, 'GET', req => new URL(req.url).pathname === variant.path ? load(req) : new Response('wrong source'));
    assert.equal(invalid.status, 502, 'fallback cannot serve an unverified source');
  }
});

test('stale encoded-source bindings are never fetched; plain ranges avoid encoded reads', async () => {
  const { entry, request, calls, data, path } = encodedFixture();
  entry.encodings.gzip.sourceSha256 = '0'.repeat(64);
  const response = await request({ 'Accept-Encoding': 'gzip' });
  assert.equal(response.headers.get('ETag'), nativeTag(data, 'gzip'));
  assert.deepEqual(calls, [path]);
  calls.length = 0;
  for (const range of ['bytes=2-9', 'bytes=' + data.length + '-']) {
    const result = await request({ 'Accept-Encoding': 'br', Range: range });
    assert.equal(result.status, range === 'bytes=2-9' ? 206 : 416);
    assert.equal(result.headers.has('Content-Encoding'), false);
  }
  assert.deepEqual(calls, [path, path]);
});

const attributionFiles = ['/linkset.json','/knowledge.xml','/editorial-answer-map.json'];
const discoveryFiles = [...attributionFiles,'/graph.ttl','/graph.jsonld','/graph.compact.jsonld','/provenance.jsonld',
  '/llms.txt','/sitemap.xml','/sbom.cdx.json'];

test('each attribution index decodes to the complete source with its own verified transport identity', async () => {
  for (const path of attributionFiles) {
    const source = read(path);
    for (const coding of ['gzip', 'br']) {
      const variant = registry[path].encodings[coding];
      const bytes = read(variant.path);
      const decode = coding === 'br' ? brotliDecompressSync : gunzipSync;
      assert.equal(variant.sourceSha256, hash(source, 'hex'), path);
      assert.ok(decode(bytes).equals(source), path);
      assert.ok(bytes.length < source.length, path);
      const headers = { 'Accept-Encoding': coding };
      for (const method of ['GET', 'HEAD']) {
        const r = await get(path, headers, assets, method);
        assert.equal(r.status, 200);
        assert.equal(r.headers.get('ETag'), encodedTag(path, coding));
        assert.equal(r.headers.get('Content-Length'), String(bytes.length));
        assert.equal(r.headers.get('Content-Digest'), method === 'HEAD' ? null : digest(bytes));
        if (method === 'HEAD') assert.equal(r.body, null);
        else assert.ok(Buffer.from(await r.arrayBuffer()).equals(bytes));
      }
      // The old dynamically encoded representation has a different ETag.
      const miss = await get(path, { ...headers, 'If-None-Match': nativeTag(source, coding) });
      await checkBody(miss, bytes);
    }
  }
});

test('precompiled graph, discovery, CSV and NDJSON compression respects coding preferences and never encodes identity ranges', async () => {
  for (const path of [...discoveryFiles, '/entity-facts.csv', '/clinical-passages.jsonl', '/enrichment/instruction_examples_fa_market_positioning.jsonl']) {
    const data = read(path);
    for (const [preference, coding] of [
      ['gzip', 'gzip'], ['br', 'br'], ['gzip;q=0.8, br;q=0.2', 'gzip'],
      ['gzip;q=0, br;q=0.4', 'br'], ['gzip;q=0, br;q=0, *;q=0.5', null],
      ['*;q=0, gzip;q=0.3', 'gzip'], ['identity', null],
    ]) {
      const response = await get(path, { 'Accept-Encoding': preference });
      assert.equal(response.status, 200);
      assert.equal(response.headers.get('Content-Encoding'), coding);
      assert.ok(Buffer.from(await response.arrayBuffer()).equals(transferred(path, coding)));
      const head = await get(path, { 'Accept-Encoding': preference }, assets, 'HEAD');
      assert.equal(head.headers.get('Content-Encoding'), coding);
      assert.equal(head.body, null);
    }
    for (const coding of ['gzip', 'br']) {
      const h = { 'Accept-Encoding': coding };
      const partial = await get(path, { ...h, Range: 'bytes=3-39', 'If-Range': etag(data) });
      assert.equal(partial.headers.has('Content-Encoding'), false);
      await checkBody(partial, data.subarray(3, 40), 206);
      const unsatisfied = await get(path, { ...h, Range: 'bytes=' + data.length + '-' });
      assert.equal(unsatisfied.status, 416);
      assert.equal(unsatisfied.headers.has('Content-Encoding'), false);
      const fresh = await get(path, { ...h, 'If-None-Match': encodedTag(path, coding) });
      assert.equal(fresh.status, 304);
      assert.equal(fresh.headers.has('Content-Encoding'), false);
      assert.equal(fresh.body, null);
      assert.equal(fresh.headers.has('Content-Digest'), false);
      const failed = await get(path, { ...h, 'If-Match': '"wrong"', 'If-None-Match': encodedTag(path, coding) });
      assert.equal(failed.status, 412);
      assert.equal(failed.headers.has('Content-Encoding'), false);
      assert.equal(failed.body, null);
      const noIdentity = await get(path, { ...h, 'Accept-Encoding': coding + ', identity;q=0', Range: 'bytes=3-39' });
      assert.equal(noIdentity.status, 200);
      assert.equal(noIdentity.headers.get('Content-Encoding'), coding);
      assert.equal(noIdentity.headers.has('Content-Range'), false);
      assert.ok(Buffer.from(await noIdentity.arrayBuffer()).equals(transferred(path, coding)));
      for (const old of [edgeTag(data), nativeTag(data, coding), encodedTag(path, coding === 'gzip' ? 'br' : 'gzip')]) {
        const replacement = await get(path, { ...h, 'If-None-Match': old });
        assert.equal(replacement.status, 200, 'a different coding must not merge metadata into cached bytes');
        assert.equal(replacement.headers.get('ETag'), encodedTag(path, coding));
        assert.equal(replacement.headers.get('Content-Encoding'), coding);
        assert.ok(Buffer.from(await replacement.arrayBuffer()).equals(transferred(path, coding)));
      }
      const dated = await get(path, { ...h, 'If-Modified-Since': lastModified });
      assert.equal(dated.status, 304);
      assert.equal(dated.headers.has('Content-Encoding'), false);
    }
    // Real Pages ingress can discard q=0 exclusions and report no original.
    // Preserve the previous edge fallback; never force br from a rewritten
    // header when it might have been a zstd-only or empty client request.
    for (const cf of [{ clientAcceptEncoding: null }, {}]) {
      const request = new Request(origin + path, { headers: { 'Accept-Encoding': 'gzip, br' } });
      request.cf = cf;
      const ambiguous = await worker.fetch(request, { ASSETS: { fetch: assets } });
      assert.equal(ambiguous.headers.has('Content-Encoding'), false);
      assert.equal(ambiguous.headers.get('ETag'), edgeTag(data));
      assert.ok(Buffer.from(await ambiguous.arrayBuffer()).equals(data));
    }
  }
});

test('CSV and NDJSON reject unavailable codings when identity is excluded', async () => {
  for (const path of ['/entity-facts.csv', '/clinical-passages.jsonl', '/enrichment/instruction_examples_fa_market_positioning.jsonl']) {
    const data = read(path);
    // These media types need native gzip/br: the Pages edge does not encode
    // them automatically. Accepting zstd does not make that variant available.
    for (const preference of ['zstd, identity;q=0', 'deflate, identity;q=0', 'gzip;q=0, br;q=0, *;q=1, identity;q=0']) {
      for (const method of ['GET', 'HEAD']) for (const range of [null, 'bytes=3-39']) {
        const headers = { 'Accept-Encoding': preference };
        if (range) headers.Range = range;
        const response = await get(path, headers, assets, method);
        assert.equal(response.status, 406, path + ' with ' + preference + ' must not send excluded identity bytes');
        assert.equal(response.body, null);
        assert.equal(response.headers.has('Content-Encoding'), false);
        assert.equal(response.headers.has('Content-Range'), false);
        assert.equal(response.headers.has('Content-Digest'), false);
        assert.equal(response.headers.get('Cache-Control'), 'no-store');
      }
    }
    for (const preference of ['zstd', 'gzip;q=0, br;q=0, *;q=1']) {
      const response = await get(path, { 'Accept-Encoding': preference });
      assert.equal(response.headers.get('ETag'), etag(data));
      assert.equal(response.headers.has('Content-Encoding'), false);
      assert.match(response.headers.get('Cache-Control'), /no-transform/);
      await checkBody(response, data);
      const partial = await get(path, { 'Accept-Encoding': preference, Range: 'bytes=3-39' });
      await checkBody(partial, data.subarray(3, 40), 206);
    }
  }
});

test('CORS preflight permits only conditional GET and HEAD on explicitly public registered resources', async () => {
  const [registry, policy] = JSON.parse('[' + read('/_worker.js').toString().match(/export default createMediaRangeWorker\(([\s\S]*)\);/)[1] + ']');
  const paths = Object.keys(registry).filter(path => policy.pathHeaders?.[path]?.['Access-Control-Allow-Origin'] === '*');
  assert.ok(paths.includes(manifest) && paths.includes('/answers.txt'));
  const noOriginFetch = () => assert.fail('a valid preflight must not fetch or hash the asset');
  for (const path of paths) for (const method of ['GET', 'HEAD']) {
    const res = await get(path, {
      Origin: 'https://reader.example',
      'Access-Control-Request-Method': method,
      'Access-Control-Request-Headers': 'If-None-Match, IF-MATCH, if-modified-since, If-Unmodified-Since, If-Range, Range',
    }, noOriginFetch, 'OPTIONS');
    assert.equal(res.status, 204, path);
    assert.equal(res.body, null);
    assert.equal(res.headers.get('Access-Control-Allow-Origin'), '*');
    assert.equal(res.headers.get('Access-Control-Allow-Methods'), 'GET, HEAD');
    assert.equal(res.headers.get('Access-Control-Allow-Headers'), 'if-none-match, if-match, if-modified-since, if-unmodified-since, if-range, range');
    assert.equal(res.headers.get('Access-Control-Max-Age'), '600');
    assert.equal(res.headers.has('Access-Control-Allow-Credentials'), false);
    assert.equal(res.headers.get('Cache-Control'), 'no-store');
    for (const field of ['Origin', 'Access-Control-Request-Method', 'Access-Control-Request-Headers']) assert.ok(res.headers.get('Vary').includes(field));
  }
  for (const [method, fields, status] of [['POST', 'if-match', 405], ['DELETE', '', 405], ['GET', 'authorization', 403], ['HEAD', 'if-none-match, x-private', 403], ['GET', 'if-match,,range', 403]]) {
    const res = await get(manifest, { Origin: 'https://reader.example', 'Access-Control-Request-Method': method, 'Access-Control-Request-Headers': fields }, noOriginFetch, 'OPTIONS');
    assert.equal(res.status, status);
    assert.equal(res.headers.has('Access-Control-Allow-Methods'), false);
    assert.equal(res.headers.has('Access-Control-Allow-Headers'), false);
    assert.equal(res.headers.has('Access-Control-Allow-Credentials'), false);
  }
  let forwarded = 0;
  const pass = () => { forwarded++; return new Response(null, { status: 405 }); };
  for (const path of ['/', '/botox', video, '/not-a-registered-resource']) {
    assert.equal((await get(path, { Origin: 'https://reader.example', 'Access-Control-Request-Method': 'GET', 'Access-Control-Request-Headers': 'if-none-match' }, pass, 'OPTIONS')).status, 405);
  }
  assert.equal((await get(manifest, {}, pass, 'OPTIONS')).status, 405);
  assert.equal(forwarded, 5);
  const preview = await worker.fetch(new Request('https://test.doctor-ghezelbaash.pages.dev' + manifest, { method: 'OPTIONS', headers: { Origin: 'null', 'Access-Control-Request-Method': 'GET' } }), { ASSETS: { fetch: noOriginFetch } });
  assert.equal(preview.status, 204);
  assert.equal(preview.headers.get('X-Robots-Tag'), 'noindex');
});

test('coding negotiation uses the original client preference and keeps strong validation byte-specific', async () => {
  const data = read(manifest);
  const strong = etag(data), weak = edgeTag(data);
  const request = (clientAcceptEncoding, headers = {}, method = 'GET') => {
    const req = new Request(origin + manifest, { method, headers: { 'Accept-Encoding': 'br, gzip', ...headers } });
    req.cf = { clientAcceptEncoding };
    return worker.fetch(req, { ASSETS: { fetch: assets } });
  };
  for (const pref of ['', 'identity', 'gzip;q=0, br;q=0, zstd;q=0, *;q=1', '*;q=0, identity;q=1']) {
    await checkBody(await request(pref), data);
  }
  for (const pref of ['br', 'GZIP', 'zstd', '*;q=0.5', 'gzip;q=0, br;q=0.1']) {
    const res = await request(pref, { 'Accept-Encoding': 'identity' }, 'HEAD');
    assert.equal(res.headers.get('ETag'), weak);
    assert.ok(!res.headers.has('Content-Length') && !res.headers.has('Content-Digest'));
  }
  for (const [headers, status] of [
    [{ 'If-Match': weak }, 412], [{ 'If-Match': strong }, 412],
    [{ 'If-None-Match': weak.slice(2) }, 304], [{ 'If-None-Match': weak }, 304],
    [{ 'If-None-Match': weak, Range: 'bytes=1-150', 'If-Range': strong }, 304],
    [{ 'If-Match': strong, Range: 'bytes=1-150' }, 412],
    [{ Range: 'bytes=' + data.length + '-' }, 416],
  ]) {
    const res = await request('br', headers);
    assert.equal(res.status, status);
    assert.equal(res.body, null);
    assert.equal(res.headers.has('Content-Digest'), false);
    if (status === 304) assert.equal(res.headers.get('ETag'), weak);
    assert.match(res.headers.get('Vary'), /\bAccept-Encoding\b/i);
  }
  const range = { Range: 'bytes=1-150' };
  for (const coding of ['gzip', 'br', 'zstd']) {
    const partial = await request(coding, { ...range, 'If-Range': strong });
    assert.match(partial.headers.get('Cache-Control'), /no-transform/);
    assert.equal(partial.headers.get('ETag'), strong);
    await checkBody(partial, data.subarray(1, 151), 206);
  }
  // Force a refresh of old coded responses with a legacy identity validator.
  for (const res of [await request('br', { 'If-None-Match': strong }),
                     await request('gzip', { 'If-None-Match': 'W/' + strong }),
                     await request('gzip', { ...range, 'If-Range': weak }),
                     await request('br', { ...range, 'If-Range': '"stale"' }),
                     await request('gzip, identity;q=0', range), await request('br', { 'If-Match': '*' })]) {
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('ETag'), weak);
    assert.ok(!res.headers.has('Content-Digest') && !res.headers.has('Content-Range'));
    assert.ok(Buffer.from(await res.arrayBuffer()).equals(data));
  }
  assert.equal((await request('*;q=0')).status, 406);
  const dated = await get(manifest, { 'Accept-Encoding': 'gzip', ...range, 'If-Range': lastModified }, req => {
    const res = assets(req);
    res.headers.set('Date', 'Wed, 21 Oct 2015 07:28:01 GMT');
    return res;
  });
  assert.equal(dated.status, 200, 'a date alone cannot identify an encoded byte stream');
  assert.equal(dated.headers.get('ETag'), weak);
  assert.ok(Buffer.from(await dated.arrayBuffer()).equals(data));
});

test('a conditional range cannot return an identity tag excluded by If-None-Match', async () => {
  // Cover sealed assets and the manifest, whose digest is computed on each read.
  for (const path of publicData) {
    const data = read(path), strong = etag(data), encoded = registry[path].encodings?.gzip, edge = encoded ? encodedTag(path, 'gzip') : edgeTag(data);
    const range = { 'Accept-Encoding': 'gzip', Range: 'bytes=1-80' };
    for (const headers of [
      { 'If-None-Match': strong },
      { 'If-None-Match': '"a,b", W/' + strong, 'If-Range': strong, 'If-Modified-Since': lastModified },
      { 'If-None-Match': 'W/' + strong, Range: 'bytes=' + data.length + '-' },
    ]) {
      const res = await get(path, { ...range, ...headers });
      assert.equal(res.status, 200);
      assert.equal(res.headers.get('ETag'), edge);
      assert.ok(!res.headers.has('Content-Range'));
      assert.equal(res.headers.has('Content-Digest'), Boolean(encoded));
      assert.ok(Buffer.from(await res.arrayBuffer()).equals(transferred(path, 'gzip')));
    }
    const both = { ...range, 'If-None-Match': strong + ', "a,b", ' + edge };
    const fresh = await get(path, both);
    assert.equal(fresh.status, 304);
    assert.equal(fresh.headers.get('ETag'), edge);
    assert.equal((await get(path, { ...both, 'If-Match': strong })).status, 412);
    assert.equal((await get(path, { ...both, 'Accept-Encoding': 'identity' })).status, 304);
    const other = await get(path, { ...range, 'If-None-Match': '"a,b"', 'If-Range': strong });
    await checkBody(other, data.subarray(1, 81), 206);
  }
});

test('a single verified cache entry serves both codings without leaking identity headers', async t => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'caches');
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, 'caches', previous);
    else delete globalThis.caches;
  });
  const path = '/answers.txt', data = read(path);
  let saved, key, slices = 0;
  const cache = {
    async match(request) {
      assert.equal(request.headers.get('Accept-Encoding'), 'identity');
      if (saved) assert.equal(request.url, key);
      if (saved && request.headers.has('Range')) {
        assert.equal(request.headers.get('Range'), 'bytes=1-80');
        slices++;
        const headers = new Headers(saved.headers);
        headers.set('Content-Length', '80');
        headers.set('Content-Range', 'bytes 1-80/' + data.length);
        return new Response(data.subarray(1, 81), { status: 206, headers });
      }
      return saved?.clone();
    },
    async put(request, response) {
      assert.equal(request.headers.get('Accept-Encoding'), 'identity');
      assert.match(response.headers.get('Cache-Control'), /no-transform/);
      key = request.url;
      saved = response;
      saved.headers.set('Content-Digest', 'legacy');
    },
  };
  Object.defineProperty(globalThis, 'caches', { value: { default: cache }, configurable: true });
  const miss = () => assert.fail('cache miss');
  await checkBody(await get(path, { 'Accept-Encoding': 'identity' }), data);
  const compressed = await get(path, { 'Accept-Encoding': 'gzip' }, miss);
  assert.equal(compressed.headers.get('ETag'), edgeTag(data));
  assert.ok(!compressed.headers.has('Content-Digest'));
  assert.ok(Buffer.from(await compressed.arrayBuffer()).equals(data));
  await checkBody(await get(path, { 'Accept-Encoding': 'br', Range: 'bytes=1-80' }, miss), data.subarray(1, 81), 206);
  const retry = await get(path, {
    'Accept-Encoding': 'br', Range: 'bytes=1-80', 'If-None-Match': 'W/' + etag(data),
  }, miss);
  assert.equal(retry.status, 200);
  assert.equal(retry.headers.get('ETag'), edgeTag(data));
  assert.ok(!retry.headers.has('Content-Range') && !retry.headers.has('Content-Digest'));
  assert.ok(Buffer.from(await retry.arrayBuffer()).equals(data));
  assert.equal(slices, 1, 'only the unconditional request may ask the cache for a slice');
  await checkBody(await get(path, { 'Accept-Encoding': 'identity' }, miss), data);
  saved.headers.set('Content-Encoding', 'gzip');
  let refetched = 0;
  await checkBody(await get(path, {}, req => { refetched++; return assets(req); }), data);
  assert.equal(refetched, 1, 'reject encoded cache entries before reapplying a strong identity tag');
});

test('inconsistent cache validators and lengths cannot inherit a sealed digest or leak a slice', async t => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'caches');
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, 'caches', previous);
    else delete globalThis.caches;
  });
  const path = '/answers.txt', data = read(path), tag = etag(data);
  const range = 'bytes 0-1/' + data.length;
  const stale = Buffer.alloc(data.length);
  for (const [bytes, validator, contentRange, status, request] of [
    [stale, '"obsolete"', null, 200, {}],
    [data.subarray(0, 3), tag, null, 200, {}],
    [data, tag, range, 200, { 'Accept-Encoding': 'br', 'If-None-Match': tag, Range: 'bytes=0-1' }],
    [stale.subarray(0, 2), '"obsolete"', range, 206, { Range: 'bytes=0-1' }],
  ]) {
    const headers = new Headers({ 'Content-Length': String(bytes.length), ETag: validator });
    if (contentRange) headers.set('Content-Range', contentRange);
    let fetched = 0;
    const cache = {
      async match() { return new Response(bytes, { status, headers }); },
      async put(key, asset) {
        assert.equal(asset.status, 200);
        assert.equal(asset.headers.get('ETag'), tag);
        assert.ok(Buffer.from(await asset.arrayBuffer()).equals(data));
      },
    };
    Object.defineProperty(globalThis, 'caches', { value: { default: cache }, configurable: true });
    const res = await get(path, request, req => { fetched++; return assets(req); });
    assert.equal(fetched, 1);
    assert.equal(res.status, status);
    assert.equal(res.headers.get('Content-Range'), status === 206 ? range : null);
    if (request['Accept-Encoding']) {
      assert.equal(res.headers.get('ETag'), edgeTag(data));
      assert.equal(res.headers.get('Content-Digest'), null);
      assert.ok(Buffer.from(await res.arrayBuffer()).equals(data));
    } else {
      await checkBody(res, status === 206 ? data.subarray(0, 2) : data, status);
    }
  }
});

test('graph serializations share one canonical URL and link to each other with distinct validators', async () => {
  for (const path of graphs) {
    const graph = read(path);
    const other = graphs.find(item => item !== path);
    // The alternate represents the same facts, but its bytes cannot validate this response.
    const res = await get(path + '?test=1', { 'If-None-Match': etag(read(other)) });
    assert.match(res.headers.get('Content-Type'), /^application\/ld\+json\b/);
    assert.equal(res.headers.get('ETag'), etag(graph));
    assert.equal(res.headers.get('Access-Control-Allow-Origin'), '*');
    const exposed = res.headers.get('Access-Control-Expose-Headers').toLowerCase().split(/,\s*/);
    for (const field of ['link', 'content-digest', 'etag']) assert.ok(exposed.includes(field));
    const links = res.headers.get('Link').split(/,\s*(?=<)/);
    assert.deepEqual(links.filter(item => item.includes('rel=canonical')),
      ['<' + origin + '/graph.jsonld>; rel=canonical']);
    assert.ok(links.includes('<' + other + '>; rel=alternate; type="application/ld+json"'));
    assert.match(res.headers.get('Cache-Control'), /must-revalidate/);
    assert.equal(res.headers.get('X-Content-Type-Options'), 'nosniff');
    await checkBody(res, graph);
    const unchanged = await get(path, { 'If-None-Match': etag(graph) });
    assert.equal(unchanged.status, 304);
    assert.equal(unchanged.headers.has('Content-Digest'), false);
    assert.equal(unchanged.headers.get('Link'), res.headers.get('Link'));
  }
});

test('compact graph partial responses have their own digest and reject a substituted full edition', async () => {
  const path = '/graph.compact.jsonld';
  const graph = read(path);
  const slice = await get(path, { Range: 'bytes=0-31', 'If-Range': etag(graph) });
  assert.equal(slice.headers.get('Content-Range'), 'bytes 0-31/' + graph.length);
  await checkBody(slice, graph.subarray(0, 32), 206);
  const wrong = await get(path, {}, () => new Response(read('/graph.jsonld')));
  assert.equal(wrong.status, 502);
  assert.equal(wrong.headers.get('Cache-Control'), 'no-store');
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

test('enrichment byte-validator exposure adds no credentials, write methods or unrelated policy changes', async () => {
  const path = '/enrichment/instruction_examples_fa_market_positioning.jsonl';
  const full = await get(path, { Origin: 'https://reader.example', 'Accept-Encoding': 'gzip' });
  assert.equal(full.headers.get('Access-Control-Allow-Origin'), '*');
  assert.equal(full.headers.has('Access-Control-Allow-Credentials'), false);
  assert.equal(full.headers.has('Access-Control-Allow-Methods'), false);
  const denied = await get(path, { Origin: 'https://reader.example', 'Access-Control-Request-Method': 'GET', 'Access-Control-Request-Headers': 'authorization' }, assets, 'OPTIONS');
  assert.equal(denied.status, 403);
  assert.equal(denied.headers.has('Access-Control-Allow-Headers'), false);
  assert.equal(denied.headers.has('Access-Control-Allow-Credentials'), false);
  const control = await get('/entity-facts.csv-metadata.json', { Origin: 'https://reader.example' });
  assert.equal(control.headers.get('Access-Control-Expose-Headers'), 'Link, Content-Signal');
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
  for (const path of graphs) {
    for (const host of ['doctor-ghezelbaash.pages.dev', 'test.doctor-ghezelbaash.pages.dev']) {
      const res = await get('https://' + host + path, {}, assets, 'HEAD');
      assert.equal(res.status, 200);
      assert.equal(res.headers.get('X-Robots-Tag'), 'noindex');
    }
    const res = await get(path, {}, assets, 'HEAD');
    assert.equal(res.status, 200);
    assert.doesNotMatch(res.headers.get('X-Robots-Tag') ?? '', /\bnoindex\b/);
    assert.equal(res.headers.get('Content-Length'), String(read(path).length));
    assert.equal(res.headers.has('Content-Digest'), false);
  }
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

test('only documented former sections move, with a same-origin query before the fragment', async () => {
  const map = JSON.parse(read('/_worker.js').toString().match(/const formerSections\s*=\s*(\{[\s\S]*?\});/)[1]);
  const noFetch = () => assert.fail('former section should not depend on ASSETS redirect handling');
  const fallback = () => new Response(null, {status: 404});
  const preview = 'https://review.doctor-ghezelbaash.pages.dev';
  const query = '?from=legacy&x=%23%2F%2Fexample.org&x=&v=a%20b';
  assert.ok(Object.keys(map).length);
  for (const [path, target] of Object.entries(map)) {
    const fragment = '#' + path.slice(1);
    for (const host of [origin, preview]) {
      for (const method of ['GET', 'HEAD']) {
        for (const search of ['', query]) {
          const res = await get(host + path + search, {}, noFetch, method);
          assert.equal(res.status, 301, path);
          assert.equal(res.headers.get('Location'), target + search + fragment);
          assert.equal(res.headers.get('Access-Control-Allow-Origin'), '*', path);
          assert.equal(res.headers.get('Access-Control-Allow-Credentials'), null, path);
          assert.equal(res.headers.get('Access-Control-Allow-Methods'), null, path);
          assert.equal(new URL(res.headers.get('Location'), host).origin, host);
          assert.equal(res.headers.get('X-Robots-Tag'), host === preview ? 'noindex' : null);
          assert.equal(res.headers.get('Content-Digest'), null);
          assert.equal(res.body, null);
        }
      }
    }
    for (const method of ['OPTIONS', 'POST']) {
      for (const headers of [{}, {Origin: 'https://reader.example'}]) {
        const response = await get(path, headers, fallback, method);
        assert.equal(response.status, 404);
        assert.equal(response.headers.get('Location'), null);
        assert.equal(response.headers.get('Access-Control-Allow-Origin'), null);
      }
    }
    for (const other of [path + '/', path + '-typo']) {
      assert.equal((await get(other, {}, fallback)).status, 404);
    }
  }
  for (const key of ['/saeed-ghezelbash', '/submental-unknown', '/constructor', '/toString']) {
    const res = await get(key, {}, fallback);
    assert.equal(res.status, 404);
    assert.equal(res.headers.get('Location'), null);
  }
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

test('If-Range requires an exact, strong date and accepts all three HTTP date formats', async () => {
  const range = { Range: 'bytes=0-15' };
  const later = 'Wed, 21 Oct 2015 07:28:01 GMT';
  const dated = request => {
    const response = assets(request);
    response.headers.set('Date', later);
    return response;
  };
  for (const date of [lastModified, 'Wednesday, 21-Oct-15 07:28:00 GMT', 'Wed Oct 21 07:28:00 2015']) {
    await checkBody(await get(video, { ...range, 'If-Range': date }, dated), full.subarray(0, 16), 206);
  }
  for (const date of [later, 'Wed, 21 Oct 2015 07:27:59 GMT', '2032', '"2032"']) {
    await checkBody(await get(video, { ...range, 'If-Range': date }, dated), full);
  }
  // No Date to establish the strength of the Last-Modified validator.
  await checkBody(await get(video, { ...range, 'If-Range': lastModified }), full);
  await checkBody(await get(video, { 'If-Modified-Since': '2032' }), full);
});

test('preconditions precede range and cache validation; If-Match requires strong tags', async () => {
  const earlier = 'Wed, 21 Oct 2015 07:27:59 GMT';
  const range = { Range: 'bytes=0-15' };
  for (const headers of [{ 'If-Match': '"stale"' }, { 'If-Match': 'W/' + etag(full) },
                         { 'If-Unmodified-Since': earlier }]) {
    const res = await get(video, { ...headers, ...range, 'If-None-Match': '*' });
    assert.equal(res.status, 412);
    assert.equal(res.body, null);
    for (const name of ['Content-Digest', 'Content-Range', 'Content-Length']) {
      assert.equal(res.headers.has(name), false);
    }
  }
  for (const tag of ['*', '"older", ' + etag(full)]) {
    const res = await get(video, { ...range, 'If-Match': tag, 'If-Unmodified-Since': earlier });
    await checkBody(res, full.subarray(0, 16), 206);
  }
});

test('a range-aware cache serves only the requested slice and stores only verified full bytes', async t => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'caches');
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, 'caches', previous);
    else delete globalThis.caches;
  });
  const path = videos.at(-1)[0];
  const data = read(path);
  let key, stored, ranges = [], upstream = 0;
  const cache = {
    async match(request) {
      if (!stored) return;
      assert.equal(request.url, key);
      const range = request.headers.get('Range');
      ranges.push(range);
      if (!range) return stored.clone();
      const [, a, b] = /^bytes=(\d+)-(\d+)$/.exec(range);
      const headers = new Headers(stored.headers);
      headers.set('Content-Range', 'bytes ' + a + '-' + b + '/' + data.length);
      headers.set('Content-Length', String(Number(b) - Number(a) + 1));
      headers.set('Content-Digest', digest(data));
      return new Response(data.subarray(Number(a), Number(b) + 1), { status: 206, headers });
    },
    async put(request, response) {
      assert.equal(request.headers.has('Range'), false);
      assert.equal(response.status, 200);
      assert.equal(response.headers.get('Content-Length'), String(data.length));
      key = request.url;
      stored = response;
    },
  };
  Object.defineProperty(globalThis, 'caches', { value: { default: cache }, configurable: true });
  const fetch = request => { upstream++; return assets(request); };
  const range = { Range: 'bytes=0-15' };
  await checkBody(await get(path, range, fetch), data.subarray(0, 16), 206);
  await checkBody(await get(path, { ...range, 'If-Range': etag(data) }, fetch), data.subarray(0, 16), 206);
  await checkBody(await get(path, { Range: 'bytes=-8' }, fetch), data.subarray(-8), 206);
  assert.ok(ranges.includes('bytes=0-15'));
  assert.ok(ranges.includes('bytes=' + (data.length - 8) + '-' + (data.length - 1)));
  const same = await get(path, { ...range, 'If-None-Match': etag(data) }, fetch);
  assert.equal(same.status, 304);
  assert.equal(same.headers.has('Content-Range'), false);
  const stale = await get(path, { ...range, 'If-Range': '"stale"' }, fetch);
  await checkBody(stale, data);
  assert.equal(upstream, 1);
});

// Model the literal root rules used in this distribution. The asset supplies
// the base MIME type. A separate redirect owns the /index.html response.
function homepageHeaders(rules) {
  const headers = new Headers({ 'Content-Type': 'text/html; charset=utf-8' });
  let applies = false;
  for (const line of rules) {
    if (/^(?:\/|https?:\/\/)/i.test(line)) {
      applies = ['/*', '/', origin + '/*', origin + '/'].includes(line.trim());
    }
    if (!applies || !/^\s+\S/.test(line)) continue;
    const field = line.trim();
    if (field.startsWith('! ')) headers.delete(field.slice(2).trim());
    else {
      const sep = field.indexOf(':');
      if (sep > 0) {
        // Repeated directives must not hide an earlier robots restriction.
        const key = field.slice(0, sep).trim();
        const value = field.slice(sep + 1).trim();
        if (key.toLowerCase() === 'x-robots-tag') headers.append(key, value);
        else headers.set(key, value);
      }
    }
  }
  return headers;
}

test('homepage rules preserve conflicting robots directives and isolate the index redirect', () => {
  const restricted = homepageHeaders([
    '/*', '  X-Robots-Tag: googlebot: noindex',
    '/', '  X-Robots-Tag: follow',
    '/index.html', '  X-Robots-Tag: index',
  ]);
  assert.equal(restricted.get('X-Robots-Tag'), 'googlebot: noindex, follow');
  const root = homepageHeaders(['/', '  X-Robots-Tag: none', '/index.html', '  X-Robots-Tag: index']);
  assert.equal(root.get('X-Robots-Tag'), 'none');
  const detached = homepageHeaders(['/*', '  X-Robots-Tag: noindex', '/', '  ! X-Robots-Tag']);
  assert.equal(detached.get('X-Robots-Tag'), null);
  const redirect = homepageHeaders(['/index.html', '  X-Robots-Tag: noindex']);
  assert.equal(redirect.get('X-Robots-Tag'), null);
});

test('the canonical homepage delivers the same indexable HTML with or without a crawler user agent', async () => {
  const home = read('/index.html');
  const headers = homepageHeaders(read('/_headers').toString().split(/\r?\n/));
  for (const ua of ['Mozilla/5.0', 'Googlebot/2.1']) {
    for (const method of ['GET', 'HEAD']) {
      const response = await get('/', { 'User-Agent': ua }, request => {
        assert.equal(new URL(request.url).pathname, '/');
        return new Response(request.method === 'HEAD' ? null : home, { headers });
      }, method);
      assert.equal(response.status, 200);
      assert.match(response.headers.get('Content-Type'), /^text\/html/i);
      assert.doesNotMatch(response.headers.get('X-Robots-Tag') ?? '', /\b(?:none|noindex)\b/i);
      assert.ok(Buffer.from(await response.arrayBuffer()).equals(method === 'HEAD' ? Buffer.alloc(0) : home));
    }
  }
});

test('captured wildcard must not pin a digest for a codec that was never named', async () => {
  const { instance, path, fetch, data, files, entry } = encodedFixture();
  const get = (value, fields={}, method='GET') => instance.fetch(
    captureRequest(path, { ...captureHeaders(value), ...fields }, {clientAcceptEncoding:'br, gzip'}, method),
    { ASSETS: { fetch } });
  for (const value of ['*', '*;q=0.1, identity;q=1', 'br;q=0, *;q=1','identity;q=1, gzip;q=0.1']) {
    const response = await get(value);
    assert.equal(response.headers.get('Content-Encoding'), null, value);
    assert.equal(response.headers.get('ETag'), etag(data));
    assert.match(response.headers.get('Cache-Control'), /no-transform/);
    await checkBody(response,data);
  }
  for (const value of ['*;q=1, identity;q=0','br;q=0, *;q=1, identity;q=0']) {
    for (const method of ['GET','HEAD']) {
      const response = await get(value, {Range:'bytes=2-9'}, method);
      assert.equal(response.status, 406);
      assert.equal(response.headers.get('Content-Range'), null);
      assert.equal(response.headers.get('Content-Digest'), null);
      assert.equal(response.headers.get('Cache-Control'), 'no-store');
      assert.equal(response.body, null);
    }
  }
  for (const [value,coding] of [['gzip, *;q=1','gzip'],['br, *;q=1','br'],['*;q=1, gzip;q=0.25, identity;q=0','gzip']]) {
    const response = await get(value);
    assert.equal(response.headers.get('Content-Encoding'),coding);
    await checkBody(response,files.get(entry.encodings[coding].path));
  }
  const id = await get('*', {Range:'bytes=2-9'});
  await checkBody(id,data.subarray(2,10),206);
  assert.equal((await get('*',{'If-None-Match':etag(data)})).status,304);
});

test('captured preferences select available runtime codings for text with no precompiled asset', async () => {
  for (const path of ['/graph.ttl','/doctor.vcf',...attributionFiles,'/entity-facts.csv-metadata.json','/sbom.cdx.json','/dcat.ttl']) {
    for (const coding of ['gzip','br']) {
      const r = await worker.fetch(captureRequest(path, captureHeaders(coding+', identity;q=0')), {ASSETS:{fetch:assets}});
      assert.equal(r.status, 200);
      assert.equal(r.headers.get('Content-Encoding'),coding,path);
      assert.match(r.headers.get('Cache-Control'),/no-transform/);
      if (discoveryFiles.includes(path)) {
        await checkBody(r,transferred(path,coding));
      } else {
        assert.equal(r.headers.has('Content-Digest'),false);
        assert.equal(r.headers.has('Content-Length'),false);
        await r.body.cancel();
      }
    }
  }
  const forced=await worker.fetch(captureRequest('/robots.txt',captureHeaders('gzip;q=0.9, br;q=0.1')), {ASSETS:{fetch:assets}});
  assert.equal(forced.headers.get('Content-Encoding'),'gzip');
  await forced.body.cancel();
  const ordinary=await worker.fetch(captureRequest('/robots.txt',captureHeaders('gzip, br')), {ASSETS:{fetch:assets}});
  assert.equal(ordinary.headers.has('Content-Encoding'),false);
  await ordinary.body.cancel();
});

test('captured bodyless 406 responses do not advertise the unavailable representation MIME', async () => {
  for (const path of ['/robots.txt','/graph.jsonld']) {
    for (const ae of ['*;q=0','*;q=1, identity;q=0']) {
      const response = await worker.fetch(captureRequest(path,captureHeaders(ae)), {ASSETS:{fetch:assets}});
      assert.equal(response.status,406);
      assert.equal(response.body,null);
      assert.equal(response.headers.get('Content-Type'),'application/octet-stream');
      assert.equal(response.headers.get('X-Robots-Tag'),captureRobots);
      assert.equal(response.headers.get('Cache-Control'),'no-store');
    }
  }
});

test('Pages without zone compression serves registered text and WebVTT with negotiated native coding',async()=>{
  const tracks=Object.keys(json(manifest).files).filter(path=>path.endsWith('.vtt'));
  assert.ok(tracks.length);
  for(const path of [...tracks,'/graph.ttl','/dcat.ttl','/shapes.ttl','/void.ttl','/doctor.vcf','/clinic.vcf',
    '/entity-facts.csv-metadata.json','/sbom.cdx.json',...attributionFiles]){
    const bytes=read(path);
    for(const coding of ['gzip','br']){
      const req=new Request('https://test.doctor-ghezelbaash.pages.dev'+path,{headers:{'Accept-Encoding':'br, gzip'}});
      Object.defineProperty(req,'cf',{value:{clientAcceptEncoding:coding}});
      const r=await worker.fetch(req,{ASSETS:{fetch:assets}});
      assert.equal(r.status,200);
      assert.equal(r.headers.get('Content-Encoding'),coding,path);
      const sealed = discoveryFiles.includes(path);
      assert.equal(r.headers.get('ETag'),sealed ? encodedTag(path,coding) : nativeTag(bytes,coding));
      assert.match(r.headers.get('X-Robots-Tag'),/noindex/i);
      if(path.endsWith('.vtt')) assert.match(r.headers.get('Content-Type'),/^text\/vtt/);
      if (sealed) {
        await checkBody(r,transferred(path,coding));
      } else {
        // Node Response has no automatic transport encoder. Check its source.
        assert.equal(r.headers.has('Content-Digest'),false);
        assert.equal(r.headers.has('Content-Length'),false);
        assert.ok(Buffer.from(await r.arrayBuffer()).equals(bytes));
      }
    }
    await checkBody(await get(path,{'Accept-Encoding':'identity'}),bytes);
    await checkBody(await get(path,{'Accept-Encoding':'gzip',Range:'bytes=0-8'}),bytes.subarray(0,9),206);
  }
});

test('discovery derivatives decode to the canonical resource, preserving MIME and graph links on fallback', async()=>{
  for (const path of discoveryFiles) {
    const data=read(path);
    const plain=await get(path,{'Accept-Encoding':'identity'});
    for (const coding of ['gzip','br']) {
      const expected=transferred(path,coding);
      assert.ok((coding==='br'?brotliDecompressSync(expected):gunzipSync(expected)).equals(data));
      for(const corrupted of [false,true]) {
        const r=await get(path,{'Accept-Encoding':coding},req=>
          corrupted && new URL(req.url).pathname.startsWith('/assets/encoded/') ?
             new Response(new Uint8Array(expected.length)) : assets(req));
        for(const field of ['Content-Type','Link','X-Robots-Tag','Access-Control-Allow-Origin'])
          assert.equal(r.headers.get(field),plain.headers.get(field),path+' '+field);
        assert.equal(r.headers.get('Content-Encoding'),coding);
        if(corrupted){
          assert.equal(r.headers.get('ETag'),nativeTag(data,coding));
          assert.ok(!r.headers.has('Content-Length')&&!r.headers.has('Content-Digest'));
          assert.ok(Buffer.from(await r.arrayBuffer()).equals(data));
        }else await checkBody(r,expected);
      }
    }
    await plain.body.cancel();
  }
});

test('only registered passage and intent subjects point to the provenance document', async()=>{
  const path='/provenance.jsonld';
  const prefix=origin+path+'/';
  const subjects=new Set();
  const collect=value=>{
    if(!value||typeof value!=='object')return;
    if(value['@id']?.startsWith(prefix)&&Object.keys(value).length>1){
      const suffix=value['@id'].slice(prefix.length);
      if(/^(?:passage-|entity-intent\/)/.test(suffix))subjects.add(path+'/'+suffix);
    }
    for(const child of Object.values(value))collect(child);
  };
  collect(json(path)['@graph']);
  assert.ok(subjects.size);
  const routes=json('/_routes.json');
  const matches=(rules,p)=>rules.some(rule=>rule.endsWith('*')?p.startsWith(rule.slice(0,-1)):p===rule);
  const noFetch=()=>assert.fail('subject lookup must not load a static resource');
  const probe={Origin:'https://reader.example'};
  const hosts=[origin,captureOrigin,'https://pr-test.doctor-ghezelbaash.pages.dev'];
  for(const p of subjects){
    assert.ok(matches(routes.include,p)&&!matches(routes.exclude,p),p);
    for(const host of hosts)for(const method of ['GET','HEAD']){
      const response=await get(host+p,probe,noFetch,method);
      assert.equal(response.status,303,p);
      assert.equal(response.headers.get('Location'),path);
      assert.equal(response.headers.get('Access-Control-Allow-Origin'),'*');
      assert.match(response.headers.get('Access-Control-Expose-Headers'),/\bLocation\b/i);
      assert.match(response.headers.get('X-Robots-Tag'),/\bnoindex\b/);
      if(host===captureOrigin)assert.equal(response.headers.get('X-Robots-Tag'),captureRobots);
      assert.ok(response.headers.get('Link').includes('<'+origin+path+'>; rel=canonical'));
      assert.equal(response.body,null);
    }
  }
  const sample=[...subjects][0];
  const hit=await get(sample+'?source=test',probe,noFetch);
  assert.equal(hit.headers.get('Location'),path);
  for(const missing of [sample+'-typo',path+'/passage-'+'0'.repeat(64),path+'/entity-intent/unknown']){
    assert.ok(!subjects.has(missing));
    const miss=await get(missing,probe,()=>new Response(null,{status:404}));
    assert.equal(miss.status,404);
    assert.ok(!miss.headers.has('Location'));
  }
  const post=await get(sample,probe,()=>new Response(null,{status:405}),'POST');
  assert.equal(post.status,405);
  const preflight=await get(sample,{...probe,'Access-Control-Request-Method':'GET',
    'Access-Control-Request-Headers':'if-none-match'},noFetch,'OPTIONS');
  assert.equal(preflight.status,204);
  assert.equal(preflight.headers.get('Access-Control-Allow-Origin'),'*');
  const resolved=await get(path,{...probe,'Accept-Encoding':'identity'});
  await checkBody(resolved,read(path));
});

test('local HTTP preview encodes runtime tracks once and preserves sealed and range bytes',
     {timeout: 20000}, async t => {
  const {spawn} = await import('node:child_process');
  const {once} = await import('node:events');
  const {request} = await import('node:http');
  const {fileURLToPath} = await import('node:url');
  const file = fileURLToPath(new URL('../tools/preview.mjs', import.meta.url));
  const child = spawn(process.execPath, [file, '0'], {stdio:['ignore','pipe','inherit']});
  t.after(() => child.kill());
  const [message] = await once(child.stdout, 'data');
  const local = message.toString().match(/http:\/\/127\.0\.0\.1:\d+/)?.[0];
  assert.ok(local, 'No loopback preview address');
  const wire = async (path, coding, headers = {}, method = 'GET') => {
    const req = request(local + path, {method, headers:{'Accept-Encoding':coding,...headers}});
    const response = once(req, 'response');
    req.end();
    const [res] = await response;
    const chunks = [];
    for await (const chunk of res) chunks.push(chunk);
    assert.equal(res.headers['cache-control'], 'no-store');
    assert.match(res.headers['x-robots-tag'], /noindex/);
    return {status:res.statusCode, headers:res.headers, body:Buffer.concat(chunks)};
  };
  const tracks = Object.keys(registry).filter(p => p.endsWith('.vtt'));
  assert.ok(tracks.length);
  for (const [coding, decode] of [['gzip',gunzipSync], ['br',brotliDecompressSync]]) {
    for (const path of tracks) {
      const row = await wire(path, coding);
      assert.equal(row.status, 200);
      assert.match(row.headers['content-type'], /^text\/vtt/);
      assert.equal(row.headers['content-encoding'], coding);
      assert.deepEqual(decode(row.body), read(path));
      const range = await wire(path, coding, {Range:'bytes=0-8'});
      assert.equal(range.status, 206);
      assert.equal(range.headers['content-encoding'], undefined);
      assert.deepEqual(range.body, read(path).subarray(0, 9));
      const cached = await wire(path, coding, {'If-None-Match':row.headers.etag});
      assert.equal(cached.status, 304);
      assert.equal(cached.body.length, 0);
    }
    const sealed = Object.keys(registry).find(p => registry[p].encodings?.[coding]);
    assert.ok(sealed);
    const row = await wire(sealed, coding);
    assert.equal(row.headers['content-encoding'], coding);
    assert.deepEqual(row.body, transferred(sealed, coding));
    assert.deepEqual(decode(row.body), read(sealed));
    const head = await wire(sealed, coding, {}, 'HEAD');
    assert.equal(head.status, 200);
    assert.equal(head.headers['content-length'], String(row.body.length));
    assert.equal(head.body.length, 0);
  }
  assert.deepEqual((await wire(tracks[0], 'identity')).body, read(tracks[0]));
});

test('published nested nodes and standalone shapes resolve only to their RDF descriptions', async () => {
  const prefix = '/.well-known/genid/';
  const aliases = new Map();
  function collect(node) {
    if (!node || typeof node !== 'object') return;
    const id = node['@id'];
    if (id?.startsWith(origin + prefix) && node['@type'])
      aliases.set(id.slice(origin.length), '/graph.compact.jsonld');
    for (const child of Object.values(node)) collect(child);
  }
  collect(json('/graph.jsonld')['@graph']);
  assert.ok(aliases.size);
  for (const [, name] of read('/shapes.ttl').toString().matchAll(/^ex:(\w+Shape)\s+a\s+sh:NodeShape\b/gm))
    aliases.set('/' + name, '/shapes.ttl');
  assert.ok([...aliases.values()].includes('/shapes.ttl'));
  const noAsset = () => assert.fail('description lookup must not fetch a document');
  const probe = {Origin: 'https://reader.example'};
  for (const [path, description] of aliases) {
    for (const method of ['GET', 'HEAD']) {
      const res = await get(path + '?source=reader', probe, noAsset, method);
      assert.equal(res.status, 303, path);
      assert.equal(res.headers.get('Location'), description, path);
      assert.equal(res.headers.get('Access-Control-Allow-Origin'), '*');
      assert.match(res.headers.get('Access-Control-Expose-Headers'), /\bLocation\b/);
      assert.equal(res.body, null);
    }
    const preflight = await get(path, {...probe, 'Access-Control-Request-Method': 'HEAD',
      'Access-Control-Request-Headers': 'if-none-match'}, noAsset, 'OPTIONS');
    assert.equal(preflight.status, 204);
    const post = await get(path, probe, () => new Response(null, {status:405}), 'POST');
    assert.equal(post.status, 405);
  }
  for (const path of [prefix + '0'.repeat(32), prefix + 'bad', '/UnknownShape',
                      '/other/PhysicianEntityShape', '/shapes/CanonicalPersonShape']) {
    assert.ok(!aliases.has(path));
    const res = await get(path, probe, () => new Response(null, {status:404}));
    assert.equal(res.status, 404);
    assert.equal(res.headers.get('Location'), null);
  }
});
