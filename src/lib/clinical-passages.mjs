import {parse, parseFragment, serializeOuter} from 'parse5';
import {createHash} from 'node:crypto';

const hash = value => createHash('sha256').update(value).digest('hex');
const normalize = value => String(value).normalize('NFC').replace(/\s+/gu, ' ').trim();
const attr = (node, name) => node.attrs?.find(item => item.name === name)?.value;
const values = value => Array.isArray(value) ? value : value == null ? [] : [value];
const isContact = href => /^(?:tel:|mailto:)/i.test(href ?? '');
const hasContact = node => isContact(attr(node, 'href')) || (node.childNodes ?? []).some(hasContact);
const refs = value => values(value).map(item => item?.['@id']).filter(Boolean);
const text = node => ['script', 'style', 'template', 'button'].includes(node.tagName) ? ''
  : node.nodeName === '#text' ? node.value : (node.childNodes ?? []).map(text).join('');

/** Citation-sized passages from the published authored corpus, with explicit evidence only. */
export function buildClinicalPassages(source, authoredBody, initial = {path: '/', htmlId: 'saeed-ghezelbash'}) {
  const origin = source.canonicalOrigin, physician = origin + '/#saeed-ghezelbash';
  const byId = new Map(source.graph['@graph'].map(node => [node['@id'], node]));
  const urls = new Map();
  for (const node of source.graph['@graph']) {
    for (const url of values(node.url)) if (typeof url === 'string') {
      if (!urls.has(url)) urls.set(url, []);
      urls.get(url).push(node['@id']);
    }
  }
  const headingPath = [], result = [], seen = new Set();
  let current = initial;
  const owned = node => {
    for (let n = node; n; n = n.parentNode) {
      const id = attr(n, 'id'), target = source.routes.htmlIdTargets[id];
      if (target && target !== '/') return {path: new URL(target, origin).pathname, htmlId: id};
    }
    return undefined;
  };
  const language = (node, page) => {
    for (let n = node; n; n = n.parentNode) if (attr(n, 'lang')) return attr(n, 'lang');
    return values(page?.inLanguage)[0] ?? 'fa-IR';
  };
  function walk(node) {
    if (['script', 'style', 'template', 'nav', 'button'].includes(node.tagName)) return;
    const scoped = ['section', 'details', 'figure'].includes(node.tagName);
    const parentLocation = current, parentHeadings = [...headingPath];
    if (scoped) current = owned(node) ?? current;
    const heading = /^h([1-6])$/.exec(node.tagName ?? '');
    if (heading) {
      const level = Number(heading[1]);
      headingPath.length = level;
      headingPath[level - 1] = normalize(text(node));
      if (source.routes.htmlIdTargets[attr(node, 'id')]) current = owned(node) ?? current;
    }
    const block = ['p', 'li', 'figcaption', 'blockquote'].includes(node.tagName);
    const nestedBlock = block && (node.childNodes ?? []).some(child => ['p', 'li', 'ul', 'ol', 'blockquote'].includes(child.tagName));
    if (block && !nestedBlock && !attr(node, 'data-medical-trust')) {
      const content = normalize(text(node));
      if (content && (content.length >= 40 || node.tagName === 'li' || hasContact(node) || current.path === '/historical-patient-origin-summary')) {
        const nearest = owned(node);
        const location = attr(node, 'id') && nearest?.path === current.path ? nearest : current;
        const sourceUrl = origin + location.path;
        const htmlUrl = sourceUrl + '#' + location.htmlId;
        const pageId = location.path === '/' ? origin + '/webpage' : sourceUrl + '#webpage';
        const page = byId.get(pageId), entities = new Set([physician, pageId, ...refs(page?.about)]);
        const evidence = new Set(), linkedUrls = new Set();
        const links = n => {
          const href = attr(n, 'href');
          if (href) {
            const url = new URL(href, sourceUrl).href;
            if (/^https?:/.test(url) || isContact(url)) linkedUrls.add(url);
            for (const id of urls.get(url) ?? []) {
              const definition = byId.get(id);
              if (values(definition?.['@type']).some(type => type === origin + '/ontology/EvidenceSource')) evidence.add(id);
              else entities.add(id);
            }
            if (byId.has(url)) {
              entities.add(url);
              if (new URL(url).origin !== origin && values(byId.get(url)['@type']).some(type => ['WebPage', 'CreativeWork', 'Article', 'ScholarlyArticle'].includes(type))) evidence.add(url);
            }
          }
          for (const child of n.childNodes ?? []) links(child);
        };
        links(node);
        const lang = language(node, page), headings = headingPath.filter(Boolean);
        const signature = JSON.stringify({htmlUrl, language: lang, headingPath: headings, text: content});
        const contentHash = hash(signature);
        if (!seen.has(contentHash)) {
          seen.add(contentHash);
          result.push({passageId: origin + '/clinical-passages.jsonl#passage-' + contentHash,
            sourceUrl, htmlUrl, htmlId: location.htmlId, language: lang, headingPath: headings, text: content,
            entityIds: [...entities].sort(), evidenceIds: [...evidence].sort(), citedUrls: [...linkedUrls].sort(),
            provenanceClass: 'first-party-authored', evidenceBasis: 'explicit-links-in-passage', sourceHashScope: 'normalized-passage-with-location-language-and-headings',
            sourceHashSha256: contentHash, textHashSha256: hash(content),
            reviewedBy: refs(page?.reviewedBy), lastReviewed: page?.lastReviewed?.['@value'] ?? page?.lastReviewed ?? null,
            datasetId: origin + '/graph.jsonld/dataset',
            version: byId.get(origin + '/graph.jsonld/dataset')?.version ?? null, edition: source.edition});
        }
      }
    }
    for (const child of node.childNodes ?? []) walk(child);
    if (scoped) {
      current = parentLocation;
      headingPath.splice(0, headingPath.length, ...parentHeadings);
    }
  }
  walk(parseFragment(authoredBody));
  return result;
}

