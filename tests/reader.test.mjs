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
  const value = tag?.match(new RegExp('\\s' + key + '="([^"]*)"'))?.[1];
  assert.ok(value, 'Missing attribute ' + key);
  return value.replaceAll('&quot;', '"').replaceAll('&amp;', '&');
}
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
  assert.equal(results('مشاوره اولیه آنلاین درباره هزینه اصلاح فیلر از کجا بگیرم')[0]?.href,
    '/aesthetic-treatment-failure-from-diagnostic-error#revision-decision-wait-correct-dissolve-refer');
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
