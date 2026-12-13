"""Rebase Reader ranges after the approved Home Microdata removal.

This is a bounded migration, not a site generator. A browser retains native DOM
Ranges while metadata-only nodes are removed, then serializes their new boundary
points. Every selected fragment must equal the old fragment with exactly the
same metadata removal. The transformed source article must equal the new Home
article, including text, comments, node order and non-Microdata attributes.

Run after installing the new Home and guide metadata in an integration copy:
  python tools/rebase_reader_scopes.py --source-dist ../before/dist --dist dist \
      --output /tmp/range-rebase.json --chromium /path/to/chromium --write

Without --write, only the receipt is written. This does not rename fingerprints,
rewrite inbound asset references, refresh SRI, or seal the release. The caller
must perform those steps afterwards. Never pass an already-rebased source-dist.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from playwright.sync_api import sync_playwright


SCOPE = re.compile(r'(<script\b[^>]*\bid="guide-reader-scope"[^>]*>)(.*?)(</script>)', re.S)
MARKER = re.compile(r'(<meta\b[^>]*\bname="guide-source-signature"[^>]*\bcontent=")([^"]*)(")')
ARTICLE = re.compile(r'<article\b[^>]*\bclass="[^"]*\bmedical-guide\b[^\"]*"[^>]*>.*?</article>', re.S)


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def asset(dist, html, name):
    tag = re.search(r'<meta\b[^>]*\bname="' + re.escape(name) + r'"[^>]*>', html)
    if not tag:
        raise ValueError(f'Missing {name}')
    path = re.search(r'\bcontent="([^"]+)"', tag[0])[1]
    candidate = (dist / path.lstrip('/')).resolve()
    if not candidate.is_relative_to(dist / 'assets') or not candidate.is_file():
        raise ValueError(f'Invalid local asset for {name}: {path}')
    return candidate


REBASE = r"""({source, home, scopes}) => {
  const parser = new DOMParser();
  const snapshotArticle = html => {
    const doc = parser.parseFromString(html, 'text/html');
    // This is the Reader snapshot rule. A streamed profile script is metadata,
    // never a child participating in the editable Home article's Range paths.
    for (const script of doc.querySelectorAll('main article > script[type="application/ld+json"],main article script[type="application/ld+json"][data-page-answers]'))
      doc.head.append(script);
    const article = doc.querySelector('article.medical-guide');
    if (!article) throw Error('Missing Home article');
    if (article.querySelector('article')) throw Error('Nested articles need a separate migration');
    return article;
  };
  const oldRoot = snapshotArticle(source), newRoot = snapshotArticle(home);
  const microdata = ['itemscope','itemtype','itemid','itemprop','itemref'];
  const strip = root => {
    let removed = 0;
    for (const node of [...root.querySelectorAll('meta[itemprop],link[itemprop]')]) {
      node.remove(); removed++;
    }
    for (const node of [root, ...root.querySelectorAll('*')])
      if (node.nodeType === 1) for (const name of microdata) node.removeAttribute(name);
    return removed;
  };
  const canonical = node => node.nodeType === 1 ? [
    1, node.namespaceURI, node.localName,
    [...node.attributes].map(a => [a.namespaceURI, a.name, a.value])
      .sort((a,b) => JSON.stringify(a) < JSON.stringify(b) ? -1 : JSON.stringify(a) > JSON.stringify(b) ? 1 : 0),
    [...node.childNodes].map(canonical),
  ] : [node.nodeType, node.nodeValue, [...node.childNodes].map(canonical)];
  const representation = node => JSON.stringify(canonical(node));
  const point = (root, boundary) => {
    if (!boundary || !Array.isArray(boundary.path) || boundary.path.length > 64 ||
        !Number.isInteger(boundary.offset) || boundary.offset < 0) throw Error('Invalid boundary');
    let node = root;
    for (const index of boundary.path) {
      if (!Number.isInteger(index) || index < 0 || !node.childNodes[index])
        throw Error('Unresolved boundary');
      node = node.childNodes[index];
    }
    const length = [3,8].includes(node.nodeType) ? node.data.length : node.childNodes.length;
    if (boundary.offset > length) throw Error('Out-of-range boundary');
    return [node, boundary.offset];
  };
  const boundary = (root, node, offset) => {
    const path = [];
    while (node !== root) {
      if (!node.parentNode) throw Error('Boundary left article');
      path.unshift([...node.parentNode.childNodes].indexOf(node)); node = node.parentNode;
    }
    return {path, offset};
  };
  const makeRange = (root, start, end=start) => {
    const range = root.ownerDocument.createRange();
    range.setStart(...point(root,start)); range.setEnd(...point(root,end)); return range;
  };
  const records = scopes.map(({file,scope}) => ({file,scope,
    anchor:makeRange(oldRoot,scope.insertion),
    ranges:scope.ranges.map(({start,end}) => {
      const range = makeRange(oldRoot,start,end);
      if (range.collapsed) throw Error(file + ': old range is empty');
      const selected = range.cloneContents(); strip(selected);
      return {range,expected:representation(selected),text:selected.textContent};
    }),
  }));
  const removed = strip(oldRoot);
  const article = representation(newRoot);
  if (representation(oldRoot) !== article)
    throw Error('New Home differs from the approved metadata-only transformation; refusing to guess paths');
  const rows = records.map(({file,scope,anchor,ranges}) => {
    const rebased = ranges.map(({range,expected,text},index) => {
      const start = boundary(oldRoot,range.startContainer,range.startOffset);
      const end = boundary(oldRoot,range.endContainer,range.endOffset);
      const actual = makeRange(newRoot,start,end);
      if (actual.collapsed || representation(actual.cloneContents()) !== expected)
        throw Error(file + ': selected content changed at range ' + index);
      return {start,end,canonical:expected,text};
    });
    const insertion = boundary(oldRoot,anchor.startContainer,anchor.startOffset);
    // The collapsed insertion point must remain at the first selected boundary.
    const first = makeRange(newRoot,rebased[0].start); const at = makeRange(newRoot,insertion);
    if (first.compareBoundaryPoints(0,at) !== 0) throw Error(file + ': insertion moved outside selection');
    for (let i=1;i<rebased.length;i++) {
      const prior = makeRange(newRoot,rebased[i-1].end), next = makeRange(newRoot,rebased[i].start);
      if (prior.compareBoundaryPoints(0,next)>0) throw Error(file + ': overlapping new ranges');
    }
    return {file,scope:{...scope,ranges:rebased.map(({start,end})=>({start,end})),insertion},
            fragments:rebased.map(({canonical,text})=>({canonical,text}))};
  });
  return {removed,article,html:newRoot.outerHTML,rows};
}"""


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source-dist', required=True, type=Path)
    cli.add_argument('--dist', type=Path, default=Path('dist'))
    cli.add_argument('--output', type=Path, required=True)
    cli.add_argument('--chromium')
    cli.add_argument('--write', action='store_true')
    args = cli.parse_args()
    source, target = args.source_dist.resolve(), args.dist.resolve()
    if source == target:
        raise ValueError('Keep the old source-dist separate from the integration copy')
    old_home = (source/'index.html').read_text()
    home = (target/'index.html').read_text()
    old_guide_path = asset(source, old_home, 'guide-reader-resource')
    old_guide = json.loads(old_guide_path.read_text())
    old_signature = old_guide['sourceSignature']
    scopes = []
    for file in sorted(source.rglob('*.html')):
        match = SCOPE.search(file.read_text())
        if match:
            scope = json.loads(match[2])
            if scope.get('schemaVersion') != 1 or scope.get('sourceSignature') != old_signature:
                raise ValueError(f'Inconsistent old scope: {file}')
            scopes.append({'file':file.relative_to(source).as_posix(), 'scope':scope})
    if not scopes:
        raise ValueError('No scopes to rebase')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=args.chromium)
        page = browser.new_page()
        rebased = page.evaluate(REBASE, {'source':old_guide['html'],'home':home,'scopes':scopes})
        browser_version = browser.version
        browser.close()
    signature = sha(rebased['article'])
    if signature == old_signature:
        raise ValueError('New article requires a distinct coherence signature')
    scope_rows = {row['file']:row for row in rebased['rows']}
    old_scopes = {row['file']:row['scope'] for row in scopes}
    updates = {}
    receipt = {
        'utc':datetime.now(timezone.utc).isoformat(), 'browser_version':browser_version,
        'source_dist':str(source), 'target_dist':str(target), 'written':args.write,
        'old_source_signature':old_signature, 'new_source_signature':signature,
        'signature_definition':'SHA-256 of UTF-8 JSON canonical native-DOM article tree: node types, namespaces, names, sorted attributes, exact text/comments and ordered children; direct streamed JSON-LD moved to head as Reader snapshot does',
        'old_guide_sha256':sha(old_guide_path.read_bytes()), 'target_home_sha256_before':sha(home),
        'metadata_only_elements_removed':rebased['removed'], 'article_exact_after_metadata_removal':True,
        'scoped_pages':len(scopes), 'ranges':sum(len(r['scope']['ranges']) for r in scopes),
        'scope_receipts':[], 'files':[],
        'remaining_release_steps':['asset fingerprints and inbound references','SRI','manifest/seal','full validation'],
    }

    def marker(text, label):
        found = MARKER.findall(text)
        if len(found) != 1 or found[0][1] not in (old_signature,signature):
            raise ValueError(f'Ambiguous or unrelated source marker: {label}')
        return MARKER.sub(lambda m:m[1]+signature+m[3], text)

    target_scopes = set()
    for file in sorted(target.rglob('*.html')):
        relative = file.relative_to(target).as_posix()
        text = file.read_text()
        if MARKER.search(text):
            text = marker(text,relative)
        match = SCOPE.search(text)
        if match:
            target_scopes.add(relative)
            if relative not in scope_rows:
                raise ValueError(f'Unexpected new scoped page: {relative}')
            row = scope_rows[relative]
            scope = {**row['scope'],'sourceSignature':signature}
            current = json.loads(match[2])
            if current not in (old_scopes[relative],scope):
                raise ValueError(f'Scope edited independently: {relative}')
            text = text[:match.start(2)]+encode(scope)+text[match.end(2):]
            receipt['scope_receipts'].append({
                'file':relative, 'old':old_scopes[relative], 'new':scope,
                'boundary_paths_changed':old_scopes[relative]['ranges'] != scope['ranges'] or old_scopes[relative]['insertion'] != scope['insertion'],
                'fragments':[{'canonical_sha256':sha(f['canonical']),'text_sha256':sha(f['text']),
                              'text_characters':len(f['text']),'clone_contents_equivalent':True} for f in row['fragments']],
            })
        if text != file.read_text():
            updates[file] = text
    if target_scopes != set(scope_rows):
        raise ValueError('Target is missing source scoped pages')

    target_guide_path = asset(target,home,'guide-reader-resource')
    guide = json.loads(target_guide_path.read_text())
    guide['sourceSignature'] = signature
    if len(ARTICLE.findall(guide['html'])) != 1:
        raise ValueError('Guide must contain exactly one primary article')
    guide['html'] = marker(ARTICLE.sub(lambda _:rebased['html'],guide['html']), 'guide.html')
    updates[target_guide_path] = encode(guide)
    metadata_path = (target/guide['metadataPath'].lstrip('/')).resolve()
    search_path = asset(target,home,'guide-search-resource')
    for path in (metadata_path,search_path):
        if not path.is_relative_to(target/'assets') or not path.is_file():
            raise ValueError(f'Invalid companion resource: {path}')
        data = json.loads(path.read_text())
        if data.get('sourceSignature') not in (old_signature,signature):
            raise ValueError(f'Unrelated companion signature: {path}')
        data['sourceSignature'] = signature
        updates[path] = encode(data)
    for path,text in updates.items():
        before = path.read_bytes(); after = text.encode()
        if before != after:
            receipt['files'].append({'file':path.relative_to(target).as_posix(),
                                     'before_sha256':sha(before),'after_sha256':sha(after)})
    # No payload write occurs before every representation and scope is checked.
    if args.write:
        for path,text in updates.items():
            path.write_text(text)
            if path.read_bytes() != text.encode():
                raise IOError(f'Written bytes differ: {path}')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in receipt.items() if k not in ('scope_receipts','files')},ensure_ascii=False,indent=2))
    print('Changed files:',len(receipt['files']))


if __name__ == '__main__':
    main()