/** Some focused disclosures intentionally omit surrounding Home paragraphs. Cite the delivered owner. */
export function bindClinicalPassagesToDocuments(source, passages, documents) {
  const origin = source.canonicalOrigin, home = origin + '/';
  const visible = new Map([...documents].map(([url, html]) => [url, normalize(text(parse(html)))]));
  const historicalRoute = '/historical-patient-origin-summary';
  const historicalHtml = documents.get(origin + historicalRoute);
  if (historicalHtml && !passages.some(row => row.sourceUrl === origin + historicalRoute)) {
    const article = node => node.tagName === 'article' ? node
      : (node.childNodes ?? []).map(article).find(Boolean);
    const historicalArticle = article(parse(historicalHtml));
    if (historicalArticle) passages = passages.concat(buildClinicalPassages(source,
      serializeOuter(historicalArticle), {path: historicalRoute, htmlId: historicalRoute.slice(1)}));
  }
  const seen = new Set();
  return passages.map(record => {
    if (visible.get(record.sourceUrl)?.includes(record.text)) return record;
    if (!visible.get(home)?.includes(record.text)) throw new Error('Authored passage is absent from delivered HTML: ' + record.htmlUrl);
    const sourceUrl = home, htmlUrl = home + '#' + record.htmlId;
    const sourceHashSha256 = hash(JSON.stringify({htmlUrl, language: record.language, headingPath: record.headingPath, text: record.text}));
    return {...record, sourceUrl, htmlUrl, sourceHashSha256,
      passageId: origin + '/clinical-passages.jsonl#passage-' + sourceHashSha256,
      entityIds: [...new Set(record.entityIds.filter(id => id !== record.sourceUrl + '#webpage').concat(origin + '/webpage'))].sort()};
  }).filter(record => {if (seen.has(record.passageId)) return false; seen.add(record.passageId); return true;});
}

/** Bind unambiguous delivered blocks to IDs in the actual HTML sent to readers. */
export function anchorClinicalPassages(passages, documents) {
  const sources = new Map();
  for (const [url, html] of documents) {
    // The full guide and its reader artifact share a content signature.
    if (new URL(url).pathname === '/') continue;
    const blocks = new Map(), ids = new Set(), edits = new Map();
    function visit(node) {
      const id = attr(node, 'id');
      if (id) ids.add(id);
      if (['template', 'nav', 'script', 'style'].includes(node.tagName)) return;
      if (['p', 'li', 'blockquote', 'figcaption'].includes(node.tagName) && node.sourceCodeLocation?.startTag) {
        const value = normalize(text(node));
        blocks.set(value, blocks.has(value) ? null : node);
      }
      for (const child of node.childNodes ?? []) visit(child);
    }
    visit(parse(html, {sourceCodeLocationInfo: true}));
    sources.set(url, {blocks, ids, edits});
  }
  const anchored = passages.map(record => {
    const source = sources.get(record.sourceUrl);
    const block = source?.blocks.get(record.text);
    if (!block) return record;
    const offset = block.sourceCodeLocation.startTag.startOffset + 1 + block.tagName.length;
    let htmlId = attr(block, 'id') ?? source.edits.get(offset);
    if (!htmlId) {
      htmlId = 'passage-' + record.textHashSha256.slice(0, 24);
      if (source.ids.has(htmlId)) throw new Error('Passage anchor collision: ' + record.sourceUrl + '#' + htmlId);
      source.ids.add(htmlId);
      source.edits.set(offset, htmlId);
    }
    if (htmlId === record.htmlId) return record;
    const htmlUrl = record.sourceUrl + '#' + htmlId;
    const sourceHashSha256 = hash(JSON.stringify({htmlUrl, language: record.language, headingPath: record.headingPath, text: record.text}));
    return {...record, htmlId, htmlUrl, sourceHashSha256,
      passageId: new URL('/clinical-passages.jsonl#passage-' + sourceHashSha256, record.sourceUrl).href};
  });
  for (const [url, {edits}] of sources) {
    if (!edits.size) continue;
    const html = documents.get(url), fragments = [];
    let last = 0;
    for (const [offset, id] of [...edits].sort(([a],[b]) => a-b)) {
      fragments.push(html.slice(last, offset), ' id="' + id + '"');
      last = offset;
    }
    documents.set(url, fragments.join('') + html.slice(last));
  }
  return anchored;
}
