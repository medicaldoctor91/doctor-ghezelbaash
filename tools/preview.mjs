// Local, read-only preview of this dist. Supports the shipped exact aliases,
// single-wildcard rules and the actual Worker. Not a Pages or CDN emulator.
import { createServer } from 'node:http';
import { readFile, realpath } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { resolve, sep } from 'node:path';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { createBrotliCompress, createGzip } from 'node:zlib';
import worker from '../dist/_worker.js';

const root = await realpath(fileURLToPath(new URL('../dist/', import.meta.url)));
const read = async path => {
  const file = await realpath(resolve(root, '.' + path));
  if (!file.startsWith(root + sep)) throw Error('Path outside dist');
  return readFile(file);
};
const manifest = JSON.parse(await read('/integrity-manifest.json')).files;
const routes = JSON.parse(await read('/_routes.json'));
const controls = new Set(['/_worker.js','/_redirects','/_routes.json','/_headers']);
const files = new Set([...Object.keys(manifest), '/integrity-manifest.json'].filter(p => !controls.has(p)));
const lines = async path => (await read(path)).toString().split(/\r?\n/).filter(l => l.trim() && !l.trim().startsWith('#'));
const rules = new Map();
for (const line of await lines('/_redirects')) {
  const [from,to,status] = line.trim().split(/\s+/);
  if (from.startsWith('/') && to?.startsWith('/') && !to.startsWith('//') && status)
    rules.set(decodeURIComponent(from), [to, Number(status)]);
}
const headers = [];
for (const line of await lines('/_headers')) {
  if (!/^\s/.test(line)) headers.push([line.trim(), []]);
  else headers.at(-1)[1].push(line.trim());
}
function match(path, rule) {
  const star = rule.indexOf('*');
  if (star < 0) return path === rule;
  return path.length >= rule.length - 1 && path.startsWith(rule.slice(0, star)) && path.endsWith(rule.slice(star + 1));
}
const invokes = path => routes.include.some(r => match(path, r)) && !routes.exclude.some(r => match(path, r));

async function asset(request) {
  const path = decodeURIComponent(new URL(request.url).pathname);
  const [to, code] = rules.get(path) ?? [path, 200];
  if (code !== 200) return new Response(null, {status:code, headers:{Location:to}});
  const file = [to,to+'.html',to.replace(/\/?$/,'/index.html')].find(p=>files.has(p));
  const name = file ?? '/404.html';
  const data = await read(name);
  const type = name.endsWith('.vtt') ? 'text/vtt' : (manifest[name]?.mediaType || 'application/json');
  const h = new Headers({'Content-Type': type + (type.startsWith('text/') ? '; charset=utf-8' : ''),
                         'Content-Length':String(data.length)});
  for (const [rule,entries] of headers) {
    if (!match(name,rule) && !(file && match(path,rule))) continue;
    for (const header of entries) {
      if (header.startsWith('! ')) { h.delete(header.slice(2).trim()); continue; }
      const cut=header.indexOf(':');
      if (cut > 0) h.set(header.slice(0,cut), header.slice(cut+1).trim());
    }
  }
  return new Response(request.method === 'HEAD' ? null : data,{status:file ? 200 : 404, headers:h});
}

const port = Number(process.argv[2] || 8173);
const host = '127.0.0.1';
// Port 0 lets the kernel allocate a free loopback port for isolated HTTP tests.
const authority = () => host + ':' + server.address().port;
const server = createServer(async (req,res) => {
  try {
    if (req.headers.host !== authority() || !req.url.startsWith('/') || req.url.startsWith('//')) {
      res.writeHead(400); res.end(); return;
    }
    if (!['GET','HEAD'].includes(req.method)) {
      res.writeHead(405,{Allow:'GET, HEAD'}); res.end(); return;
    }
    const request = new Request('http://' + authority() + req.url,{method:req.method,headers:req.headers});
    const path = decodeURIComponent(new URL(request.url).pathname);
    const result = invokes(path) ? await worker.fetch(request,{ASSETS:{fetch:asset}}) : await asset(request);
    const h = new Headers(result.headers);
    // A local copy should never advertise an indexable duplicate or retain stale bytes.
    h.set('X-Robots-Tag','noindex, nofollow');
    h.set('Cache-Control','no-store');
    h.delete('Strict-Transport-Security');
    if (h.has('Content-Security-Policy')) h.set('Content-Security-Policy',
      h.get('Content-Security-Policy').replace('upgrade-insecure-requests;', ''));
    res.writeHead(result.status, Object.fromEntries(h));
    if (!result.body || req.method === 'HEAD') { res.end(); return; }
    // Node's Response ignores the Worker encodeBody option. Runtime coding
    // has no length or digest. Sealed transfers and ranges already carry
    // their exact bytes and must never pass through a second encoder.
    const coding = result.status === 200 && !h.has('Content-Length') && !h.has('Content-Digest')
      ? h.get('Content-Encoding') : null;
    const source = Readable.fromWeb(result.body);
    if (coding === 'br') await pipeline(source, createBrotliCompress(), res);
    else if (coding === 'gzip') await pipeline(source, createGzip(), res);
    else await pipeline(source, res);
  } catch {
    if (!res.headersSent) res.writeHead(400);
    res.end();
  }
});
server.listen(port,host,()=>console.log('Local preview  http://'+authority()+'/   Stop with Ctrl+C'));
