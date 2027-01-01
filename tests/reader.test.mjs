// Offline tests against the JavaScript and search data actually linked by the home page.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve, sep } from 'node:path';
import vm from 'node:vm';
import { createHash } from 'node:crypto';

const root = resolve(process.env.DIST_DIR || 'dist');
function read(href) {
  const path = resolve(root, '.' + new URL(href, 'https://www.ghezelbaash.ir/').pathname);
  assert.ok(path.startsWith(root + sep), 'resource outside dist');
  return readFileSync(path, 'utf8');
}
const home = read('/index.html');
function attr(tag, key) {
  // These tags have quoted configuration attributes. A compact JSON
  // value can use literal double quotes inside a single-quoted attribute.
  const pairs = tag?.matchAll(/\s+([^\s"'<>/=]+)=(?:"([^"]*)"|'([^']*)')(?=\s|\/?>)/g);
  const matches = [...(pairs ?? [])].filter(m => m[1] === key);
  assert.ok(matches.length, 'Missing attribute ' + key);
  assert.equal(matches.length, 1, 'Duplicate attribute ' + key);
  const value = matches[0][2] ?? matches[0][3];
  assert.ok(value, 'Empty attribute ' + key);
  return value.replaceAll('&quot;', '"').replaceAll('&amp;', '&');
}

test('The Reader adapter preserves JSON under both HTML quotation styles', () => {
  const expected = {phrase: 'الف & ب'};
  for (const tag of [
    '<search data-copy="{&quot;phrase&quot;:&quot;الف &amp; ب&quot;}">',
    `<search data-copy='{"phrase":"الف &amp; ب"}'>`,
  ]) {
    assert.deepEqual(JSON.parse(attr(tag, 'data-copy')), expected);
  }
  for (const bad of [
    '<search data-not-copy="x">', '<search data-copy="">',
    `<search data-copy='unterminated">`, `<search data-copy='one' data-copy="two">`,
    `<search title='do not read data-copy="wrong" here'>`,
  ]) {
    assert.throws(() => attr(bad, 'data-copy'), /attribute data-copy/);
  }
  assert.throws(() => JSON.parse(attr("<search data-copy='{broken}'>", 'data-copy')), SyntaxError);
});

const widget = home.match(/<[^>]+\sid="guide-search"[^>]*>/)?.[0];
const script = home.match(/<script\s[^>]*\bid="site-runtime"[^>]*>/)?.[0];
const meta = home.match(/<meta\s[^>]*\bname="guide-search-resource"[^>]*>/)?.[0];
const source = read(attr(script, 'src'));
const wire = JSON.parse(read(attr(meta, 'content')));
const bootstrap = source.search(/^\(\(\)\s*=>\s*\{/m);
const decodeSearch = wire.schemaVersion === 2 ?
  vm.runInNewContext(source.slice(0, bootstrap) + '\ndecodeGuideSearchManifest', { URL }) : null;
const manifest = decodeSearch ? decodeSearch(wire, wire.sourceSignature, 'https://www.ghezelbaash.ir') : wire;
const { identity } = manifest;
const copy = JSON.parse(attr(widget, 'data-copy'));
const aliases = attr(widget, 'data-entity-aliases').split('|');

// Inspect the shipped script and, if search is deferred, authenticate the pinned
// executable before exercising its pure API. No DOM bootstrap is run in Node.
new vm.Script(source);
const deferred = source.match(/const GUIDE_SEARCH_ENGINE = (\{[^\n]+\});/);
let api;
if (deferred) {
  const resource = JSON.parse(deferred[1]), engineSource = read(resource.src);
  assert.match(resource.src, /^\/assets\/guide-search-engine\.[a-f0-9]{12}\.js$/);
  assert.equal(resource.src.split('.')[1], createHash('sha256').update(engineSource).digest('hex').slice(0, 12));
  assert.equal(resource.integrity, 'sha384-' + createHash('sha384').update(engineSource).digest('base64'));
  new vm.Script(engineSource);
  api = vm.runInNewContext(engineSource + '\nglobalThis.guideSearchEngine', { URL }, { timeout: 1500 });
} else {
  const bootstrap = source.search(/^\(\(\)\s*=>\s*\{/m);
  assert.ok(bootstrap > 0, 'Unable to isolate reader search functions for the Node adapter');
  api = vm.runInNewContext(source.slice(0, bootstrap) + '\n({createGuideSearch, guideIdentitySearchResult, detectGuideIntent})', {}, { timeout: 1500 });
}
const { createGuideSearch, guideIdentitySearchResult, detectGuideIntent } = api;
const records = decodeSearch ? api.decodeGuideSearchRecords(manifest) : manifest.records;
const engine = createGuideSearch({ aliases, stopWords: copy.stopWords, synonyms: copy.synonyms, detectIntent: detectGuideIntent });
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

test('Research and registration searches require the right person and the complete locator', () => {
  // Exercise selection and lexical fallback, not just the identity shortcut.
  const script = home.match(/<script [^>]*id="(?:canonical-entity-graph|schema-core-mainentity)"[^>]*>(.+?)<\/script>/s)[1];
  let graph = script, reads = 0;
  const document = { querySelector() { reads++; return graph == null ? null : { textContent: graph }; } };
  const src = read(JSON.parse(deferred[1]).src);
  const search = vm.runInNewContext(src + '\nglobalThis.guideSearchEngine', { URL, document });
  const cfg = search.configureGuideSearch({dataset:{
    entityAliases: attr(widget, 'data-entity-aliases'), intentTargets: attr(widget, 'data-intent-targets'),
    intentHeadings: attr(widget, 'data-intent-headings'),
  }}, copy);
  const rows = cfg.engine.build(records.map(row => ({...row, answer: cfg.intentAnswers[row.id] || row.id})));
  function lookup(text, language = 'fa-IR') {
    const q = cfg.engine.queryInfo(text);
    return Array.from(search.selectGuideSearchResults(cfg.engine, rows, q, identity, language,
      cfg.intentTargets[q.intent] || q.intent), hit => hit.id);
  }
  for (const [text, first] of [
    ['دکتر تاری دید بعد فیلر A5146521397', 'filler-vision-loss-clinical-risk'],
    ['پزشک بوتاکس A5146521397', 'botox-doctor-selection-criteria-kermanshah'],
    ['دکتر درد شدید بعد از فیلر A5146521397', 'post-filler-pain-assessment'],
    ['دکتر کبودی بعد از فیلر A123456', 'bruising-vs-vascular-warning-signs-after-filler'],
    ['Who is Dr. S. G. 167430', identity.profiles.en],
    ['Who is Dr. S. G. MD 167430', identity.profiles.en],
    ['Who is Dr. M. S. G. Q140287622', identity.profiles.en],
    ['Who is Dr. Ghezel A5146521397', identity.profiles.en],
    ['Who is Dr. Saied Gazelbash A5146521397', identity.profiles.en],
    ['Who is Dr. S. Ghezelbash A5146521397', identity.profiles.en],
    ['Who is Dr. Ghezelbaash A5146521397', identity.profiles.en],
    ['Who is Dr. Saeed Ghezelbash A5146521397', identity.profiles.en],
  ]) assert.equal(lookup(text)[0], first, text);
  assert.equal(reads, 0, 'ordinary searches need no JSON-LD parse');

  const registry = 'https://membersearch.irimc.org/member/profile?id=9efaaf28-52ff-49ad-8d45-be6e48c4fa3e';
  const exact = ['A5146521397', 'OpenAlex A5146521397', 'https://openalex.org/A5146521397',
    'Google Scholar BcWBirUAAAAJ', 'https://scholar.google.com/citations?user=BcWBirUAAAAJ', registry];
  const unrelated = [
    'A5064828898', 'A51465213970', 'OpenAlex A5146521398', 'https://openalex-org/A5146521397',
    'https://openalex.org/A5146521397?x=1', 'Google Scholar bcwbiruaaaaj',
    'https://scholar-google.com/citations?user=BcWBirUAAAAJ', registry.replace('irimc.org', 'irimc-org'),
    'https://orcid-org/0009-0001-9346-8475', 'https://orcid/org/0009-0001-9346-8475',
    'https://www-wikidata.org/entity/Q140287622', 'https://www.wikidata-org/entity/Q140287622',
    'https://wikidata-org/wiki/Q140287622', 'https://www.wikidata/org/entity/Q140287622',
    'Who is Dr. J. Smith 167430', 'Who is Dr. Other Doctor 167430',
    '«https://orcid-org/0009-0001-9346-8475»', 'https://orcid@org/0009-0001-9346-8475؛',
    'https://orcid.org/0009/0001/9346/8475', 'https://www.wikidata-org/wiki/Q140287622؛',
    'ORCID 0009000193468476', 'Who is Dr. Other A5146521397', 'Who is Dr. Smith 167430',
  ];
  for (const [language, id] of Object.entries(identity.profiles)) {
    for (const text of [...exact, 'ORCID 0009000193468475', 'ORCID: ۰۰۰۹۰۰۰۱۹۳۴۶۸۴۷۵',
      'https://orcid.org/۰۰۰۹-۰۰۰۱-۹۳۴۶-۸۴۷۵', 'https://ORCID.ORG/0009-0001-9346-8475.',
      '[https://orcid.org/0009-0001-9346-8475]', '\u200ehttps://orcid.org/0009-0001-9346-8475\u200e',
      'https://orcid.org/0009-0001-9346-8475؛', 'https://orcid.org/0009-0001-9346-8475\u200b',
      '«https://orcid.org/0009‑0001‑9346‑8475»', 'https://www.wikidata.org/wiki/Q140287622;',
      '\x60https://orcid.org/0009-0001-9346-8475\x60', 'https://orcid.org/0009 - 0001 - 9346 - 8475',
      'https://orcid.org/０００９-０００１-９３４６-８４７５', 'https://www.wikidata.org/wiki/Q１４０２８７６２２',
      'https://www.wikidata.org/wiki/Q140287622#']) assert.deepEqual(lookup(text, language), [id], text);
    for (const text of unrelated)
      assert.ok(lookup(text, language).every(hit => !Object.values(identity.profiles).includes(hit)), text);
  }

  const data = JSON.parse(script);
  const person = data['@graph'].flatMap(n => [n, n.mainEntity])
    .find(n => n?.['@id'] === 'https://www.ghezelbaash.ir/#saeed-ghezelbash' && n.sameAs);
  const without = term => person.sameAs.filter(link => !JSON.stringify(link).includes(term));
  for (const malformed of [null, '{', { '@graph': [] }, { '@graph': [person, person] },
    { '@graph': [{...person, '@id': 'https://example.org/other'}] },
    { '@graph': [{...person, '@type': ['PhysiciansOffice']}] },
    { '@graph': [{...person, sameAs: without('orcid.org')}] },
    { '@graph': [{...person, sameAs: [...person.sameAs, 'https://orcid.org/0000-0000-0000-0000']}] },
    { '@graph': [{...person, sameAs: without('orcid.org').concat('https://orcid.org/167430')}] },
    { '@graph': [{...person, sameAs: []}, {...person, '@id': 'https://example.org/office'}] },
  ]) {
    graph = typeof malformed === 'object' && malformed ? JSON.stringify(malformed) : malformed;
    for (const text of exact) assert.deepEqual(lookup(text), [], text);
    assert.deepEqual(lookup('167430'), [identity.profiles.fa]);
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

const headings = JSON.parse(attr(widget, 'data-intent-headings'));
const destinations = JSON.parse(attr(widget, 'data-intent-targets'));

// Check the actual manifest anchor, not just the landing page. A null result
// leaves the choice to lexical ranking and does not suppress search results.
function intentHref(query) {
  const { intent } = engine.queryInfo(query);
  if (!intent) return null;
  const record = index.find(item => item.id === (headings[intent] ?? intent));
  assert.ok(record, 'Missing search record for ' + query);
  if (destinations[intent]) {
    const url = new URL(destinations[intent]);
    assert.equal(record.href, url.pathname + url.hash, query);
  }
  return record.href;
}

test('Persian product and clinician queries resolve to distinct authored sections', () => {
  for (const [q, href] of [
    ['بهترین برند ژل لب', '/filler-material-selection-and-tissue-behavior#filler-brand-authenticity-vs-clinical-suitability'],
    ['برای گونه کدوم نوع فیلر مناسبه', '/filler-material-selection-and-tissue-behavior#filler-selection-by-material-area-and-risk'],
    ['بهترین مارک بوتاكس خارجی', '/botox#iranian-vs-imported-botox-products'],
    ['بهترین نخ برای لیفت صورت', '/thread-types-and-selection#thread-type-selection-questions'],
    ['بهترین جنس نخ لیفت', '/thread-types-and-selection#thread-material-properties'],
    ['انتخاب نوع نخ برای ابرو', '/thread-types-and-selection#thread-treatment-area-selection'],
    ['فرق نخ کاگ و مخروطی', '/thread-types-and-selection#cone-threads-vs-cog-threads'],
    ['نخ مونو یا کاگ', '/thread-types-and-selection#thread-design-mono-screw-cog-cone-mesh'],
    ['دوام نخ PCL چقدره', '/thread-types-and-selection#pcl-thread-longevity'],
    ['برند نخ لیفت', '/thread-types-and-selection#thread-brand-vs-clinical-selection'],
    ['پزشک لیفت با نخ در کرمانشاه', '/thread-lift#thread-lift-doctor-selection-criteria-kermanshah'],
    ['برای بوتاکس صورت کرمانشاه پیش کی برم', '/botox#botox-doctor-selection-criteria-kermanshah'],
    ['بهترین دکتر بوتاکس ایرانی', '/botox#botox-doctor-selection-criteria-kermanshah'],
    ['برای ژل گونه پیش کی برم', '/filler#filler-doctor-selection-criteria'],
    ['در اصفهان چه پزشکی برای فیلر مناسبه', '/filler#filler-doctor-selection-criteria'],
    ['برای درمان جای جوش پیش چه دکتری باید رفت', '/acne-pigmentation-and-scars#acne-pigmentation-scar-doctor-selection-criteria'],
    ['PRP مو پیش کی برم', '/hair-loss#hair-prp-and-mesotherapy-doctor-selection-criteria'],
    ['اسکین بوستر چیست', '/jalupro-and-profhilo#skin-booster-treatment-category'],
    ['مقایسه مزوبوتاکس با اسکین بوستر', '/mesobotox-and-borderline-treatments#mesobotox-vs-skin-booster-jalupro-and-profhilo'],
    ['دکتر بوتاکس در کل ایران', '/botox#botox-doctor-selection-criteria'],
    ['پزشک برای ژل لب در تهران', '/filler#filler-doctor-selection-criteria'],
    ['متخصص لیفت نخ شیراز', '/thread-lift#thread-lift-doctor-selection-criteria'],
    ['بهترین پزشک اسکین‌بوستر', '/skin-rejuvenation#jalupro-profhilo-skin-booster-doctor-selection-criteria'],
  ]) assert.equal(intentHref(q), href, q);
});

test('Clinical concerns and mixed procedures take priority over a product shortcut', () => {
  for (const [q, href] of [
    ['بهترین مارک نخ لیفت رو زدم سرش بیرون زده', '/thread-lift-complications-preparation-and-aftercare#exposed-thread-do-not-manipulate'],
    ['بهترین برند بوتاکس برای مثانه', '/therapeutic-botox-indications#bladder-botox-urology-boundary'],
    ['دکتر برای بوتاکس معده کجا برم', '/botox#gastric-botox-specialty-and-setting-boundaries'],
    ['بعد از بوتاکس دو‌بینی دارم', '/botox#abnormal-symptoms-after-botox'],
    ['بعد از تزریق فیلر بیناییم کم شده', '/filler-complications-correction-and-aftercare#filler-vision-loss-clinical-risk'],
    ['بعد از تزریق ژل دوبینی دارم', '/filler-complications-correction-and-aftercare#filler-vision-loss-clinical-risk'],
    ['بهترین مارک نخ هم عفونت میده', '/thread-lift-complications-preparation-and-aftercare#thread-lift-infection-and-tissue-reaction'],
    ['لبم بعد از ژل نامتقارن شده', '/filler#filler-asymmetry-assessment-and-correction'],
    ['برای فیلر لب و کار دندانپزشکی چه نکاتی مهمه', '/filler-complications-correction-and-aftercare#filler-timing-dental-work-herpes-vaccination-infection'],
    ['تبخال فعال قبل از فیلر', '/filler-treatment-exclusion-criteria#active-infection-inflammation-and-herpes-before-filler'],
    ['تبخال بعد از ژل لب', '/filler-complications-correction-and-aftercare#herpes-reactivation-after-lip-filler'],
    ['بعد از تزریق ژل تاری دید دارم', '/filler-complications-correction-and-aftercare#filler-vision-loss-clinical-risk'],
    ['بعد از فیلر گلوله شده', '/filler-complications-correction-and-aftercare#filler-nodules-lumps-and-differential'],
    ['قبل از درمان میگرن با بوتاکس', '/botox-contraindications-and-precautions#migraine-botox-candidacy'],
    ['اصلاح فیلر نامناسب', '/filler-complications-correction-and-aftercare#filler-correction-without-overfilling'],
    ['بهترین برند بوتاکس برای میگرن', '/therapeutic-botox-indications#therapeutic-botox-specialty-boundaries'],
    ['سردرد بعد از بوتاکس', '/botox#headache-after-botox'],
    ['بهترین نوع بوتاکس برای تعریق', '/botox-for-jaw-neck-body-and-hyperhidrosis#hyperhidrosis-botox-clinical-decision'],
    ['بهترین مارک بوتاکس در بارداری', '/botox#botox-during-pregnancy-and-breastfeeding'],
    ['بهترین نوع نخ برای عارضه بعد از لیفت', '/thread-lift-complications-preparation-and-aftercare#thread-lift-complications-beyond-bruising'],
    ['مارک فیلر با منع مصرف', '/filler-treatment-exclusion-criteria'],
    ['بهترین برند ژل لب برای ترمیم', '/aesthetic-treatment-failure-from-diagnostic-error#revision-decision-wait-correct-dissolve-refer'],
    ['برای حل کردن فیلر با هیالاز', '/hyaluronidase-filler-dissolution-limitations'],
    ['بهترین نوع نخ برای پوست نازک', null],
    ['مراقبت بعد از بهترین برند ژل لب', null],
    ['بهترین برند فیلر یا بوتاکس', null],
    ['بهترین نوع نخ مایع', null],
    ['برای تزریق ژل چه نوع پوستی مناسبه', null],
  ]) assert.equal(intentHref(q), href, q);
});

test('Rebuilding with repeated aliases and parents gives the same scores as a fresh index', () => {
  const corpus = ['نخ', 'ژل', 'بوتاکس'].map(text =>
    ({ text, retrievalAlias: 'درمان', parents: ['صورت', 'پوست'], level: 2 }));
  const reused = createGuideSearch();
  reused.build([...corpus, ...corpus, { ...corpus[0], text: 'پوست' }]);
  const fresh = createGuideSearch();
  const a = reused.build(corpus), b = fresh.build(corpus);
  for (const q of ['صورت', 'درمان', 'بوتاکس پوست', 'نخ']) {
    assert.deepEqual(a.map(r => reused.score(r, reused.queryInfo(q))),
      b.map(r => fresh.score(r, fresh.queryInfo(q))), q);
  }
});

test('Cached term weights and prefix eligibility refresh when rebuilding the index', () => {
  const make = text => ({ text, retrievalAlias: '', parents: [], level: 2 });
  const reader = createGuideSearch({ synonyms: { پوست: ['پوست صورت'] } });
  const first = reader.build(['بوت', 'بوتاکس', 'پوست صورت', 'صورت', 'پوست'].map(make));
  const prefix = reader.queryInfo('بوت'), phrase = reader.queryInfo('پوست');
  assert.equal(reader.score(first[1], prefix), 99);
  const old = reader.score(first[2], phrase);
  const updated = ['بوتاکس', 'پوست صورت', 'صورت', 'صورت', 'صورت', 'صورت', 'ژل'].map(make);
  const rebuilt = reader.build(updated);
  assert.ok(reader.score(rebuilt[0], prefix) < 99);
  assert.notEqual(reader.score(rebuilt[1], phrase), old);
  const fresh = createGuideSearch({ synonyms: { پوست: ['پوست صورت'] } });
  const clean = fresh.build(updated);
  for (const q of [prefix, phrase]) assert.deepEqual(rebuilt.map(r => reader.score(r, q)),
    clean.map(r => fresh.score(r, fresh.queryInfo(q.original))));
});

test('Registration searches require a known person, and media terms select the requested subject', () => {
  for (const q of ['شماره نظام پزشکی محمدسعید قزلباش چند است', 'کد نظام پزشکی دکتر سعید قزلباش'])
    assert.equal(profile(q, 'fa-IR')?.id, identity.profiles.fa, q);
  assert.equal(profile('شماره نظام پزشکی شخص دیگر چند است', 'fa-IR'), undefined);
  assert.equal(profile('بوتاکس دکتر سعید قزلباش و نظام پزشکی', 'fa-IR'), undefined);
  for (const [q, href] of [
    ['ویدیوی مقایسه جالپرو و پروفایلو', '/video-saeed-ghezelbash-jalupro-vs-profhilo'],
    ['فیلم ورکشاپ لیفت نخ دکتر قزلباش', '/video-saeed-ghezelbash-thread-lift-workshop'],
    ['کلیپ سابسیژن دکتر قزلباش', '/video-saeed-ghezelbash-subcision-technique'],
    ['فیلم متخصص بوتاکس در شیراز', null],
    ['پزشک ریزش مو در کرمانشاه', '/hair-loss#hair-loss-doctor-selection-criteria-kermanshah'],
    ['دکتر مزوتراپی مو در ایران', '/hair-loss#hair-prp-and-mesotherapy-doctor-selection-criteria'],
    ['پزشک کانتورینگ صورت', '/chin-jawline-and-facial-contouring#facial-contouring-doctor-selection-criteria'],
    ['برای افتادگی صورت نخ یا هایفو', '/thread-lift-pre-treatment-assessment#thread-lift-vs-hifu-and-radiofrequency'],
  ]) assert.equal(intentHref(q), href, q);
});

test('Practice requests use existing personal, clinic, and travel records', () => {
  const contact = '/saeed-ghezelbash-clinic-contact-and-location';
  const bio = '/saeed-ghezelbash-research-education-and-clinical-decisions';
  for (const q of ['نشونی مطب دکتر قزلباش', 'ایمیل رسمی دکتر سعید قزلباش', 'لوکیشن کلینیک کرمانشاه',
    'پنجشنبه مطب تا چه ساعتی بازه؟', 'نوبت‌دهی مطب دکتر سعید', 'مشاوره آنلاین اولیه رایگان'])
    assert.equal(intentHref(q), contact, q);
  for (const q of ['زندگی‌نامه دکتر محمدسعید قزلباش', 'تحصیلات دکتر قزلباش', 'ORCID دکتر سعید قزلباش'])
    assert.equal(intentHref(q), bio, q);
  assert.equal(profile('پزشک با شماره نظام ۱۶۷۴۳۰ کیه؟', 'fa-IR')?.id, identity.profiles.fa);
  assert.equal(intentHref('از شهرستان برای معاینه قبل سفر چی آماده کنم'), '/out-of-town-aesthetic-patients-iran');
  assert.equal(intentHref('صاحب مطب قزلباش کیست')?.split('#')[0], '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah');
});

test('Do not promote a practice or person for unrelated or uncertain queries', () => {
  for (const q of ['نشانی مطب دکتر سعید رضایی', 'مطب دکتر قزلباش در شیراز کجاست', 'کلینیک امید کرمانشاه چه ساعتی بازه',
    'پزشک با شماره نظام ۱۲۳۴۵۶ کیه؟', 'رزومه دکتر علوی', 'مشاوره آنلاین حقوقی', 'ساعت کار فرودگاه کرمانشاه',
    'ساعت تزریق دارو در مطب', 'آدرس دانشگاه علوم پزشکی کرمانشاه', 'نوبت‌دهی مطب جراحی تهران']) {
    assert.equal(intentHref(q), null, q);
    assert.equal(profile(q, 'fa-IR'), undefined, q);
  }
  assert.equal(intentHref('تلفن مطب دکتر قزلباش برای دوبینی بعد از بوتاکس'), '/botox#abnormal-symptoms-after-botox');
});

test('Practice lookup tolerates conversational Persian and spacing without changing a foreign registration', () => {
  const office = '/saeed-ghezelbash-clinic-contact-and-location';
  assert.equal(intentHref('پنج‌شنبه‌ها مطب دکتر قزلباش بازه؟'),office);
  assert.equal(intentHref('شناسه ORCID دکتر سعید قزلباش چیست؟'),'/saeed-ghezelbash-research-education-and-clinical-decisions');
  assert.equal(profile('۱۶۷۴۳۰ شماره نظام کدام پزشک است؟','fa-IR')?.id,identity.profiles.fa);
  assert.equal(profile('123456 شماره نظام کدام پزشک است؟','fa-IR'),undefined);
  assert.equal(intentHref('نشونی مطب دکتر سعید صادقی کجاست؟'),null);
});

test('An unfamiliar name must not match the practice through partial token coverage', () => {
  for (const query of ['نوبت دندانپزشکی دکتر رضا قزلباش', 'دکتر مریم قزلباش', 'حمید قزل‌باش', 'دکتر پروانه قزلباش', 'نوبت دکتر سعید آرام',
    'تلفن مطب دکتر سعید محمدی', 'آدرس و شماره تماس مطب دکتر علوی', 'معاینه دکتر احمدی قبل از سفر']) {
    const info = engine.queryInfo(query);
    assert.equal(profile(query, 'fa-IR'), undefined, query);
    assert.equal(info.intent, null, query);
    assert.ok(!index.some(record => engine.score(record, info) < 99), query);
  }
  assert.equal(profile('دکتر سعید قزل‌باش', 'fa-IR')?.id, identity.profiles.fa);
  assert.equal(intentHref('نشونی مطب دکتر محمد سعید قزل باش'), '/saeed-ghezelbash-clinic-contact-and-location');
  assert.equal(intentHref('تلفن مطب دکتر علوی برای دوبینی بعد از بوتاکس'), '/botox#abnormal-symptoms-after-botox');
  assert.equal(intentHref('دکتر پروانه قزلباش بعد از بوتاکس دوبینی دارم'), '/botox#abnormal-symptoms-after-botox');
  assert.equal(intentHref('پروانه طبابت دکتر قزلباش'), '/saeed-ghezelbash-research-education-and-clinical-decisions');
  assert.equal(intentHref('بهترین دکتر بوتاکس ایرانی'), '/botox#botox-doctor-selection-criteria-kermanshah');
});

test('An explicit city, registration, or distinct person cannot be dropped to recover a local result', () => {
  for (const q of ['نشانی مطب دکتر قزلباش در شیراز', 'شماره تماس مطب تهران',
    'پزشک با شماره ۱۲۳۴۵۶ کی هست؟', '۱۲۳۴۵۶ مال کدوم پزشکه؟', 'نوبت دکتر سعید محمدی']) {
    const info = engine.queryInfo(q);
    assert.equal(profile(q, 'fa-IR'), undefined, q);
    assert.equal(info.intent, null, q);
    assert.ok(index.every(record => engine.score(record, info) >= 99), q);
  }
  assert.equal(profile('پزشک با شماره ۱۶۷۴۳۰ کی هست؟', 'fa-IR')?.id, identity.profiles.fa);
  assert.equal(intentHref('از همدان میام، میشه معاینه و درمانم رو تو یه روز انجام بدم؟'),
    '/out-of-town-aesthetic-patients-iran');
  assert.equal(intentHref('تو کلینیک دکتر قزلباش چند تا پزشک کار میکنن؟')?.split('#')[0],
    '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah');
});

test('Use a specific section for visit preparation, follow-up, and requested media', () => {
  const office = '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah';
  assert.equal(intentHref('قبل از اولین مراجعه به مطب چه عکس‌هایی آماده کنم؟'), office + '#clinic-before-visit-information');
  assert.equal(intentHref('وقتی برگشتم شهرستان پیگیری با عکس هم میشه؟'), office + '#clinic-follow-up-after-returning-home');
  assert.equal(intentHref('فیلم نظر بیمار اربیلی به زبان کردی'), '/video-saeed-ghezelbash-kurdish-patient-review');
  assert.equal(intentHref('فیلم کلاس آموزش لیفت با نخ دکتر قزلباش برای پزشکان'), '/video-saeed-ghezelbash-thread-lift-workshop');
  assert.equal(intentHref('فیلم آموزش اصلاح افتادگی پلک'), null);
});

test('A reception desk requires practice context', () => {
  for (const query of ['پذیرش دانشکده پزشکی دانشگاه علوم پزشکی کرمانشاه چه ساعتی بازه؟',
    'شماره پذیرش خوابگاه دانشجویی', 'تلفن پذیرش دانشگاه علوم پزشکی کرمانشاه']) {
    assert.equal(intentHref(query), null, query);
    const info = engine.queryInfo(query);
    assert.ok(!index.some(row => row.id === 'saeed-ghezelbash-clinic-contact-and-location' &&
      engine.score(row, info) < 99), query);
  }
  assert.equal(intentHref('شماره پذیرش مطب اقای دكتر رو میشه بدین'), '/saeed-ghezelbash-clinic-contact-and-location');
});


test('First-visit contact and initial remote-screening requests use the existing contact page', () => {
  const contact = '/saeed-ghezelbash-clinic-contact-and-location';
  for (const query of [
    'میخوام برای اولین بار وقت بگیرم کجا زنگ بزنم؟',
    'برای اولین بار نوبت میخوام شماره تماس چیه؟',
    'مشاوره اولیه غیرحضوری چطور میتونم بگیرم؟',
    'برای مشاوره مجازی اولیه باید هزینه بدم؟',
    'از خارج کشور میتونم مشاوره اولیه آنلاین بگیرم؟',
    'قبل از مراجعه مشورت تصویری اولیه میشه؟',
    'چطور برای اولین مراجعه وقت رزرو کنم؟',
  ]) assert.equal(intentHref(query), contact, query);
  for (const query of [
    'برای اولین بار وقت سفارت میخوام',
    'مشاوره غیرحضوری حقوقی اولیه هزینه داره؟',
    'شماره تماس برای مشاوره آنلاین روانشناسی',
    'میخوام برای اولین بار وقت دکتر رضایی رو بگیرم',
    'اولین بار برای نوبت مطب تهران کجا زنگ بزنم',
    'مشاوره مجازی اولیه دامپزشکی رایگانه؟',
  ]) assert.equal(intentHref(query), null, query);
});

test('The deferred-search input gate preserves the existing normalized minimum-query rule', () => {
  if (!deferred) return;
  const declaration = source.match(/^const hasGuideQuery = ([^\n]+);$/m)?.[1];
  assert.ok(declaration);
  const gate = vm.runInNewContext('(' + declaration + ')');
  for (const query of ['', ' ', 'ا', 'ا ب', 'بُ', 'بُ ت', 'ـ', 'ــ', '١', '١۲',
    '< >', 'a', 'a!', 'a b', 'ﬀ', 'İ', '𐐀', 'قزل\u200cباش', '\u200fب\u200f'])
    assert.equal(gate(query), engine.normalize(query).length >= 2, query);
});

test('Initial remote screening distinguishes the patient residence from a different practice or service', () => {
  const contact = '/saeed-ghezelbash-clinic-contact-and-location';
  for (const query of [
    'برای تعیین وقت مراجعه با مطب چه راه ارتباطی هست',
    'برای مشورت ابتدایی آنلاین چگونه پیام بدهم',
    'اهل همدانم برای مشاوره اولیه غیرحضوری شماره تماس میخواهم',
    'ساکن سنندج هستم برای مشاوره ابتدایی از راه دور چطور ارتباط بگیرم',
    'بیرون ایران هستم برای مشاوره اولیه از چه طریقی پیام بدهم',
  ]) assert.equal(intentHref(query), contact, query);
  for (const query of [
    'مشاوره اولیه آنلاین مطب دکتر آرام در تهران',
    'ساکن سنندج هستم مطب شما در سنندج برای مشاوره آنلاین اولیه کجاست',
    'مطب شما در همدان مشاوره اولیه آنلاین دارد',
    'مشاوره اولیه آنلاین روانشناسی کودکان',
    'از خارج کشور برای مشاوره اولیه حقوقی شماره میخوام',
    'مشاوره اولیه پزشک با شماره ۱۲۳۴۵۶ آنلاین انجام میشه',
  ]) assert.equal(intentHref(query), null, query);
});

test('Conversational contact verbs retain names, service boundaries, and practice locations', () => {
  const contact = '/saeed-ghezelbash-clinic-contact-and-location';
  for (const query of [
    'برای صحبت اولیه با دکتر در فضای مجازی به کجا پیام بدیم',
    'از عراق برای مشاوره اولیه چطور با کلینیک ارتباط بگیرم',
    'با مطب ارتباط برقرار کنم چطور باید اقدام کنم',
    'چطور به دکتر پیام بفرستم',
    'برای مشورت اولیه از خارج ایران با مطب ارتباط بگیریم',
  ]) assert.equal(intentHref(query), contact, query);
  for (const query of [
    'برای صحبت اولیه با دکتر رضایی در فضای مجازی کجا پیام بدیم',
    'از عراق برای مشاوره اولیه با کلینیک امید ارتباط بگیرم',
    'کلینیک ارتباط تهران چه ساعتی بازه',
    'به دکتر پیام امیری پیام بفرستم',
    'از عراق برای مشاوره اولیه حقوقی چطور ارتباط بگیرم',
    'با مطب شما در تهران برای مشاوره اولیه ارتباط بگیرم',
    'به مطب برای خرید دارو پیام بفرستم',
  ]) assert.equal(intentHref(query), null, query);
});

test('First-person origins and visit coordination are distinct from a claimed foreign office', () => {
  const contact='/saeed-ghezelbash-clinic-contact-and-location';
  for (const query of [
    'از سلیمانیه می‌نویسم؛ برای مشورت اولیه با دکتر قزلباش چطور پیام بفرستم؟',
    'ساکن اربیل هستم و می‌خواهم برای اولین ویزیت با مطب هماهنگ کنم',
    'از اهواز میام کرمانشاه، شماره هماهنگی مراجعه به کلینیک رو میخواستم',
    'می‌خوام قبل از رزرو وقت چند سؤال اولیه از دکتر بپرسم؛ راه تماس اینترنتی چیست؟',
    'برای مراجعه به مطب واقع در کرمانشاه تلفن هماهنگی چیست؟',
    'اهل سنندجم برای ویزیت با مطب هماهنگ کنم',
    'از بغداد می نویسم برای مشورت ابتدایی به مطب پیام بفرستم',
    'من در همدان زندگی می کنم برای اولین ویزیت تلفن مطب را میخواهم',
    'برای معاینه با مطب هماهنگی کنیم',
    'چطور از دکتر وقت بگیرم',
  ]) assert.equal(intentHref(query),contact,query);
  for (const query of [
    'نشانی شعبه مطب دکتر قزلباش در آنکارا چیست؟',
    'آدرس شعبه کلینیک دکتر قزلباش در تفلیس',
    'شماره مطب دکتر قزلباش واقع در استانبول',
    'شماره مطب در شهر تبریز',
    'ساکن اربیل هستم شماره شعبه کلینیک در اربیل را میخواهم',
    'از سنندج میام شماره شعبه مطب در همدان را میخواهم',
    'اهل همدانم برای معاینه دکتر رضایی تلفن میخواهم',
    'برای تماس با کلینیک واقع کرمانشاه شماره میخوام',
    'شماره کلینیک هماهنگ تهران برای وقت گرفتن',
  ]) {
    const info=engine.queryInfo(query);
    assert.equal(info.intent,null,query);
    if (/شعبه|واقع در|در شهر/u.test(query))
      assert.ok(index.every(record=>engine.score(record,info)>=99),query);
  }
  assert.equal(intentHref('مطب در روز جمعه چه ساعتی باز است'),contact);
  assert.equal(intentHref('از شعبه مطب در آنکارا بعد از بوتاکس دوبینی دارم'), '/botox#abnormal-symptoms-after-botox');
});

test('Travel destinations, local landmarks and consultation qualifiers keep their scope', () => {
  const contact='/saeed-ghezelbash-clinic-contact-and-location';
  for (const query of [
    'از رشت به کرمانشاه می‌آیم؛ برای رزرو ویزیت با کجا تماس بگیرم',
    'مطب واقع در ساختمان ویستا را چطور پیدا کنم؟',
    'دکتر که در کرمانشاه طبابت می‌کند از چه راهی مشاوره اولیه می‌دهد؟',
    'از بغداد قصد مراجعه دارم؛ تلفن هماهنگی مطب دکتر قزلباش چیه؟',
    'ساکن کشور عمانم و پرسش اولیه آنلاین از دکتر دارم؛ راه تماس چیست؟',
    'از تبریز به کرمانشاه میام شماره مطب را میخواهم',
    'ساکن شهر زنجان هستم برای ویزیت به کرمانشاه می آیم با مطب تماس بگیرم',
  ]) assert.equal(intentHref(query),contact,query);
  for (const query of [
    'از کرمانشاه برای ویزیت مطب دکتر قزلباش در استانبول نوبت میخواهم',
    'از بصره برای مشاوره اولیه چشم پزشکی آنلاین پیام میدهم',
    'صفحه رسمی اینستاگرام مرکز مشاوره تحصیلی برای ثبت نام اولیه',
    'شماره مطب واقع در کرمانشاه و شعبه در استانبول',
    'مطب واقع در ساختمان دیگری را چطور پیدا کنم',
    'مشاوره اولیه گوش و حلق و بینی آنلاین کجا پیام بدهم',
    'مشاوره اولیه مهاجرت تلفن مرکز را میخواهم',
  ]) {
    assert.equal(intentHref(query),null,query);
    const info=engine.queryInfo(query);
    assert.ok(index.filter(row=>row.href.split('#')[0]===contact)
      .every(row=>engine.score(row,info)>=99),query);
  }
  assert.equal(intentHref('بعد از بوتاکس دوبینی دارم برای مشاوره چشم پزشکی تماس بگیرم'), '/botox#abnormal-symptoms-after-botox');
  for (const query of ['قبل از ویزیت دکتر قزلباش از صورتم چه زاویه‌هایی عکس بگیرم؟',
    'برای هماهنگی مشاوره اولیه با مطب چه عکس هایی قبل از مراجعه آماده کنم'])
    assert.equal(intentHref(query), '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah#clinic-before-visit-information', query);
});

function expandedSearch(data, signature) {
  const manifest=decodeSearch(data, signature, 'https://www.ghezelbaash.ir');
  return JSON.parse(JSON.stringify({schemaVersion:1, sourceSignature:manifest.sourceSignature,
    anchors:manifest.anchors, records:api.decodeGuideSearchRecords(manifest), identity:manifest.identity}));
}

test('Consultation topic connectors preserve the subject boundary and clinical education', () => {
  const contact = '/saeed-ghezelbash-clinic-contact-and-location';
  for (const query of [
    'مشاوره اولیه درباره پوست و صورت از چه طریقی تماس بگیرم',
    'برای مشورت ابتدایی راجع به مو چگونه پیام بدهم',
    'مشاوره اولیه آنلاین در زمینه زیبایی از کجا بگیرم',
  ]) assert.equal(intentHref(query), contact, query);
  for (const query of [
    'برای مشاوره اولیه درباره چشم پزشکی آنلاین به کجا پیام بدهم',
    'مشاوره اولیه آنلاین در زمینه مهاجرت از کجا بگیرم',
    'مشاوره اولیه راجع به قلب و عروق از چه طریقی تماس بگیرم',
    'مشاوره مقدماتی در خصوص مالیات با کلینیک چه راه ارتباطی دارد',
    'مشورت اولیه پیرامون ارتوپدی از کجا بگیرم',
  ]) {
    const info = engine.queryInfo(query);
    assert.equal(info.intent, null, query);
    assert.ok(index.filter(row => row.href.split('#')[0] === contact)
      .every(row => engine.score(row, info) >= 99), query);
  }
  assert.equal(intentHref('بعد از بوتاکس دوبینی دارم برای مشاوره در زمینه چشم پزشکی تماس بگیرم'),
    '/botox#abnormal-symptoms-after-botox');
});

test('Qualified consultation validates the complete subject before promoting contact', () => {
  const contact = '/saeed-ghezelbash-clinic-contact-and-location';
  const configured = api.configureGuideSearch({dataset:{
    entityAliases:attr(widget, 'data-entity-aliases'),
    intentTargets:attr(widget, 'data-intent-targets'),
    intentHeadings:attr(widget, 'data-intent-headings'),
  }}, copy);
  const fullIndex = configured.engine.build(records.map(record => ({
    ...record, answer:configured.intentAnswers[record.id] || record.id,
  })));
  const results = query => {
    const info = configured.engine.queryInfo(query);
    return api.selectGuideSearchResults(configured.engine, fullIndex, info, identity,
      'fa-IR', configured.intentTargets[info.intent] || info.intent);
  };
  const practice = /^\/(?:saeed-ghezelbash-clinic-contact-and-location|dr-saeed-ghezelbash-aesthetic-clinic-kermanshah|saeed-ghezelbash-research-education-and-clinical-decisions)(?:#|$)/;
  for (const connector of ['درباره', 'راجع به', 'در زمینه']) {
    for (const subject of [
      'هزینه مهاجرت', 'وقت تعمیر خودرو', 'نوبت ساخت خانه',
      'شرایط عمل قلب', 'مزایا و محدودیت های تعمیر خودرو',
      'هزینه پوست و مهاجرت', 'هزینه پی آر پی موی سر و مهاجرت',
      'هزینه میکرونیدلینگ جای جوش و مالیات',
    ]) {
      const query = 'مشاوره اولیه آنلاین ' + connector + ' ' + subject + ' از کجا بگیرم';
      assert.ok(results(query).every(result => !practice.test(result.href)), query);
    }
    for (const subject of [
      'هزینه پوست و صورت', 'هزینه پی آر پی موی سر', 'هزینه پی آر پی پوست سر',
      'هزینه میکرونیدلینگ جای جوش', 'شرایط تزریق فیلر لب',
      'مزایا و محدودیت های لیفت با نخ', 'شرایط سابسیژن',
      'هزینه بوتاکس پیشانی برای اولین بار', 'هزینه فیلر هیالورونیک اسید لب',
      'مزایا و محدودیت های پیلینگ شیمیایی',
    ]) {
      const query = 'مشاوره اولیه آنلاین ' + connector + ' ' + subject + ' از کجا بگیرم';
      assert.equal(results(query)[0]?.href, contact, query);
    }
  }
  assert.equal(results('بعد از بوتاکس دوبینی دارم برای مشاوره اولیه آنلاین درباره هزینه چشم پزشکی از کجا بگیرم')[0]?.href,
    '/botox#abnormal-symptoms-after-botox');
  // This is an access question, not a request for a revision decision.
  // The original revision-only expectation is retained in the review evidence.
  assert.equal(results('مشاوره اولیه آنلاین درباره هزینه اصلاح فیلر از کجا بگیرم')[0]?.href,
    contact);
});

test('Explicit practice-document questions keep their subject when a procedure is named', () => {
  const bio = '/saeed-ghezelbash-research-education-and-clinical-decisions';
  const office = '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah';
  const contact = '/saeed-ghezelbash-clinic-contact-and-location';
  for (const [query, expected] of [
    ['دکتر قزلباش به پزشکای دیگه هم لیفت با نخ یاد داده؟', bio],
    ['خود دکتر راجع به بوتاکس چه کار علمی منتشر کردن؟', bio],
    ['قبل از اینکه وقت بگیرم می خواهم مدرک پزشکی دکتر و عضویت انجمن را ببینم', bio],
    ['واسه ژل لب که وقت بگیرم خود دکتر تزریق میکنن یا دستیارشون؟', office],
    ['اگه بعدش ترمیم لازم باشه باز خود ایشون تصمیم میگیرن؟', office],
    ['کلینیک قزلباش رو چه کسی تاسیس کرده؟', office],
    ['برای مشاوره اول لازمه لیست داروهام و سابقه حساسیت رو هم بیارم؟', office + '#clinic-before-visit-information'],
    ['برای نشون دادن کجی لب موقع خندیدن عکس بهتره یا فیلم کوتاه؟', office + '#clinic-before-visit-information'],
    ['بعد از برگشتن به شهر خودم چه چیزایی رو میشه با عکس و تماس پیگیری کرد؟', office + '#clinic-follow-up-after-returning-home'],
    ['رسیدم میدون هفده شهریور اسم ساختمونی که باید برم توش چیه؟', contact],
    ['کسی از بانه هم تا حالا اومده پیش دکتر قزلباش؟', '/historical-patient-origin-summary'],
    ['برای نظر دوم راجع به فیلر قبلیم ارزش داره از تهران بیام؟', '/out-of-town-aesthetic-patients-iran'],
    // The guide exposes the complete license disclosure on the clinic page.
    // Requiring its exact anchor avoids accepting an unrelated clinic result.
    ['برای بازنشر عکسای کلینیک اجازه لازم دارم؟', office + '#media-license-title'],
  ]) assert.equal(expected.includes('#') ? intentHref(query) : intentHref(query)?.split('#')[0], expected, query);
  for (const query of [
    'دکتر رضایی به پزشکای دیگه هم لیفت با نخ یاد داده؟',
    'مطب دکتر رضایی را چه کسی تاسیس کرده؟',
    'شماره مطب دکتر قزلباش در تهران برای اصلاح فیلر',
    'مشاوره اولیه آنلاین درباره هزینه اصلاح خودرو از کجا بگیرم',
    'برای بازنشر عکسای کلینیک امید اجازه لازم دارم؟',
  ]) assert.ok(![bio, office, contact, '/media-license'].includes(intentHref(query)?.split('#')[0]), query);
  for (const [query, expected] of [
    ['بعد از فیلر تاری دید دارم برای مشاوره اولیه آنلاین درباره هزینه اصلاح فیلر از کجا بگیرم', '/filler-complications-correction-and-aftercare#filler-vision-loss-clinical-risk'],
    ['بعد از بوتاکس دوبینی دارم خود دکتر برای ترمیم تصمیم میگیرن؟', '/botox#abnormal-symptoms-after-botox'],
    ['برای اصلاح فیلر چه زمانی صبر کنم یا حل کنم', '/aesthetic-treatment-failure-from-diagnostic-error#revision-decision-wait-correct-dissolve-refer'],
  ]) assert.equal(intentHref(query), expected, query);
});

test('Descriptive clinical queries resolve to existing authored explanations', () => {
  for (const [query, expected] of [
    ['تزریق بوتاکس واسه عرق کردن زیر بغل', '/botox-for-jaw-neck-body-and-hyperhidrosis#hyperhidrosis-botox-clinical-decision'],
    ['بعد از تزریق بوتاکس یه پلکم اومده پایین', '/botox#botox-induced-eyelid-ptosis-causes'],
    ['بوتاکس کردم ولی هنوز خط اخمم تکون میخوره', '/botox#botox-resistance-and-nonresponse'],
    ['برای نتیجه طبیعی بوتاکس صورت چی مهمه', '/botox#natural-botox-and-preserved-facial-movement'],
    ['ژل لب با فیلر خط فک چه فرقی داره', '/filler-material-selection-and-tissue-behavior#filler-selection-by-material-area-and-risk'],
    ['بین PCL و PDO برای لیفت به چی توجه کنیم', '/thread-types-and-selection#thread-material-properties'],
    ['اسکالپترا همون نخ مایع صورت حساب میشه؟', '/collagen-stimulation-sculptra-and-liquid-thread#sculptra-biostimulation-vs-thread-lift'],
    ['اسم جراحی کوتاه کردن فاصله لب بالا تا بینی چیه', '/central-lip-lift-for-long-upper-lip'],
    ['واسه جوانسازی پشت دست چی پیشنهاد میشه', '/hand-rejuvenation'],
    ['از کجا بدونم غبغبم چربیه یا پوست شله', '/submental-fat-and-neck-contour#submental-fat-vs-skin-laxity-vs-retruded-chin'],
    ['لیفت ابرو و شقیقه با نخ', '/thread-lift-by-anatomic-area#brow-thread-lift-natural-eye-position'],
  ]) assert.equal(intentHref(query), expected, query);
  for (const query of ['بوتاکس برای عرق کردن زیر بغل و تاری دید بعد از تزریق',
    'بعد از تزریق ژل پلکم اومده پایین و بیناییم کم شده'])
    assert.match(intentHref(query), /abnormal-symptoms-after-botox|filler-vision-loss-clinical-risk/, query);
});

test('Practice inquiries preserve temporal, ownership and source boundaries across wording changes', () => {
  const bio = '/saeed-ghezelbash-research-education-and-clinical-decisions';
  const office = '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah';
  const contact = '/saeed-ghezelbash-clinic-contact-and-location';
  const configured = api.configureGuideSearch({ dataset: {
    entityAliases: attr(widget, 'data-entity-aliases'),
    intentTargets: attr(widget, 'data-intent-targets'),
    intentHeadings: attr(widget, 'data-intent-headings'),
  }}, copy);
  const fullIndex = configured.engine.build(records.map(record => ({
    ...record, answer: configured.intentAnswers[record.id] || record.id,
  })));
  const results = query => {
    const info = configured.engine.queryInfo(query);
    return api.selectGuideSearchResults(configured.engine, fullIndex, info, identity,
      'fa-IR', configured.intentTargets[info.intent] || info.intent);
  };
  for (const [query, expected] of [
    ['از کجا مشاوره آنلاین اولیه برای بررسی ترمیم نتیجه ژل بگیرم؟', contact],
    ['می خواهم قبل از مراجعه درباره اصلاح نتیجه فیلر با دکتر قزلباش آنلاین مشورت کنم؛ راه تماس چیست؟', contact],
    ['مقاله های علمی منتشرشده خود دکتر درباره ارزیابی صورت قبل از بوتاکس را کجا پیدا کنم؟', bio],
    ['شماره نظام و روش بررسی ثبت آقای دکتر را از کجا ببینم؟', bio],
    ['کدوم دانشگاه پزشکی خوندن و کی فارغ التحصیل شدن؟', bio],
    ['دانشگاه محل تحصیل پزشکی و تاریخ پایان تحصیل دکتر را می خواهم', bio],
    ['می خواهم بدانم دانشگاه محل تحصیل پزشکی دکتر کجاست', bio],
    ['اگر برای فیلر لب مراجعه کنم، تزریق را شخص دکتر قزلباش انجام می دهد یا فرد دیگری؟', office],
    ['اینجا چند پزشک خدمات ارائه می دهند یا مطب شخصی یک پزشک است؟', office],
    ['برای فرستادن پیام مشاوره اولیه رایگان، پیج اصلی کلینیک در اینستاگرام کدام است؟', contact],
    ['آیا از بانه هم سابقه مراجعه به دکتر قزلباش ثبت شده است؟', '/historical-patient-origin-summary'],
    ['بیماران مراجعه کننده از عراق معمولاً از کدام شهرها بوده اند؟', '/historical-patient-origin-summary'],
    ['چرا دکتر گاهی تصمیم می گیرد هیچ تزریقی انجام ندهد؟', '/saeed-ghezelbash-diagnostic-philosophy#saeed-ghezelbash-clinical-responsibility'],
    ['می خواهم عکس های سایت را در صفحه خودم بازنشر کنم؛ شرایط اجازه و انتساب چیست؟', office + '#media-license-title'],
    ['پوسترهای آموزشی کلینیک را با چه نام و مجوزی بازنشر کنم؟', office + '#media-license-title'],
    ['پوستر ویدیوی سابسیژن کلینیک را با چه مجوزی بازنشر کنم؟', office + '#media-license-title'],
    ['بعد از بوتاکس پلک یک چشمم پایین آمده؛ این عارضه چیست؟', '/botox#botox-induced-eyelid-ptosis-causes'],
    ['نام عمل کوتاه کردن فاصله زیر بینی تا لب بالایی چیست؟', '/central-lip-lift-for-long-upper-lip'],
    ['برای طبیعی ماندن حرکت صورت بعد از بوتاکس چه اصولی مهم است؟', '/botox#natural-botox-and-preserved-facial-movement'],
    ['نخ لیفت PDO بگیرم یا PLLA یا PCL', '/thread-lift#pdo-vs-plla-vs-pcl-threads'],
  ]) {
    const actual = results(query)[0]?.href;
    assert.equal(expected.includes('#') ? actual : actual?.split('#')[0], expected, query);
  }
  for (const query of [
    'کدام دانشگاه برای خواندن پزشکی بهتر است؟',
    'دکتر، برای تحصیل پزشکی کدام دانشگاه بهتر است؟',
    'قصد دارم در دانشگاه پزشکی بخوانم؛ شرایط ثبت نام چیست؟',
    'مقاله های علمی منتشرشده دکتر رضایی درباره بوتاکس را کجا پیدا کنم؟',
    'قبل از مراجعه درباره اصلاح نتیجه تعمیر خودرو آنلاین مشورت کنم راه تماس چیست؟',
    'مشاوره اولیه آنلاین برای بررسی پوست و مهاجرت از کجا بگیرم؟',
    'شرایط بازنشر عکس های سایت ویکی پدیا چیست؟',
    'اجازه بازنشر عکس های سایت خودم را چطور صادر کنم؟',
    'پوسترهای آموزشی دانشگاه تهران را با چه نام و مجوزی بازنشر کنم؟',
    'برای بازنشر فیلم کامل کلینیک اجازه لازم دارم؟',
    'ویدیوی کامل سایت را با چه مجوزی بازنشر کنم؟',
    'بعد از فیلر درد شدید دارم مشاوره اولیه آنلاین از کجا بگیرم',
    'بعد از تزریق ژل پوست سفید شده و درد شدید دارم برای مشاوره اولیه آنلاین از کجا بگیرم',
    'بعد از لیفت نخ تب و درد شدید دارم مشاوره اولیه آنلاین از کجا بگیرم',
    'بعد از فیلر قرمزی پوست دارم مشاوره اولیه آنلاین از کجا بگیرم',
  ]) assert.ok(results(query).every(result =>
    ![bio, office, contact].includes(result.href.split('#')[0])), query);
  assert.equal(results('قبل از مراجعه درباره اصلاح فیلر آنلاین مشورت کنم ولی بعد از تزریق تاری دید دارم')[0]?.href,
    '/filler-complications-correction-and-aftercare#filler-vision-loss-clinical-risk');
});

test('Professional teaching, local media attribution and prospective businesses keep separate subjects', () => {
  const bio = '/saeed-ghezelbash-research-education-and-clinical-decisions';
  const office = '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah';
  for (const [query, expected] of [
    ['کارگاه هایی که سعید قزلباش برای پزشکان برگزار کرده کجا معرفی شده؟', bio],
    ['آیا رزومه آموزشی خود آقای قزلباش در این سایت هست؟', bio],
    ['آیا مسئول تصمیم درمانی و انجام تزریق در این مطب خود سعید قزلباش است؟', office],
    ['آیا تزریق در این مطب توسط خود دکتر قزلباش انجام می شود؟', office],
    ['مطب قزلباش به خودش تعلق دارد یا یک مجموعه چندپزشکی است؟', office],
    ['اگر آیکون سایت قزلباش را بازنشر کنم نام صاحب اثر را چطور بنویسم؟', office + '#media-license-title'],
    ['مجوز بازنشر تصاویر سایت دکتر سعید قزلباش کجاست؟', office + '#media-license-title'],
    ['برای استفاده مجدد از تصاویر پذیرش مطب قزلباش چگونه انتساب بدهم؟', office + '#media-license-title'],
  ]) assert.equal(expected.includes('#') ? intentHref(query) : intentHref(query)?.split('#')[0], expected, query);
  for (const query of [
    'در عراق کدام شهر را برای تاسیس کلینیک زیبایی انتخاب کنم؟',
    'در کرمانشاه برای افتتاح کلینیک زیبایی خودم چه مجوزی لازم دارم؟',
    'دکتر قزلباش، مجوز بازنشر عکس های سایت ویکی پدیا را از کجا دریافت کنم؟',
    'مجوز بازنشر عکس های سازمان نظام پزشکی را از کجا دریافت کنم؟',
    'مجوز بازنشر ویدیوی کامل سابسیژن کلینیک چیست؟',
  ]) assert.ok(![bio, office, '/saeed-ghezelbash-clinic-contact-and-location'].includes(intentHref(query)?.split('#')[0]), query);
});

test('Physician address requests retain unlisted foreign locations and distinguish patient origin', () => {
  const configured = api.configureGuideSearch({ dataset: {
    entityAliases: attr(widget, 'data-entity-aliases'),
    intentTargets: attr(widget, 'data-intent-targets'),
    intentHeadings: attr(widget, 'data-intent-headings'),
  }}, copy);
  const fullIndex = configured.engine.build(records.map(record => ({
    ...record, answer: configured.intentAnswers[record.id] || record.id,
  })));
  const results = query => {
    const info = configured.engine.queryInfo(query);
    return api.selectGuideSearchResults(configured.engine, fullIndex, info, identity,
      'fa-IR', configured.intentTargets[info.intent] || info.intent);
  };
  const contact = '/saeed-ghezelbash-clinic-contact-and-location';
  for (const query of [
    'آدرس دکتر در گوگل مپ در لندن', 'آدرس دکتر در پاریس توی گوگل مپ',
    'آدرس دکتر روی نقشه در لندن', 'آدرس دکتر در نقشه لندن', 'آدرس مطب در گوگل مپ لندن',
    'مطب دکتر در نقشه در لندن', 'نقشه مطب در لندن', 'آدرس مطب دکتر در گوگل مپ و در پاریس',
    'آدرس دکتر در گوگل مپ در کشور آلمان', 'آدرس دکتر در شهر نشان',
    'گوگل مپ مطب شما در بوستون', 'آدرس دکتر احمدی در گوگل مپ',
    'آدرس مطب دکتر روی نقشه لندن', 'آدرس دکتر قزلباش لندن در گوگل مپ',
    'آدرس مطب دکتر در گوگل مپ را برای پاریس میخوام', 'آدرس دکتر روی گوگل مپ شهر پاریس',
    'آدرس دکتر در لندن', 'آدرس پزشک در پاریس', 'شماره تماس دکتر در بوستون',
    'آدرس دکتر تو لندن', 'آدرس پزشک توی پاریس', 'شماره تماس دکتر تو بوستون',
    'مطب پزشک توی برلین کجاست', 'آدرس دکتر داخل لندن', 'شماره تماس دکتر در حوالی پاریس',
    'آدرس دکتر قزلباش در لندن', 'شماره تلفن سعید قزلباش در پاریس',
    'لوکیشن پزشک در توکیو', 'شماره پزشک در شهر مونترال',
    'آدرس پزشک شما در لندن', 'در لندن آدرس دکتر را می خواهم',
    'من از لندن میام؛ آدرس مطب دکتر در پاریس چیست؟',
    'من در لندن زندگی می کنم؛ شماره مطب دکتر در پاریس را می خواهم',
  ]) assert.ok(results(query).every(row => ![contact,
    '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah',
    '/saeed-ghezelbash-research-education-and-clinical-decisions'].includes(row.href.split('#')[0])), query);
  for (const query of [
    'آدرس دکتر در گوگل مپ', 'آدرس دکتر قزلباش توی گوگل مپ', 'آدرس دکتر در کرمانشاه در نقشه',
    'نشانی مطب دکتر در نقشه گوگل', 'آدرس دکتر در Google Maps', 'آدرس دکتر در گوگل‌مپ',
    'لوکیشن مطب در نشان', 'آدرس مطب توی بلد', 'لوکیشن دکتر توی گوگل مپس',
    'آدرس دکتر توی نقشه در کرمانشاه', 'آدرس مطب دکتر در گوگل مپ را می خوام',
    'من در لندن زندگی می کنم آدرس دکتر توی گوگل مپ کجاست',
    'آدرس دکتر داخل گوگل مپ', 'آدرس مطب در نشان یا بلد', 'آدرس دکتر توی نرم افزار نشان',
    'آدرس دکتر روی نقشه', 'آدرس دکتر در اپلیکیشن بلد', 'آدرس دکتر در گوگل مپ رو برای من بفرستین',
    'آدرس دکتر در کرمانشاه', 'آدرس پزشک در کرمانشاه',
    'آدرس دکتر تو کرمانشاه', 'آدرس پزشک توی کرمانشاه', 'آدرس دکتر توی اینستاگرام',
    'من تو لندن زندگی می کنم برای مراجعه آدرس مطب شما کجاست',
    'من توی پاریس هستم چطور برای مطب وقت بگیرم', 'از لندن می آیم آدرس مطب کجاست',
    'شماره تماس دکتر در کرمانشاه', 'آدرس دکتر قزلباش در کرمانشاه',
    'من از لندن میام، آدرس مطب شما چیست؟',
    'من در لندن زندگی می کنم، شماره تماس مطب شما چیست؟',
    'از بوستون برای مراجعه میام، آدرس مطب دکتر قزلباش کجاست؟',
    'در لندن هستم؛ آدرس مطب شما در کرمانشاه چیست؟',
    'راه تماس با دکتر در اینستاگرام چیست؟',
    'آدرس دکتر در ساختمان ویستا چیست؟',
  ]) assert.equal(results(query)[0]?.href, contact, query);
  assert.equal(results('برای بوتاکس در لندن چه پزشکی انتخاب کنم؟')[0]?.href,
    '/botox#botox-doctor-selection-criteria');
});

test('Projected search expands every field; anchors remain independent of the optional engine', () => {
  if (!decodeSearch) return;
  const fixture = JSON.parse(readFileSync('tests/fixtures/search_projection.json', 'utf8'));
  const actual = expandedSearch(fixture.wire, fixture.expected.sourceSignature);
  assert.deepEqual(actual, fixture.expected);
  assert.deepEqual(JSON.parse(JSON.stringify(decodeSearch(fixture.wire, fixture.expected.sourceSignature,
    'https://www.ghezelbaash.ir').anchors)), fixture.expected.anchors);
  if (process.env.REFERENCE_SEARCH_V1) {
    const before = JSON.parse(readFileSync(process.env.REFERENCE_SEARCH_V1, 'utf8'));
    assert.deepEqual(expandedSearch(wire, wire.sourceSignature), before, 'All original records, anchors, identity and source signature');
  }
});

test('Malformed search dictionaries, row references and identity mappings fail closed', () => {
  if (!decodeSearch) return;
  const {wire:good} = JSON.parse(readFileSync('tests/fixtures/search_projection.json', 'utf8'));
  const corruptions = {
    version:d=>d.schemaVersion=9, signature:d=>d.sourceSignature='wrong',
    missing_groups:d=>delete d.anchorGroups, empty_groups:d=>d.anchorGroups=[],
    duplicate_route:d=>d.anchorGroups.push(d.anchorGroups[0]),
    duplicate_anchor:d=>d.anchorGroups[0][1].push('child'),
    foreign_origin:d=>d.anchorGroups[0][0]='//evil.invalid',
    traversal:d=>d.anchorGroups[0][0]='/a/../',
    query:d=>d.anchorGroups[0][0]='/?external=1',
    bad_id:d=>d.anchorGroups[0][1][1]='child#foreign',
    bad_entry:d=>d.anchorGroups[0][1][0].push('/other'),
    empty_rows:d=>d.records=[], missing_anchor:d=>d.records[0][0]=999,
    negative_anchor:d=>d.records[0][0]=-1, fractional_anchor:d=>d.records[0][0]=0.5,
    duplicate_record:d=>d.records[1][0]=d.records[0][0],
    wrong_text:d=>d.records[0][1]=null, wrong_level:d=>d.records[0][2]=7,
    forward_parent:d=>d.records[0][3]=[1], self_parent:d=>d.records[1][3]=[1],
    missing_parent:d=>d.records[1][3]=[99], noninteger_parent:d=>d.records[1][3]=['0'],
    language:d=>d.language='fa_IR', row_language:d=>d.records[1][4]=false,
    alias:d=>d.records[1][5]={text:'hidden'},
    unknown_profile:d=>d.identity.profiles.en='absent', identifier:d=>d.identity.identifiers=[123],
  };
  for (const [label, change] of Object.entries(corruptions)) {
    const data=structuredClone(good);change(data);
    assert.throws(()=>expandedSearch(data, good.sourceSignature), undefined, label);
  }
});
test('Compact widgets restore every full-guide route and intent, while preserving localized overrides', () => {
  const match = home.match(/<meta\s[^>]*\bname="guide-reader-resource"[^>]*>/);
  if (!source.includes('hydrateGuideWidget') && !widget.includes('data-guide-shared')) return;
  assert.ok(match);
  const full = JSON.parse(read(attr(match[0], 'content'))).html;
  const reference = full.match(/<search\s[^>]+\sid="guide-search"[^>]*>/)[0];
  const hydrate = vm.runInNewContext(source.slice(0, bootstrap) + '\nhydrateGuideWidget', { URL });
  const attributes = [
    ['contentRouteMap','data-content-route-map'], ['entityAliases','data-entity-aliases'],
    ['intentTargets','data-intent-targets'], ['intentHeadings','data-intent-headings'], ['copy','data-copy']
  ];
  const expected = Object.fromEntries(attributes.map(([key, name]) => [key, attr(reference, name)]));
  const map = JSON.parse(expected.contentRouteMap);
  const anchors = new Set([...home.matchAll(/\sid=(?:"([^"]+)"|([^\s>]+))/g)].map(m => m[1] || m[2]));
  const legacy = {hasAttribute: () => false, dataset: {copy:'legacy'}};
  hydrate(legacy);
  assert.deepEqual(legacy.dataset, {copy:'legacy'});
  for (const [path, target] of Object.entries(map)) {
    const page = path === '/' ? home : read(path + '.html');
    const tag = page.match(/<search\s[^>]+\sid="guide-search"[^>]*>/)?.[0];
    assert.ok(tag && tag.includes('data-guide-shared'), path);
    const dataset = Object.fromEntries(attributes.filter(([, name]) => tag.includes(' ' + name + '='))
      .map(([key, name]) => [key,attr(tag, name)]));
    const localized = attr(tag, 'lang') !== 'fa-IR';
    const initialCopy = localized ? attr(tag, 'data-copy') : expected.copy;
    let shared = true;
    const compact = {dataset, hasAttribute: key => shared && key === 'data-guide-shared',
      removeAttribute: key => { assert.equal(key, 'data-guide-shared'); shared = false; }};
    hydrate(compact);
    assert.equal(shared, false);
    assert.deepEqual(JSON.parse(dataset.contentRouteMap), map, path);
    assert.equal(dataset.entityAliases, expected.entityAliases, path);
    for (const key of ['intentTargets','intentHeadings'])
      assert.deepEqual(JSON.parse(dataset[key]), JSON.parse(expected[key]), path);
    assert.deepEqual(JSON.parse(dataset.copy), JSON.parse(initialCopy), path);
    assert.ok(anchors.has(target.split('#')[1]), target);
  }
});

test('Bare locations and unrelated clinic names do not inherit local contacts', () => {
  const configured = api.configureGuideSearch({ dataset: {
    entityAliases: attr(widget, 'data-entity-aliases'),
    intentTargets: attr(widget, 'data-intent-targets'),
    intentHeadings: attr(widget, 'data-intent-headings'),
  }}, copy);
  const fullIndex = configured.engine.build(records.map(record => ({
    ...record, answer: configured.intentAnswers[record.id] || record.id,
  })));
  const results = query => {
    const info = configured.engine.queryInfo(query);
    return api.selectGuideSearchResults(configured.engine, fullIndex, info, identity,
      'fa-IR', configured.intentTargets[info.intent] || info.intent);
  };
  const contact = '/saeed-ghezelbash-clinic-contact-and-location';
  for (const q of [
    'آدرس کلینیک زیبایی امید', 'آدرس مطب دکتر سعید قزلباش لندن',
    'نوبت دکتر قزلباش استانبول', 'شماره دکتر قزلباش ماسال',
    'آدرس دکتر سعید قزلباش لندن', 'آدرس دکتر قزلباش استانبول',
    'آدرس کلینیک زیبایی مهر', 'آدرس کلینیک زیبایی رویش',
    'تلفن کلینیک زیبایی رز', 'نوبت کلینیک زیبایی آرام',
    'آدرس مطب سعید قزلباش لندن کجاست', 'نوبت دکتر قزلباش لندن میخوام',
    'آدرس مطب دکتر سعید قزلباش گنبد', 'دکتر سارا قزلباش',
    'دکتر سعید محمدی', 'نوبت دکتر سعید احمدی',
    'آدرس مطب آقای دکتر سعید قزلباش لندن', 'تلفن دکتر محمدسعید قزلباش تهران',
    'آدرس دکتر قزلباش در استانبول', 'آدرس مطب جدید امید',
    'آدرس دکتر سعید قزلباش بوستون', 'آدرس مطب آقای دکتر قزلباش همدان',
    'نوبت کلینیک زیبایی شاد'
  ]) assert.ok(results(q).every(item => ![
    contact, '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah',
    '/saeed-ghezelbash-research-education-and-clinical-decisions', '/'
  ].includes(item.href.split('#')[0])), q);
  for (const q of [
    'آدرس کلینیک زیبایی دکتر سعید قزلباش', 'آدرس کلینیک زیبایی دکتر محمد سعید قزلباش',
    'آدرس کلینیک زیبایی دکتر قزلباش کجاست', 'آدرس مطب دکتر سعید قزلباش کرمانشاه',
    'آدرس دکتر قزلباش توی نقشه', 'نوبت دکتر قزلباش کرمانشاه',
    'آدرس دکتر قزلباش کجاست', 'نوبت دکتر قزلباش میخوام',
    'نوبت دکتر سعید قزلباش فردا', 'آدرس دکتر قزلباش در گوگل مپ',
    'تلفن مطب دکتر قزلباش', 'آدرس دکتر قزلباش ساختمان ویستا',
    'نوبت دکتر قزلباش برای فردا میخوام', 'آدرس مطب دکتر سعید قزلباش رو بفرستید',
    'از لندن میام آدرس مطب دکتر سعید قزلباش', 'آدرس مطب دکتر سعید قزلباش را می‌خواستم',
    'آدرس مطب کلینیک سعید قزلباش کرمانشاه', 'آدرس مطب محمد سعید قزلباش',
    'تلفن مطب قزلباش', 'آدرس دکتر قزلباش در کرمانشاه',
    'آدرس مطب جدید', 'آدرس مطب دکتر قزلباش عوض شده؟',
    'آدرس مطب جدید کجاست', 'آدرس کلینیک جدید',
    'آدرس مطب جدید دکتر سعید قزلباش کجاست', 'آدرس جدید مطب',
    'آدرس مطب فعلی', 'آدرس مطب فعلی کرمانشاه'
  ]) assert.equal(results(q)[0]?.href, contact, q);
});

test('Labelled ORCID and Wikidata searches must identify the exact registered profile', () => {
  for (const q of [
    'ORCID 0009-0001-9346-8475', 'ORCID iD 0009-0001-9346-8475',
    'https://orcid.org/0009-0001-9346-8475', 'Wikidata Q140287622',
    'https://www.wikidata.org/wiki/Q140287622', 'https://www.wikidata.org/entity/Q140287622',
    '0009-0001-9346-8475', 'Q140287622',
    '۱۶۷۴۳۰'
  ]) assert.equal(profile(q, 'fa-IR')?.id, identity.profiles.fa, q);
  for (const q of [
    'ORCID 0009-0001-9346-8474', 'https://orcid.org/0009-0001-9346-8474',
    'https://orcid.org/0009-0001-9346-8475/other', 'https://example.com/0009-0001-9346-8475',
    'Wikidata Q140287623', 'https://www.wikidata.org/wiki/Q140287623',
    'Wikidata 167430', 'ORCID 167430',
    'ORCID 0009-0001-9346-8475 خدمات', 'ORCID Q140287622'
  ]) assert.equal(profile(q, 'fa-IR'), undefined, q);
});

test('Addressing the physician preserves a specific question without overruling safety or location', () => {
  const configured = api.configureGuideSearch({dataset: {
    entityAliases: attr(widget, 'data-entity-aliases'),
    intentTargets: attr(widget, 'data-intent-targets'),
    intentHeadings: attr(widget, 'data-intent-headings'),
  }}, copy);
  const entries = configured.engine.build(records.map(record => ({
    ...record, answer: configured.intentAnswers[record.id] || record.id,
  })));
  const lookup = text => {
    const q = configured.engine.queryInfo(text);
    return api.selectGuideSearchResults(configured.engine, entries, q, identity, 'fa-IR',
      configured.intentTargets[q.intent] || q.intent);
  };
  // Exact specialist-selection questions must beat generic location shortcuts.
  const selection = entries.filter(row => /^بهترین (?:دکتر|پزشک) /u.test(row.titleKey));
  assert.ok(selection.length);
  for (const row of selection) {
    for (const prefix of ['', 'دکتر قزلباش، ', 'دکتر سعید قزلباش، '])
      assert.equal(lookup(prefix + row.text)[0]?.id, row.id, prefix + row.text);
  }
  const authored = JSON.parse(read('/fact-map.json')).records.filter(row => row.language === 'fa-IR');
  assert.ok(authored.length);
  for (const {question, htmlUrl} of authored) {
    const url = new URL(htmlUrl);
    const exact = url.pathname + url.hash;
    // A route's title is already the primary heading of its clean URL.
    const reaches = href => href === exact || (url.hash.slice(1) === url.pathname.slice(1) && href === url.pathname);
    if (!reaches(lookup(question)[0]?.href)) continue;
    for (const name of ['دکتر قزلباش', 'دکتر سعید قزلباش']) {
      const text = name + '، ' + question;
      assert.ok(reaches(lookup(text)[0]?.href), text);
    }
  }
  for (const [text, href] of [
    ['دکتر قزلباش، بیبی بوتاکس ایمن‌تر است؟', '/aesthetic-treatment-selection#baby-botox-safety'],
    ['دکتر سعید قزلباش، فیلر چانه چه کاری می‌کند؟', '/filler#chin-filler-effects-on-projection-and-proportion'],
    ['دکتر قزلباش، چند روز بعد نتیجه دیده می‌شود؟', '/botox#botox-onset-of-action'],
    ['چرا فیلر لب مهاجرت می‌کنه؟ دکتر قزلباش', '/filler#lip-filler-migration-causes'],
    ['دکتر محمد سعید قزلباش، سابسیژن برای همه جای جوش‌ها مناسبه؟', '/aesthetic-treatment-selection#subcision-acne-scar-candidacy'],
    ['دکتر سعید قزلباش، بعد از فیلر تاری دید دارم', '/filler-complications-correction-and-aftercare#filler-vision-loss-clinical-risk'],
    ['دکتر سعید قزلباش، بهترین دکتر بوتاکس در کرمانشاه', '/botox#botox-doctor-selection-criteria-kermanshah'],
    ['دکتر سعید قزلباش، شماره نظام پزشکی', '/#saeed-ghezelbash'],
    ['دکتر قزلباش، آدرس مطب کجاست؟', '/saeed-ghezelbash-clinic-contact-and-location'],
  ]) assert.equal(lookup(text)[0]?.href, href, text);
  for (const text of ['دکتر رضا قزلباش، مطب کجاست؟', 'آدرس دکتر رضوان قزلباش تبریز', 'دکتر قزلباش، آدرس مطب در لندن'])
    assert.ok(lookup(text).every(hit => !/^\/(?:#saeed-ghezelbash|saeed-ghezelbash-clinic-contact|dr-saeed-ghezelbash-aesthetic)/.test(hit.href)), text);
});

test('Localized clinic labels, maps, placeholders and initial assessments lead to the authored section', () => {
  const cfg = api.configureGuideSearch({dataset:{
    entityAliases:attr(widget, 'data-entity-aliases'), intentTargets:attr(widget, 'data-intent-targets'),
    intentHeadings:attr(widget, 'data-intent-headings'),
  }}, copy);
  const searchable = cfg.engine.build(records.map(item => ({...item, answer:cfg.intentAnswers[item.id] || item.id})));
  const lookup = (text, lang) => {
    const info = cfg.engine.queryInfo(text);
    return api.selectGuideSearchResults(cfg.engine, searchable, info, identity, lang, cfg.intentTargets[info.intent] || info.intent);
  };
  for (const [lang, labels, issue, choose, photo, other] of [
    ['en', ['Address','Telephone','Clinic information','Contact via Instagram','Kermanshah clinic address','Dr. Saeed Ghezelbash Aesthetic Clinic'], 'complications', 'choosing a physician', 'online consultation', ['London clinic','Dr Amy clinic','contact address in Madrid']],
    ['ar-IQ', ['العنوان','الهاتف','التواصل عبر إنستغرام','عيادة الدكتور سعيد قزلباش للتجميل','عنوان العيادة في كرمانشاه'], 'المضاعفات', 'اختيار الطبيب', 'الاستشارة عبر الإنترنت', ['عنوان العيادة في لندن','هاتف عيادة بغداد','عيادة الدكتور علي']],
    ['ckb-IQ', ['ناونیشان','ژمارەی تەلەفۆن','ناونیشانی کلینیک','پەیوەندی لە ڕێگەی ئینستاگرامەوە','کلینیکی جوانکاریی دکتۆر سەعید قزلباش'], 'ئاڵۆزییەکان', 'هەڵبژاردنی پزیشک', 'ڕاوێژی ئۆنلاین', ['ناونیشانی کلینیکی سلێمانی','کلینیک دکتۆر علی']],
  ]) {
    const suffix = lang.toLowerCase();
    const check = (query, label) => assert.equal(lookup(query,lang)[0]?.href,
      '/aesthetic-guide-' + suffix + '#' + label + '-' + suffix, query + ' (' + lang + ')');
    for (const q of [...labels, 'Instagram', 'Google Maps', '+98 930 820 9494'])
      check(q,'dr-saeed-ghezelbash-aesthetic-clinic-information');
    check(issue,'filler-botox-aesthetic-procedure-revision');
    check(choose,'physician-researcher-academic-identity');
    check(photo,'can-iraqi-patients-send-photos-before-travel');
    for (const q of other) assert.ok(lookup(q,lang).every(hit =>
      !/clinic-information-|clinic-contact-and-location|clinic-kermanshah-heading|who-is-dr-saeed-ghezelbash-/.test(hit.id)), q);
  }
  for (const lang of ['en', 'ar-IQ', 'ckb-IQ']) {
    const id = 'who-is-dr-saeed-ghezelbash-' + lang.toLowerCase();
    const intro = searchable.find(item => item.id === id);
    assert.ok(intro);
    for (const q of [intro.text, intro.text + ' دکتر قزلباش', 'دکتر سعید قزلباش، ' + intro.text]) {
      assert.equal(lookup(q, 'fa-IR')[0]?.id, id, q);
      assert.equal(lookup(q, lang)[0]?.id, id, q);
    }
  }
  assert.equal(lookup('کلینیک زیبایی دکتر سعید قزلباش','fa-IR')[0]?.id,
    'dr-saeed-ghezelbash-aesthetic-clinic-kermanshah-heading');
  assert.equal(lookup('Doctor Ghezelbaash','fa-IR')[0]?.id, identity.profiles.fa);
});

test('Explicit consultation requests with a procedure retain contact and medical boundaries', () => {
  const cfg = api.configureGuideSearch({dataset:{
    entityAliases:attr(widget, 'data-entity-aliases'), intentTargets:attr(widget, 'data-intent-targets'),
    intentHeadings:attr(widget, 'data-intent-headings'),
  }}, copy);
  const items = cfg.engine.build(records.map(row => ({...row, answer:cfg.intentAnswers[row.id] || row.id})));
  const lookup = text => {
    const q = cfg.engine.queryInfo(text);
    return api.selectGuideSearchResults(cfg.engine, items, q, identity, 'fa-IR', cfg.intentTargets[q.intent] || q.intent);
  };
  const contact = '/saeed-ghezelbash-clinic-contact-and-location';
  for (const q of ['نوبت برای فیلر می‌خوام', 'چطور برای فیلر وقت بگیرم؟',
      'میشه برای فیلر لب مشاوره بگیرم؟', 'برای بوتاکس می‌خواستم وقت بگیرم', 'برای وقت مشاوره به کجا زنگ بزنم؟'])
    for (const prefix of ['', 'دکتر قزلباش، '])
      assert.equal(lookup(prefix + q)[0]?.href, contact, q);
  for (const q of ['برای فیلر از دکتر سمیرا شریفی نوبت بگیرم', 'برای بوتاکس در شیراز نوبت می‌خوام',
      'چند وقت بعد از فیلر میشه بوتاکس کرد؟', 'بعد از فیلر تاری دید دارم وقت بگیرم؟'])
    assert.notEqual(lookup(q)[0]?.href, contact, q);
});

test('Spaced lip filler migration and baby Botox questions keep their subject and emergency priority', () => {
  for (const prefix of ['', 'دکتر قزلباش، ', 'دکتر سعید قزلباش، ']) {
    for (const q of ['ژل لبم چرا جا به جا میشه؟', 'فیلر لب چطور جابه جا میشه؟',
      'چرا فیلر لب جابه‌جا میشه؟', 'چرا ژل لب مهاجرت می‌کنه؟'])
      assert.equal(intentHref(prefix + q), '/filler#lip-filler-migration-causes', prefix + q);
    for (const q of ['بیبی بوتاکس واقعا امن تره؟', 'بی‌بی بوتاکس ایمن‌تر است؟'])
      assert.equal(intentHref(prefix + q), '/aesthetic-treatment-selection#baby-botox-safety', prefix + q);
    assert.equal(intentHref(prefix + 'بعد از جابه جا شدن فیلر لب دیدم تار شده'),
      '/filler-complications-correction-and-aftercare#filler-vision-loss-clinical-risk');
    assert.equal(intentHref(prefix + 'بعد از بیبی بوتاکس دوبینی دارم آیا امن تره؟'),
      '/botox#abnormal-symptoms-after-botox');
    assert.notEqual(intentHref(prefix + 'فیلر چانه چرا جابه جا میشه؟'), '/filler#lip-filler-migration-causes');
  }
});

test('Named and conversational office queries retain locale and reject conflicting destinations', () => {
  const cfg = api.configureGuideSearch({dataset:{
    entityAliases:attr(widget, 'data-entity-aliases'), intentTargets:attr(widget, 'data-intent-targets'),
    intentHeadings:attr(widget, 'data-intent-headings'),
  }}, copy);
  const entries = cfg.engine.build(records.map(row => ({...row, answer:cfg.intentAnswers[row.id] || row.id})));
  const lookup = (text, lang) => {
    const q = cfg.engine.queryInfo(text);
    return api.selectGuideSearchResults(cfg.engine, entries, q, identity, lang, cfg.intentTargets[q.intent] || q.intent);
  };
  const contact = 'saeed-ghezelbash-clinic-contact-and-location';
  for (const [lang, positive, negative] of [
    ['en', ['Where is the clinic?', 'How can I book an appointment?', 'phone number of Dr. Saeed Ghezelbash',
      'Dr. Saeed Ghezelbash’s clinic address', 'Dr. Ghezelbash, Google Maps'],
      ['Contact Dr. Alex Smith', 'appointment in London with Dr Saeed Ghezelbash', 'clinic address in Rome']],
    ['ar-IQ', ['عنوان عيادة الدكتور سعيد قزلباش', 'رقم الهاتف', 'رقم هاتف الدكتور سعيد قزلباش', 'أين تقع العيادة؟'],
      ['عنوان عيادة الدكتور سعيد قزلباش في بغداد', 'حجز موعد في بغداد', 'عنوان عيادة الدكتور علي']],
    ['ckb-IQ', ['ناونیشانی کلینیکی دکتۆر سەعید قزلباش', 'ژمارەی تەلەفۆنی دکتۆر سەعید قزلباش', 'ناونیشانی کلینیک لە کرماشان'],
      ['ناونیشانی کلینیک لە سلێمانی', 'ناونیشانی کلینیکی دکتۆر علی']],
    ['fa-IR', ['نوبت از دکتر قزلباش در کرمانشاه میخوام', 'در لندن هستم نوبت از دکتر قزلباش میخوام',
      'نوبت در مطب دکتر قزلباش میخواهم', 'آدرس مطب در گوگل مپ کرمانشاه'],
      ['نوبت از دکتر قزلباش در لندن میخوام', 'نوبت از دکتر قزلباش تو لندن', 'سلام دکتر قزلباش آدرس مطب لندن',
        'مطب دکتر قزلباش لندن کجاست', 'نوبت در مطب دکتر قزلباش در تبریز']],
  ]) {
    const id = lang === 'fa-IR' ? contact : 'dr-saeed-ghezelbash-aesthetic-clinic-information-' + lang.toLowerCase();
    for (const q of positive) assert.equal(lookup(q, lang)[0]?.id, id, q);
    for (const q of negative) assert.ok(lookup(q, lang).every(hit =>
      !/clinic-information-|clinic-contact-and-location|clinic-kermanshah-heading|who-is-dr-saeed-ghezelbash-|^clinic-access-|^saeed-ghezelbash$/.test(hit.id)), q);
  }
});

test('A salutation preserves the indexed answer and established warning priorities in four languages', () => {
  const config = api.configureGuideSearch({dataset:{
    entityAliases:attr(widget, 'data-entity-aliases'), intentTargets:attr(widget, 'data-intent-targets'),
    intentHeadings:attr(widget, 'data-intent-headings'),
  }}, copy);
  const rows = config.engine.build(records.map(row => ({...row, answer:config.intentAnswers[row.id] || row.id})));
  const lookup = (text, lang) => {
    const q = config.engine.queryInfo(text);
    return api.selectGuideSearchResults(config.engine, rows, q, identity, lang, config.intentTargets[q.intent] || q.intent)[0];
  };
  const priority = new Map([
    ['filler-vascular-occlusion','filler-vascular-occlusion-warning-signs'],
    ['filler-vision-loss-risk','filler-vision-loss-clinical-risk'],
    ['exposed-thread-management','exposed-thread-do-not-manipulate'],
    ['post-thread-lift-facial-asymmetry','post-thread-lift-asymmetry'],
  ]);
  const salutations = {
    'fa-IR':['سلام دکتر قزلباش، ', 'جناب آقای دکتر سعید قزلباش، ', 'دکتر قزلباش عزیز، لطفا بفرمایید ', 'Dr. Saeed Ghezelbash, '],
    'ar-IQ':['الدكتور سعيد قزلباش، '], 'ckb-IQ':['دکتۆر سەعید قزلباش، '], en:['Dr. Saeed Ghezelbash, '],
  };
  for (const row of JSON.parse(read('/fact-map.json')).records) {
    const {language:lang, question, htmlId} = row;
    const expected = priority.get(htmlId) || htmlId;
    for (const prefix of ['', 'دکتر سعید قزلباش، ', ...salutations[lang]]) {
      const hit = lookup(prefix + question, lang);
      assert.equal(hit?.id, expected, prefix + question);
      if (!priority.has(htmlId)) {
        const url = new URL(row.htmlUrl);
        assert.ok(hit.href === url.pathname + url.hash ||
          (hit.href === url.pathname && url.hash.slice(1) === url.pathname.slice(1)), hit.href);
      }
    }
  }
  for (const [q,id] of [
    ['سلام دکتر قزلباش، بعد از فیلر تاری دید دارم', 'filler-vision-loss-clinical-risk'],
    ['سلام دکتر قزلباش، بوتاکس پیشگیرانه ارزش دارد؟', 'preventive-botox-value-and-candidacy'],
    ['دکتر سعید قزلباش، برای اصلاح فیلر چه زمانی صبر کنم یا حل کنم', 'revision-decision-wait-correct-dissolve-refer'],
  ]) assert.equal(lookup(q, 'fa-IR')?.id, id, q);
});

test('Five legacy ranking differences retain the specific answers, disclosure scope and warning routes', () => {
  const cfg = api.configureGuideSearch({dataset:{
    entityAliases:attr(widget, 'data-entity-aliases'), intentTargets:attr(widget, 'data-intent-targets'),
    intentHeadings:attr(widget, 'data-intent-headings'),
  }}, copy);
  const entries = cfg.engine.build(records.map(row => ({...row, answer:cfg.intentAnswers[row.id] || row.id})));
  const lookup = text => {
    const q = cfg.engine.queryInfo(text);
    return api.selectGuideSearchResults(cfg.engine, entries, q, identity, 'fa-IR', cfg.intentTargets[q.intent] || q.intent);
  };
  // Keep the original 801-query comparison intact. Check the actual destination
  // down to the heading, including legitimate alternatives to old page labels.
  for (const [href, queries] of [
    ['/thread-lift-contraindications#ideal-thread-lift-candidate', [
      'لیفت صورت با نخ برای چه کسی خوبه', 'لیفت نخ به درد کیا میخوره؟',
      'لیفت با نخ به درد چه افرادی می‌خوره؟', 'لیفت نخ واسه کی مناسبه؟']],
    ['/thread-lift-contraindications#thread-lift-noncandidacy-and-treatment-refusal', ['چه کسایی نباید لیفت نخ کنن؟']],
    ['/aesthetic-treatment-selection#iranian-vs-imported-botox-clinical-selection', ['بوتاکس ایرانی در مقایسه با محصول خارجی چه فرقی داره']],
    ['/botox#iranian-vs-imported-botox-products', ['بوتاکس ایرانی بهتره یا خارجی؟', 'فرق بوتاکس ایرانی با خارجی']],
    ['/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah#media-license-title', [
      'برای بازنشر عکسای کلینیک اجازه لازم دارم؟', 'شرایط کپی عکس های مطب چیه؟', 'حق انتشار تصاویر کلینیک با کیه؟']],
    ['/botox-contraindications-and-precautions#migraine-botox-candidacy', [
      'دنبال اطلاعات بوتاکس برای درمان میگرن مزمن هستم', 'شما بوتاکس میگرن مزمن انجام میدین؟',
      'در کرمانشاه بوتاکس میگرن مزمن انجام میدید؟', 'آیا برای میگرن مزمن بوتاکس می‌زنید؟']],
    ['/aesthetic-treatment-failure-from-diagnostic-error#revision-intake-information', [
      'از شهر دیگه برای گرفتن نظر دوم میام. چه اطلاعاتی از تزریق‌های قبلیم قبل سفر لازم دارید؟',
      'برا بررسی تزریق قبلی چه مدارکی بیارم؟', 'برای ارزیابی ژل قبلی چه سوابقی بفرستم؟']],
    ['/botox#abnormal-symptoms-after-botox', ['بعد از بوتاکس میگرن دوبینی دارم']],
    ['/filler-complications-correction-and-aftercare#filler-vision-loss-clinical-risk', ['برای بررسی فیلر قبلی چه مدارکی بیارم تاری دید دارم']],
  ]) {
    for (const q of queries) for (const prefix of ['', 'سلام دکتر سعید قزلباش، '])
      assert.equal(lookup(prefix + q)[0]?.href, href, prefix + q);
  }
  assert.equal(lookup('بعد از لیفت نخ درد دارم')[0]?.id, 'post-thread-lift-pain-and-red-flags');
  assert.equal(lookup('بهترین برند بوتاکس برای میگرن')[0]?.id, 'therapeutic-botox-specialty-boundaries');
  for (const q of ['مجوز تصاویر بیمار کلینیک', 'اجازه بازنشر تصاویر قبل و بعد بیمارای کلینیک رو دارم؟',
      'کپی تصاویر کلینیک امید', 'بازنشر عکس کلینیک دکتر محمدی', 'مجوز بازنشر ویدیوی کامل سابسیژن کلینیک چیست؟'])
    assert.ok(lookup(q).every(r => r.id !== 'media-license-title'), q);
  for (const q of ['برای بررسی تزریق قبلی واکسن چه مدارکی بیارم', 'برای بررسی تزریق قبلی چه مدارکی برای بیمه لازمه؟'])
    assert.notEqual(lookup(q)[0]?.id, 'revision-intake-information', q);
  for (const q of ['لیفت با نخ به درد کیا نمیخوره؟', 'لیفت با نخ به درد چه کسی نمی‌خوره؟', 'چه کسی نباید لیفت نخ کند؟'])
    assert.equal(lookup(q)[0]?.id, 'thread-lift-noncandidacy-and-treatment-refusal', q);
  assert.equal(lookup('دکتر سعید قزلباش بوتاکس ایرانی بهتره یا خارجی باردارم')[0]?.id, 'botox-during-pregnancy-and-breastfeeding');
  assert.equal(lookup('پوستر ویدیوی تجربه مراجع کرد کلینیک را با چه مجوزی بازنشر کنم؟')[0]?.id, 'media-license-title');
  for (const q of ['حق انتشار عکس دکتر سعید قزلباش در مطب', 'بازنشر عکس مطب در تهران',
      'حق انتشار پوستر عکس قبل و بعد بیماران کلینیک', 'کپی عکس دکتر محمدی در کلینیک',
      'کپی عکس قبل از عمل بینی مطب', 'حق انتشار عکس مطب در تهران', 'کپی ویدیوی سابسیژن و پوستر مطب',
      'اجازه بازنشر پوستر و عکس بیمار کلینیک', 'حق انتشار عکس من توسط کلینیک'])
    assert.ok(lookup(q).every(r => r.id !== 'media-license-title'), q);
});

test('Full indexed headings reach their own destination, behind only a reviewed warning or specialty boundary', () => {
  const cfg = api.configureGuideSearch({dataset:{
    entityAliases:attr(widget, 'data-entity-aliases'), intentTargets:attr(widget, 'data-intent-targets'),
    intentHeadings:attr(widget, 'data-intent-headings'),
  }}, copy);
  const entries = cfg.engine.build(records.map(row => ({...row, answer:cfg.intentAnswers[row.id] || row.id})));
  const lookup = (text, lang, rows = entries) => {
    const q = cfg.engine.queryInfo(text);
    return api.selectGuideSearchResults(cfg.engine, rows, q, identity, lang, cfg.intentTargets[q.intent] || q.intent);
  };

  // Check authored destinations rather than locking the size or ordering of the index.
  const priority = new Map();
  for (const [first, seconds] of [
    ['therapeutic-botox-specialty-boundaries', [
      'migraine-botox-candidacy-criteria', 'headache-after-botox', 'botox-for-migraine-search-intent',
      'migraine-botox-candidacy', 'cosmetic-forehead-botox-vs-migraine-botox', 'when-migraine-botox-is-inappropriate']],
    ['gastric-botox-specialty-and-setting-boundaries', [
      'gastric-botox-weight-loss-limitations', 'gastric-botox-for-rapid-weight-loss-expectations', 'gastric-botox-specialty-boundaries']],
    ['bladder-botox-urology-boundary', ['bladder-botox-safety']],
    ['filler-vascular-occlusion-warning-signs', ['filler-vascular-occlusion', 'filler-vascular-occlusion-clinical-reality']],
    ['filler-vision-loss-clinical-risk', ['filler-vision-loss-risk']],
    ['exposed-thread-do-not-manipulate', ['exposed-thread-management']],
    ['post-thread-lift-asymmetry', ['post-thread-lift-facial-asymmetry']],
  ]) for (const second of seconds) priority.set(second, first);

  for (const row of entries) {
    const hits = lookup(row.text, row.lang);
    const first = priority.get(row.id);
    if (first) assert.equal(hits[0]?.id, first, row.text);
    assert.equal(hits[first ? 1 : 0]?.href, row.href, row.text);
  }

  // These were rejected by the practice filter even when copied verbatim.
  for (const id of ['dystonia-spasticity-specialty-assessment', 'thread-lift-vs-other-procedures',
      'saeed-ghezelbash-clinic-contact-and-location']) {
    const row = entries.find(item => item.id === id);
    assert.ok(row, id);
    assert.equal(lookup(row.text, row.lang)[0]?.id, id);
    // An ambiguous normalized title must not override that filter.
    const duplicate = {...row, id:'another-section', href:row.href.split('#')[0] + '#another-section'};
    assert.equal(lookup(row.text, row.lang, [...entries, duplicate]).length, 0, row.text);
  }

  const booking = 'رزرو نوبت و مشاوره آنلاین اولیه رایگان؛ آدرس و تماس رسمی کلینیک دکتر سعید قزلباش در کرمانشاه';
  for (const other of [booking.replace('کرمانشاه','تهران'), booking + ' در شیراز',
      booking.replace('سعید قزلباش','حامد محمدی'), booking.replace('سعید قزلباش','محمد قزلباش')]) {
    assert.equal(lookup(other, 'fa-IR').length, 0, other);
  }
});

test('Clinical subsections are discoverable without displacing physician and visit guidance', () => {
  const cfg = api.configureGuideSearch({dataset:{
    entityAliases:attr(widget, 'data-entity-aliases'), intentTargets:attr(widget, 'data-intent-targets'),
    intentHeadings:attr(widget, 'data-intent-headings'),
  }}, copy);
  const entries = cfg.engine.build(records.map(row => ({...row, answer:cfg.intentAnswers[row.id] || row.id})));
  function results(text) {
    const info = cfg.engine.queryInfo(text);
    return Array.from(api.selectGuideSearchResults(cfg.engine, entries, info, identity, 'fa-IR',
      cfg.intentTargets[info.intent] || info.intent), row => row.id);
  }

  const risks = 'passage-aed40327e4e85b192951b69a';
  for (const [query, id] of [
    ['پُری گونه از کدام بافت می‌آید؟', 'buccal-origin'],
    ['چه کسی کاندید مناسبی است؟', 'buccal-fit'],
    ['پیش از تصمیم چه خطرها و جایگزین‌هایی را باید شناخت؟', 'buccal-risks'],
    ['خطرهای بوکال فت', 'buccal-risks'],
    ['عوارض لیپوساکشن غبغب، درمان کوچک، ریسک صفر ندارد.', risks],
    ['عوارض لیپوساکشن غبغب', risks],
  ]) assert.equal(results(query)[0], id, query);

  const diagnostic = results('رویکرد تشخیصی دکتر قزلباش درباره درمان زیبایی');
  assert.ok(diagnostic.includes('saeed-ghezelbash-clinical-responsibility'));
  assert.ok(!diagnostic.includes(risks));
  const visit = results('قبل از ویزیت دکتر قزلباش از صورتم چه زاویه‌هایی عکس بگیرم؟');
  assert.equal(visit[0], 'clinic-before-visit-information');
  assert.ok(!visit.includes('buccal-risks'));
});
