// Loaded only when search is requested. The Reader pins this file with SRI.
(() => {
  "use strict";
/** Pure lexical ranking for the authored guide; safe to embed with toString(). */
function createGuideSearch({ aliases = [], stopWords = [], synonyms = {}, detectIntent = () => null } = {}) {
  const normalize = (value) => String(value ?? "")
    .normalize("NFKC").toLowerCase()
    .replace(/[\u0640\p{M}\u200e\u200f\u061c\u202a-\u202e\u2066-\u2069]/gu, "")
    .replace(/[يى]/g, "ی").replace(/ك/g, "ک").replace(/[أإٱ]/g, "ا")
    .replace(/[۰-۹]/g, (digit) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(digit)))
    .replace(/[٠-٩]/g, (digit) => String("٠١٢٣٤٥٦٧٨٩".indexOf(digit)))
    .replace(/[^\p{L}\p{N}\s]/gu, " ").replace(/\s+/g, " ").trim();
  const words = (value) => normalize(value).split(" ").filter(Boolean);
  const stop = new Set(stopWords.map(normalize));
  const otherCities = new Set(["تهران", "اصفهان", "شیراز", "تبریز", "مشهد", "کرج",
    "سنندج", "همدان", "ایلام", "اهواز", "ارومیه", "قم", "رشت", "کرمان", "یزد", "سلیمانیه", "بغداد", "اربیل",
    "اراک", "قزوین", "اردبیل", "زنجان", "ساری", "زاهدان", "بوشهر", "گرگان", "کاشان"]);
  const names = [...new Set(aliases.map(normalize).filter((name) => name.length > 2))]
    .sort((left, right) => right.length - left.length);
  const neighbors = new Map();
  const connect = (left, right) => {
    if (!left || !right || left === right) return;
    if (!neighbors.has(left)) neighbors.set(left, new Set());
    if (!neighbors.has(right)) neighbors.set(right, new Set());
    neighbors.get(left).add(right); neighbors.get(right).add(left);
  };
  for (const [key, values] of Object.entries(synonyms))
    for (const value of [values].flat()) connect(normalize(key), normalize(value));
  const expanded = new Map();
  const variants = (token) => {
    if (expanded.has(token)) return expanded.get(token);
    const found = new Set([token]), queue = [token];
    for (let index = 0; index < queue.length; index++)
      for (const next of neighbors.get(queue[index]) ?? [])
        if (!found.has(next)) { found.add(next); queue.push(next); }
    const result = [...found]; expanded.set(token, result); return result;
  };
  let count = 0, documentFrequency = new Map(), vocabulary = new Set(), averageLengths = [1, 1, 1];
  const build = (records) => {
    documentFrequency = new Map(); vocabulary = new Set(); count = records.length;
    // Many headings share the same parent path or alias. Reuse read-only
    // fields within this build, but still count each document separately.
    const fieldsByValue = new Map();
    const field = (value) => {
      if (fieldsByValue.has(value)) return fieldsByValue.get(value);
      const key = normalize(value), frequency = new Map(), tokens = key ? key.split(" ") : [];
      for (const token of tokens) frequency.set(token, (frequency.get(token) ?? 0) + 1);
      const result = { key, frequency, length: tokens.length };
      fieldsByValue.set(value, result);
      return result;
    };
    const index = records.map((record) => {
      const fields = [field(record.text), field(record.retrievalAlias ?? ""), field((record.parents ?? []).join(" "))];
      for (const token of new Set(fields.flatMap((item) => [...item.frequency.keys()]))) {
        vocabulary.add(token);
        documentFrequency.set(token, (documentFrequency.get(token) ?? 0) + 1);
      }
      return { ...record, fields, titleKey: fields[0].key };
    });
    averageLengths = [0, 1, 2].map((position) =>
      Math.max(1, index.reduce((sum, item) => sum + item.fields[position].length, 0) / Math.max(1, count)));
    return index;
  };
  const queryInfo = (value) => {
    const original = normalize(value).replace(/(?:^| )قزل باش(?= |$)/gu, " قزلباش").trim();
    let reduced = " " + original + " ", entity = false;
    for (const name of names) {
      const match = " " + name + " ";
      while (reduced.includes(match)) { reduced = reduced.replaceAll(match, " "); entity = true; }
    }
    reduced = normalize(reduced);
    const raw = words(reduced), filtered = raw.filter((token) => token.length > 1 && !stop.has(token));
    // An unfamiliar name can still reach the local office via the 50% lexical
    // fallback. Do not drop an unknown word immediately after a title (or
    // before the surname); keep clinical intent shortcuts independent.
    const unknown = word => word && !stop.has(word) && !vocabulary.has(word);
    // Words such as پروانه are both common nouns and personal names.
    // The order "title + given name + surname" disambiguates them here.
    const otherGivenName = /(?:^| )دکتر [^ ]+ قزلباش(?: |$)/u.test(reduced);
    const intent = detectIntent(original, entity, reduced, otherGivenName, otherCities);
    const candidate = /(?:^| )(?:دکتر|پزشک) (?:(?:محمد ?)?سعید )?([^ ]+)/u.exec(reduced)?.[1];
    const given = /(?:^| )([^ ]+) قزلباش(?: |$)/u.exec(reduced)?.[1];
    const travel = intent === "out-of-town-aesthetic-patients-iran";
    const lookup = travel || /(?:^| )(?:وقت|ویزیت|پیج|سوابق|ساعات|لوکیشن|قزلباش|سعید|محمدسعید|مطب|کلینیک|نوبت|رزرو|شماره|تلفن|تماس|آدرس|ادرس|نشانی|بیوگرافی|رزومه|نظام|سفر|شهرستان)(?: |$)/u.test(reduced);
    const fallback = !entity && lookup && (!intent || travel);
    // An explicit office search for another city must not fall back to
    // the local address. Keep travel planning and clinical questions intact.
    const elsewhere = !intent && /مطب|کلینیک|آدرس|ادرس|نشانی|تلفن|نوبت|لوکیشن/u.test(reduced)
      && !/کرمانشاه|کرماشان|میام|بیام|سفر|شهرستان/u.test(reduced)
      && raw.some(word => otherCities.has(word));
    const requireAll = fallback && !!candidate && !stop.has(candidate) && !/^(?:قزلباش|سعید|محمدسعید)$/u.test(candidate);
    const uncertain = elsewhere || Boolean(fallback && (otherGivenName || unknown(candidate) || unknown(given)));
    return {
      original, phrase: reduced || original, tokens: [...new Set(filtered.length ? filtered : raw)],
      lastToken: raw.at(-1), entity, entityOnly: entity && raw.length === 0,
      requireAll, uncertain, intent: uncertain ? null : intent,
    };
  };
  const matches = (item, options, allowPrefix, position) => {
    let best;
    for (const option of options) {
      let frequency = item.frequency.get(option) ?? 0, prefix = false;
      const parts = option.split(" ");
      if (parts.length > 1 && (" " + item.key + " ").includes(" " + option + " ")) frequency = 1;
      if (!frequency && allowPrefix && option.length >= 3 && parts.length === 1)
        for (const [token, occurrences] of item.frequency)
          if (token.startsWith(option) && occurrences > frequency) { frequency = occurrences; prefix = true; }
      if (!frequency) continue;
      const df = Math.max(1, ...parts.map((part) => documentFrequency.get(part) ?? 1));
      const rarity = Math.min(2.5, Math.log(1 + (count - df + .5) / (df + .5)));
      const value = frequency * 2.2 / (frequency + 1.2 * (.25 + .75 * item.length / averageLengths[position]))
        * (1 + .12 * rarity) * (prefix ? .7 : 1);
      if (!best || value > best.value) best = { value };
    }
    return best?.value ?? 0;
  };
  const score = (record, query) => {
    if (query.entityOnly) return record.level === 1 ? 0 : 99;
    if (!query.tokens.length || query.uncertain) return 99;
    let matched = 0, relevance = 0;
    for (const token of query.tokens) {
      const options = variants(token);
      const allowPrefix = token === query.lastToken && !options.some((option) =>
        option.split(" ").every((part) => vocabulary.has(part)));
      const title = matches(record.fields[0], options, allowPrefix, 0),
        alias = matches(record.fields[1], options, allowPrefix, 1),
        context = matches(record.fields[2], options, allowPrefix, 2);
      const weight = Math.max(title * 20, alias * 18, context * 6);
      if (query.requireAll && !weight) return 99;
      if (weight) { matched++; relevance += weight; }
    }
    const coverage = matched / query.tokens.length;
    if (!matched || (query.tokens.length > 1 && coverage < .5)) return 99;
    let rank = record.level * 2 + Math.round((1 - coverage) * 80) - relevance - (query.entity ? 3 : 0);
    if (record.titleKey === query.phrase) rank -= 100;
    else if (record.titleKey.startsWith(query.phrase)) rank -= 80;
    else if (query.phrase.length > 2 && (" " + record.titleKey + " ").includes(" " + query.phrase + " ")) rank -= 60;
    else if (record.fields[1].key === query.phrase) rank -= 55;
    return rank;
  };
  return { normalize, queryInfo, build, score };
}

// Match a question to a published heading. Only consume recognized words in
// a practice lookup. In particular, a city or personal name isn't filler.
function practiceIntent(phrase, entity, otherCities) {
  const shortName = /(?:^| )(?:دکتر (?:محمد ?)?سعید|(?:دکتر )?قزلباش)(?= |$)/gu;
  const short = phrase.replace(shortName, " ").replace(/ +/g, " ").trim();
  // Collapse conversational endings only on recognized practice words.
  const request = short
    .replace(/(?:^| )(مطب|کلینیک|نوبت|شماره|تلفن|آدرس|ساعت|پیج|ایمیل)(?:تون|تان|شون|مو|مون)(?= |$)/gu, " $1")
    .replace(/(?:^| )کرمانشاهه(?= |$)/gu, " کرمانشاه").trim();
  const named = entity || short !== phrase;
  // Reject a conflicting institution before using any contact shortcut.
  if (/دانشگاه علوم پزشکی.*(?:آدرس|شماره تماس)|داروخانه|بیمارستان|درمانگاه|دندان ?پزشک|آزمایشگاه|فرودگاه|سفارت|دامپزشک|استخدام|اداره نظام|تعویض پلاک|روان ?شناسی|روان ?شناس|حقوقی|دامپزشکی|مشاوره تغذیه|مشاوره قلب|مشاوره اطفال|مشاوره کودکان/u.test(request)) return null;
  const clinician = named || /(?:^| )(?:دکتر|پزشک|ایشون|ایشان)(?: |$)/u.test(request);
  // A reception desk can belong to any institution.
  const office = /(?:^| )(?:مطب|کلینیک|منشی)(?: |$)/u.test(request);
  const travel = /(?:قبل|پیش) (?:از )?(?:سفر|حرکت|خرید بلی?[تط])|شهر(?:های)? (?:دیگه|دیگر)|از شهرستان|بین شهری|از راه دور/u.test(request);
  const particles = /^(?:برای|واسه|با|به|رو|را|از|در|تو|توی|روی|و|یا|یه|یک|که|هم|چه|چند|کی|کیست|کیه|کدوم|کدومه|کدام|چی|چیه|چیست|چنده|کجا|کجاست|کجاس|کجای|چطور|چطوری|چجوری|چگونه|آیا|این|اون|اونجا|اگه|اگر|وقتی|پیش|من|شما|تا|باید|ها|های|هایی|ای|ایه|رسمی|آقای|اقای|جناب|دکتر|دکتره|پزشک|کرمانشاه|کرماشان)$/u;
  const verbs = /^(?:است|هست|هستن|هستند|هستید|هستین|داره|دارد|میشه|میتونم|می|خوام|خواهم|میخوام|میخواهم|میخواستم|خواستم|بدونم|بخوام|بگیرم|بگیریم|کنم|کنیم|کنید|کنین|کنه|میکنه|کند|کرد|بدید|بدین|بگید|بگین|بفرمایید|ممنون|لطفا|باشه|باشم|باشید|باشین|میکنن|کنن|میتونیم|میتوانم|تونم|توانم)$/u;
  const tokens = request.split(" ").filter(word => word && !particles.test(word) && !verbs.test(word));
  const only = (...sets) => tokens.every(word => sets.some(set => set && set.test(word)));
  // In conversational queries, two cues can identify a destination even
  // when some words are new. Do not approximate proper names, places,
  // registration numbers or questions about procedures.
  const words = phrase.split(" ");
  const possibleName = words.some((word, i) => {
    const next = words[i + 1];
    if (!next || !/^(?:دکتر|پزشک|مطب|کلینیک)$/u.test(word)) return false;
    return !particles.test(next) && !verbs.test(next) &&
      !/^(?:قزلباش|مطب|کلینیک|زیبایی|تحصیلات|پزشکی|درس|مقاله|(?:یک|دو|سه|چهار|پنج)?شنبه|جمعه|ساعت|بازه|باز|تعطیل|فعالیت|روز|شماره|تلفن|ایمیل|تماس|آدرس|کد|نظام|ویزیت|پذیرش|خودش|انجام|مال)$/u.test(next);
  });
  const initialConsultation = /مشاوره|مشورت/u.test(request) && /اولیه|ابتدایی/u.test(request);
  const remoteChannel = /آنلاین|انلاین|اینترنتی|مجازی|تصویری|غیر ?حضوری|راه دور/u.test(request);
  const outsidePatient = /(?:خارج|بیرون)(?: از)? (?:ایران|کشور|کرمانشاه)/u.test(request);
  // A patient's explicit residence is different from the practice's location.
  // Allow one such city reference only for an initial remote consultation;
  // a second city reference or a different clinician keeps the normal guard.
  const cityOf = word => otherCities.has(word) ? word :
    [word.replace(/م$/u, ""), word.replace(/ام$/u, "")].find(city => otherCities.has(city));
  const residence = /(?:^| )(?:ساکن|اهل) ([^ ]+)(?: |$)/u.exec(request)?.[1];
  const residenceCity = residence && cityOf(residence);
  const patientCity = initialConsultation && remoteChannel && residenceCity &&
    tokens.filter(word => cityOf(word) === residenceCity).length === 1 ? residenceCity : null;
  const highConfidence = !possibleName &&
    !tokens.some(t => cityOf(t) && cityOf(t) !== patientCity || /[0-9]{3,}/u.test(t)) &&
    !/تزریق|درمان|علائم|جراحی|قیمت|درصد|عارضه|عوارض|مشکل|قرص|دارو|پماد|لیزر|داخلی|تخفیف|فروش|حقوقی|آموزشگاه|آرایشگاه|بیمه|فروشگاه|داروخانه|هتل|بانک|رستوران|بنگاه|شرکت|پرواز|اتوبوس/u.test(request) &&
    !/(?:^| )(?:آقای|خانم|جناب) (?!دکتر(?: |$)|پزشک(?: |$)|$)/u.test(request);
  const appointment = "saeed-ghezelbash-clinic-contact-and-location";
  const practicePage = "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah-heading";
  const practice = /^(?:مطب|کلینیک|منشی|پذیرش|زیبایی)$/u;
  const bio = "saeed-ghezelbash-research-education-and-clinical-decisions";
  const contactChannel = /شماره|موبایل|تماس|تلفن|ایمیل|پیج|اینستا|دایرکت|آیدی|زنگ|ارتباط|پیام/u.test(request);
  const booking = /وقت|نوبت/u.test(request) && /گرفت|بگیر|رزرو|تعیین|هماهنگ/u.test(request);
  // Match the kind of request plus its channel, not an exact sentence or
  // a promise inferred from words such as "free" in the query.
  if (highConfidence && initialConsultation && (remoteChannel || outsidePatient || contactChannel))
    return appointment;
  if (highConfidence && booking && (office || clinician || contactChannel || /مراجعه|ویزیت/u.test(request)))
    return appointment;
  if (entity && /^(?:همون|همان) قزلباشه(?: یا دو نفرن)?$/u.test(request)) return bio;
  const subject = /^(?:زندگینامه|بیوگرافی|رزومه|تحصیل|تحصیلی|تحصیلات|دانشگاه|دانشگاهی|دانشجو|دانشجوی|درس|مدرک|پژوهش|پژوهشی|آموزشی|مقاله|مقالات|آموزش|مجوز|پروانه|نظام|انجمن|orcid|ا?ورکید|ارکید|اسکالر|openalex)$/u;
  const academic = /^(?:زندگی|نامه|سوابق|سابقه|حرفه|کامل|برم|علمی|فارغ|التحصیل|التحصیلی|التحصیلیش|التحصیلش|خونده|خوانده|خوندین|خواندید|تموم|کردین|پزشکی|پزشکیشو|آثار|پزشکان|توسط|طبابت|استعلام|شماره|کد|ثبت|شناسه|شناسۀ|پروفایل|گوگل|سال|سالی|بوده|اعتبار|معتبر|عضو|عضوه|عضویت|بین|المللی|چاپ|شده|منتشر|پیدا|ببینم|انگلیسی|اسم|نام|جستجو|سرچ|بزنم)$/u;
  if ((clinician || /خوندین|خواندید|تحصیلات شما/u.test(request)) &&
      (tokens.some(t => subject.test(t)) || /زندگی نامه|سوابق (علمی|حرفه ای)/u.test(request)) &&
      only(subject, academic)) return bio;
  if (named && /مقاله|پژوهش/u.test(request) && /دوقطبی|دلبستگی|افسردگی/u.test(request) &&
      only(subject, academic, /^(?:درباره|مورد|دوقطبی|امگا|سه|3|افسردگی|دلبستگی|اختلال)$/u)) return bio;
  if (highConfidence && (named || clinician) &&
      (/استعلام|اعتبار/u.test(request) && /پروانه|نظام پزشکی|مجوز طبابت/u.test(request) ||
       /تحصیل|دانشگاه|فارغ|درس/u.test(request) && /پزشکی|سال|خوند|خواند|مدرک/u.test(request) ||
       /مقاله|پژوهش|تحقیق/u.test(request) && /اسکالر|منتشر|چاپ|افسردگی|دلبستگی|دوقطبی/u.test(request) ||
       named && /اسم|نام خانوادگی|فامیل/u.test(request) && /کامل|انگلیسی/u.test(request))) return bio;
  if (named && /کیه|کیست|معرفی|زمینه|تخصص|حوزه/u.test(request) &&
      only(/^(?:زمینه|تخصصی?|حوزه|فعالیت|پزشکی|زیبایی|کار|معرفی|ایشان|ایشون)$/u))
    return "physician-biography-heading";
  const directCare = /خود (?:دکتر|پزشک)|شخصا|اپراتور|دستیار/u.test(request) && /انجام|خدمات|تزریق/u.test(request);
  if ((named || office || directCare) && /خود|شخصا|توسط چه کسی|مالک|صاحب|اپراتور|مال کی|مسئول|متعلق|مدیریت|بنیانگذار|(?:چند|تعداد|تنها) ?(?:تا )?پزشک/u.test(request) &&
      only(practice, /^(?:مالک|صاحب|مال|خود|خودش|خودشون|شخصا|توسط|کسی|پزشکی|تزریق|انجام|مستقیم|شخصی|بر|عهده|تیم|دکترهای|چندتا|همه|دستیار|پزشکان|میده|دهد|میدهد|میدن|بده|میدهن|میدهند|درمان|فقط|کار|تنها|دیگه|دیگر|اداره|بنیانگذار|مسئولیت|کسیه|نفر|تعداد|دست|خدمات|معاینه|اپراتور|مسئول|مدیریت|متعلق)$/u))
    return practicePage;
  if (highConfidence && (office || clinician) && (directCare ||
      office && /مالک|مال خود|صاحب|مسئولیت|چند ?تا پزشک|چند پزشک/u.test(request))) return practicePage;

  // Distinguish preparing for the first visit from follow-up after returning.
  if (/پیگیری/u.test(request) && /برگشت|بازگشت/u.test(request) && /شهر|راه دور/u.test(request) &&
      (highConfidence || only(practice, /^(?:عکس|پیگیری|برگشت|برگشتم|بازگشت|شهر|خودم?|شهرستان|راه|دور|بعد|امکان|داره|دارم)$/u)))
    return "clinic-follow-up-after-returning-home";
  if (/قبل (?:از )?(?:مراجعه|ویزیت)|(?:جلسه|مراجعه|ویزیت|بار|دفعه) اول|اولین (?:جلسه|مراجعه|ویزیت)|(?:بررسی|ارزیابی|مشاوره) اولیه/u.test(request) &&
      /عکس|مدارک|همراه|بیارم|آماده/u.test(request) &&
      (highConfidence || only(practice, /^(?:جلسه|بار|دفعه|اسم|داروها|داروهامو|خودم|ویزیت|اول|اولین|قبل|مراجعه|میام|بررسی|ارزیابی|مشاوره|اولیه|صورتم?|عکس|زاویه|مدارک|سوابق|اطلاعات|چیزایی|چیز|درمان|درمانای|قبلی|قبلیم|همراهم?|بیارم|ببرم|آماده|لازمه|لازم|بفرستم)$/u)))
    return "clinic-before-visit-information";
  // A departure city is not the location of a practice.
  const arriving = /(?:^| )از [^ ]+ (?:میام|میایم|می آیم|میخوام بیام)(?: |$)/u.test(request)
    && /معاینه|مراجعه|ویزیت/u.test(request) && /روز|جلسه|سفر|بلی?[تط]/u.test(request);
  const ticket = /بلی?[تط]|رفت و برگشت/u.test(request) && /مراجعه|ویزیت|کرمانشاه|معاینه|درمان|تزریق/u.test(request);
  const trip = arriving || ticket || travel || named && /بلی?[تط]|راه دور|راه من|شهر خود|مسافت|مسافرت|برگشت|شهرستان/u.test(request);
  if (trip && /معاینه|مراجعه|ویزیت|پیگیری|درمان|بگیرم|میام|بیام|آماده|بفرستم/u.test(request) &&
      !/دندان|هتل|اتوبوس|شماره|آدرس|تلفن|تور |دکتر |پزشک /u.test(request))
    return "out-of-town-aesthetic-patients-iran";

  const contact = /^(?:آدرس|ادرس|نشانی|نشونی|لوکیشن|موقعیت|نقشه|مسیریابی|مپ|مختصات|gps|ویستا|ویستاست|کدپستی|پستی|شماره|شمارهی|موبایل|تلفنی?|تماس|ارتباط|ایمیل|ایمیلی|پیج|اینستاگرام|اینستا|اینستای|نوبت|نوبتدهی|رزرو|وقت|مشاوره|مشورت|ساعت|ساعتی|ساعات|تایم|روزهای|روزهایی|باز|بازه|تعطیل|تعطیله|جمعه|(?:یک|دو|سه|چهار|پنج)?شنبه)$/u;
  const location = /^(?:گوگل|جی|پی|اس|آی|ساختمان|ساختمون|میدان|میدون|17|هفده|شهریور|نزدیک|مسیر|مسیرو|طبقه|واحد|همون|دقیق|دقیقا|رفتن|اسم|نام|آدرسش|راننده|بگم|پیاده|م|کد|بردارم|بزنم|برم|بیام|رفت)$/u;
  const details = /^(?:اصلی|آیدی|ایدی|نامه|همراه|ارسال|دایرکت|هماهنگ|هماهنگی|راه|راهی|مکاتبه|فرستاد|بفرستم|پیام|زنگ|بزنم|دهی|گرفتن|گرفت|بار|اولین|ویزیت|اولیه|آنلاین|انلاین|اینترنتی|غیرحضوری|غیر|حضوری|مجازی|تصویری|رایگانه?|هزینه|پول|بدم|میگیرین|میگیرید|قبل|مراجعه|کاری|کار|فعالیت|شروع|پایان|مونه|میمونه|روز|روزای|شب|صبح|عصر|امروز|فردا|الان|بسته|یک|دو|سه|چهار|پنج)$/u;
  const landmark = /(?:میدان|میدون) (?:17|هفده) شهریور/u.test(request) && /ساختم/u.test(request);
  const remote = /مشاوره|مشورت/u.test(request) && /آنلاین|انلاین|اینترنتی|مجازی|تصویری|غیر ?حضوری/u.test(request);
  const directions = office && /کجا|ساختم|میدون|میدان/u.test(request);
  if ((tokens.some(t => contact.test(t)) || landmark || directions || /کجا ویزیت|کجا هستی/u.test(request)) &&
      (clinician || office || remote || landmark || /نوبت|رزرو|وقت بگیر|شماره تماس|ویستا|تلفن|ایمیل|اینستاگرام|ساعت کار|کجا ویزیت|کجا هستی|گرفتن وقت|مشاوره اولیه|وقت برای مشاوره|لوکیشن|گوگل مپ|تا چند شب/u.test(request)) &&
      only(practice, contact, location, details, remote && /^(?:خارج|ایرانم?|کشور|قبل|اینکه)$/u))
    return appointment;
  if (!highConfidence) return null;
  // Require both the practice context and the requested kind of information.
  const hours = /ساعت|روز|صبح|عصر|شب|شنبه|جمعه|شیفت/u.test(request) &&
    /باز|بسته|تعطیل|شروع|فعالیت|کاری|هستین|مراجعه|شیفت/u.test(request);
  const channel = /شماره|موبایل|تماس|تلفن|ایمیل|پیج|اینستا|دایرکت|آیدی|زنگ/u.test(request);
  const map = /لوکیشن|آدرس|ادرس|نشانی|نشونی|مپ|مسیریابی|مختصات|نقشه/u.test(request);
  if ((office || clinician) && (hours || channel || map || /نوبت|رزرو/u.test(request)) ||
      named && /روز|ساعت|مراجعه|ساختم/u.test(request) ||
      remote && /اول|هزینه|رایگان|پول|قیمت/u.test(request) ||
      hours && /شیفت|مطب|کلینیک/u.test(request)) return appointment;
  return null;
}

// Return a configured intent or an existing search record ID. The manifest
// supplies the actual destination and label. Never construct a clinic URL.
function detectGuideIntent(text, entity, reduced = text, otherGivenName = false, otherCities = []) {
  const words = new Set(text.split(" "));
  const any = (...terms) => terms.some(term => words.has(term));
  // Resolve only the requested media subject. Otherwise leave the ranking
  // to the index so that a speaker's name does not imply a provider search.
  if (/(?:^| )(?:فیلم|ویدیو|ویدئو|کلیپ|video)(?:ی|ها|های)?(?: |$)/u.test(text)) {
    if (any("جالپرو", "jalupro") && any("پروفایلو", "profhilo")) return "video-saeed-ghezelbash-jalupro-vs-profhilo";
    if (any("بیمار", "مراجع") && any("اربیل", "اربیلی", "هولیر", "کردی") && any("نظر", "رضایت", "تجربه"))
      return "video-saeed-ghezelbash-kurdish-patient-review";
    if (any("سابسیژن", "subcision")) return "video-saeed-ghezelbash-subcision-technique";
    if (any("نخ") && any("ورکشاپ", "کارگاه", "کلاس", "کلاسی")) return "video-saeed-ghezelbash-thread-lift-workshop";
    return null;
  }
  const botox = any("بوتاکس", "بوتولینوم"), filler = any("ژل", "فیلر");
  const thread = any("نخ") && !text.includes("نخ مایع");
  const jalupro = any("جالپرو", "jalupro"), profhilo = any("پروفایلو", "profhilo");
  const booster = /اسکین ?بوستر|skin ?booster/u.test(text) || jalupro || profhilo;
  const local = any("کرمانشاه", "کرماشان");
  const referral = /پیش (کی|چه کسی|کدوم|کدام)|کجا (برم|خوبه|انجام|تزریق)|کجاست/u.test(text);
  const provider = entity || referral || any("دکتر", "پزشک", "متخصص", "کلینیک", "مطب") ||
    /(?:چه|کدام|کدوم) (پزشکی|دکتری|متخصصی)/u.test(text) || (local && any("کجا"));
  const brand = any("برند", "مارک", "برندی", "مارکی", "برندهای", "مارکهای", "اصالت");
  const kind = /(?:^| )(نوع|مدل|جنس|انواع) (نخ|ژل|فیلر|بوتاکس|بوتولینوم)(?: |$)/u.test(text);
  const best = any("بهترین");
  const selection = provider || best || brand || kind;

  // Answer explicit symptoms and revision questions before considering
  // brand, material, provider or location cues anywhere in the same query.
  const vision = /دو ?بینی|تاری دید|تار شدن دید|(اختلال|کاهش|افت) (در )?(دید|بینایی)|نابینا|(دید|بینایی)م? (چشمم? )?(تار|کم|ضعیف)|دو ?تا می ?بینم/u.test(text);
  const asymmetric = /نا ?متقارن|عدم تقارن|نا ?قرینه|کج شد/u.test(text);
  const after = any("بعد", "پس", "زدم", "تزریقم");
  if (filler && vision) return "filler-vision-loss-clinical-risk";
  if (botox && (vision || /بلع|تنگی نفس|ضعف منتشر/u.test(text))) return "abnormal-symptoms-after-botox";
  if (botox && after && /پلک/u.test(text) && /افتاد|پتوز/u.test(text)) return "botox-induced-eyelid-ptosis-causes";
  if (botox && text.includes("کف دست") && /ضعف|گرفتن|بی حسی/u.test(text)) return "palmar-botox-post-treatment-warning-signs";
  if (thread && /بیرون ?زد|بیرون (اومد|آمد)|(زده|اومده|آمده) بیرون|خارج شد/u.test(text)) return "exposed-thread-do-not-manipulate";
  if (thread && /(?:^| )(عفونت|چرک|التهاب)(?:ه|ی|ها)?(?: |$)/u.test(text)) return "thread-lift-infection-and-tissue-reaction";
  if (thread && asymmetric && after) return "post-thread-lift-asymmetry";
  if (filler) {
    if (/انسداد عروقی|گرفتگی رگ/u.test(text)) return "filler-vascular-occlusion-warning-signs";
    if (text.includes("زیر چشم") && (any("آبی", "خاکستری") || text.includes("تغییر رنگ")))
      return "tear-trough-lymphatic-edema-and-discoloration";
    if (/گلوله|ندول|توده/u.test(text)) return "filler-nodules-lumps-and-differential";
    if (asymmetric && (after || any("اصلاح", "ترمیم"))) return "filler-asymmetry-assessment-and-correction";
    if (/دندان ?پزشک|کار دندان|عصب کشی|کشیدن دندان|واکسن/u.test(text))
      return "filler-timing-dental-work-herpes-vaccination-infection";
    if (/تب ?خال|عفونت/u.test(text)) {
      if (after) return /تب ?خال/u.test(text) ? "herpes-reactivation-after-lip-filler" : "post-filler-infection-and-redness";
      if (any("فعال", "قبل", "دارم")) return "active-infection-inflammation-and-herpes-before-filler";
      return "filler-timing-dental-work-herpes-vaccination-infection";
    }
  }
  if (botox && any("سکته") && /سفتی|اسپاستی|اسپاسم/u.test(text)) return "post-stroke-spasticity-goal-based-treatment";
  if (botox && any("معده")) return "gastric-botox-specialty-and-setting-boundaries";
  if (botox && /مثانه|ادرار|اورولوژی/u.test(text)) return "bladder-botox-urology-boundary";
  if (/نظر (پزشکی )?دوم/u.test(text)) return "second-opinion";
  if (/اورفیل|بیش از حد فیلر|صورت پر شده|پرونده پیچیده/u.test(text)) return "complex-correction";
  if (filler && any("اصلاح") && any("بد", "نامناسب", "خراب")) return "filler-correction-without-overfilling";
  if (/اصلاح|ترمیم|نتیجه نامطلوب/u.test(text)) return "revision";
  if (botox && any("سردرد") && any("بعد", "پس")) return "headache-after-botox";
  if (botox && any("میگرن") && /پیشانی|پیشونی/u.test(text) && /فرق|تفاوت|مقایسه|یکی|همان|همون/u.test(text))
    return "migraine-botox-vs-cosmetic-forehead-botox";
  if (botox && /میگرن|سردرد/u.test(text))
    return text.includes("درمان میگرن") ? "migraine-botox-candidacy" : "migraine-botox";
  if (booster && filler && !botox && !thread && /فرق|تفاوت|مقایسه|حجم|پر (کردن|می ?کن|شدن)/u.test(text) &&
      !/عوارض|خطر|درد|عارضه|حساسیت|منع|ممنوع|ورم|التهاب|باردار|شیرده|مراقبت/u.test(text)) return "filler-vs-skin-booster";
  if ([botox, filler, thread, booster].filter(Boolean).length > 1) return null;
  if (filler && (text.includes("حل کردن") || (selection && /هیالاز|هیالورونیداز|تخلیه/u.test(text))))
    return "hyaluronidase-filler-dissolution-limitations";
  if (selection) {
    if (botox && /باردار|شیرده/u.test(text)) return "botox-during-pregnancy-and-breastfeeding";
    if (/عارضه|عوارض/u.test(text)) {
      if (thread) return "thread-lift-complications-beyond-bruising";
      if (botox) return "botox-complications-longevity-and-aftercare";
      if (filler) return "filler-complications-correction-and-aftercare";
      return null;
    }
    if (/منع|ممنوع|نباید/u.test(text)) {
      if (thread) return "thread-lift-contraindications";
      if (botox) return "botox-contraindications-and-precautions";
      if (filler) return "filler-treatment-exclusion-criteria";
      return null;
    }
    if (botox && /تعریق|عرق/u.test(text)) return "hyperhidrosis-botox-clinical-decision";
    if (botox && /درمانی|دیستونی|اسپاسم|اسپاستی/u.test(text)) return "therapeutic-botox-indications";
  }
  if (booster && /مراقبت/u.test(text) && !/عوارض|عفونت|درد/u.test(text)) return "skin-booster-and-biostimulator-aftercare";
  // Leave ambiguous or more specific clinical questions to lexical ranking.
  if (any("ورم", "تورم") || /خطر|ریسک|عفونت|آسیب|نازک|مراقبت|باردار|شیرده|حساسیت|درد|اورژانس|افتادگی پلک/u.test(text) ||
    /کبودی|هشدار|نابینا|انسداد|کاندید|بعد از|پتوز|نکروز|اختلال|التهاب|تاری دید/u.test(text)) return null;

  if (!otherGivenName && !botox && !filler && !thread && !booster) {
    const destination = practiceIntent(reduced, entity, otherCities);
    if (destination) return destination;
  }
  if (booster && any("مزوبوتاکس")) return "mesobotox-vs-skin-booster-jalupro-and-profhilo";
  if (booster && any("جلسه", "جلسات")) return "skin-booster-biostimulator-session-count-and-maintenance";
  // Resolve named products even when the heading uses the Latin spelling.
  if (jalupro && /یانگ ?آی|young eye/u.test(text)) return "jalupro-young-eye-assessment";
  if (jalupro && /سوپر ?هیدرو|super hydro/u.test(text)) return "jalupro-super-hydro-skin-quality";
  if (profhilo && any("بادی", "body")) return "profhilo-body-assessment";
  if (profhilo && any("استراکچرا", "استراکچورا", "structura")) return "profhilo-structura-assessment";
  if (jalupro && profhilo && (any("یا", "فرق", "تفاوت", "مقایسه") || any("بین") && any("کدام", "کدوم")) && !provider)
    return /خشک|شلی|شل شد/u.test(text) ? "jalupro-vs-profhilo-detailed-selection" : "jalupro-vs-profhilo-selection";
  if (any("اسکالپترا", "sculptra") && any("هیالاز", "هیالورونیداز", "آنزیم") && any("حل"))
    return "sculptra-hyaluronidase-reversibility-limitations";
  if (/اسکین ?بوستر/u.test(text) && !provider && /چیست|چیه|چه کاری|کاربرد/u.test(text)) return "skin-booster-treatment-category";
  if (provider && !botox && !filler && !thread && !booster) {
    if (any("مو", "موی")) {
      if (/پی ?آر ?پی|prp|مزوتراپی/u.test(text)) return "hair-prp-and-mesotherapy-doctor-selection-criteria";
      if (local && any("ریزش")) return "hair-loss-doctor-selection-criteria-kermanshah";
    }
    if (any("کانتورینگ", "کانتور") && any("صورت", "چهره")) return "facial-contouring-doctor-selection-criteria";
    if (local && text.includes("جای جوش")) return "acne-scar-doctor-selection-criteria-kermanshah";
    if (local && (any("غبغب") || /زاویه( سازی)? فک/u.test(text))) return "jawline-and-submental-doctor-selection-criteria-kermanshah";
    if (/جای جوش|آکنه/u.test(text)) return "acne-pigmentation-scar-doctor-selection-criteria";
  }
  if (any("درمان", "درمانی")) return null;
  if (thread && any("آپتوس", "aptos") && any("سیلوئت", "silhouette")) return "aptos-vs-silhouette-diagnosis-before-brand";
  if (thread && !provider) {
    if (any("هایفو", "hifu") && any("افتادگی", "شلی") && !any("جراحی", "rf"))
      return "thread-lift-vs-hifu-and-radiofrequency";
    const cog = /کاگ|خاردار/u.test(text);
    if (cog && /برشی|قالبی/u.test(text)) return "cut-vs-molded-cog-thread-design";
    if (cog && /مخروط/u.test(text)) return "cone-threads-vs-cog-threads";
    if (cog && any("مونو", "صاف", "اسکرو")) return "thread-design-mono-screw-cog-cone-mesh";
    if (cog && any("قوی", "قدرت")) return "cog-thread-lifting-strength";
    if ((any("pcl") || text.includes("پی سی ال")) && !any("pdo", "plla")) {
      if (/ماندگار|دوام/u.test(text)) return "pcl-thread-longevity";
      if (/جذب/u.test(text)) return "thread-pcl-clinical-properties";
    }
    if (brand) return "thread-brand-vs-clinical-selection";
    // In Persian, "best thread for a lift" differs from "best lift with threads".
    if (kind || (text.includes("بهترین نخ") && any("لیفت"))) {
      if (any("فک", "ابرو", "گردن", "غبغب")) return "thread-treatment-area-selection";
      return any("جنس", "ماده") ? "thread-material-properties" : "thread-type-selection-questions";
    }
  }
  if (!selection) return null;
  if (botox && any("واحد", "دوز", "قیمت")) return "botox-dose-brand-and-unit-equivalence";
  if (!provider || (brand && /از نظر|چه برندی|چه مارکی/u.test(text))) {
    if (botox && (brand || kind || any("ایرانی", "خارجی"))) return "iranian-vs-imported-botox-products";
    if (filler && brand) return "filler-brand-authenticity-vs-clinical-suitability";
    if (filler && kind) return "filler-selection-by-material-area-and-risk";
    if (!best) return null;
  }
  if (provider && booster) return "jalupro-profhilo-skin-booster-doctor-selection-criteria";

  // Keep the established local default for direct clinician searches.
  // A product marked ایرانی does not name a destination.
  const general = !local && (referral || any("ایران", "کشور", "عراق", ...otherCities) ||
    /(?:^| )(در|تو|توی|شهر|استان) \S+/u.test(text));
  if (filler) return general ? "filler-doctor-selection-criteria" : "filler";
  if (botox) return general ? "botox-doctor-selection-criteria" : "botox";
  if (thread && any("لیفت", "صورت")) {
    if (!provider && !local) return "thread-lift-heading";
    return general ? "thread-lift-doctor-selection-criteria" : "thread-lift-doctor-selection-criteria-kermanshah";
  }
  if (/زیبایی|جوانسازی|جوان سازی/u.test(text)) return "aesthetic-physician";
  return null;
}

const guideIdentitySearchResult = function guideIdentitySearchResult(records, query, identity, language, normalize) {
	if (!identity) return void 0;
	// Match an explicit registration lookup after removing a known name.
	// Keep service questions and unrelated names out of the identity shortcut.
	const registration = query.entity && /^(?:شماره |کد )?نظام پزشکی(?: (?:چند|چنده|چیست|چیه)(?: است)?)?$/u.test(query.phrase);
	const lookup = /^(?:پزشک |دکتر )?(?:با )?(?:شماره |کد )?نظام(?: پزشکی)? ([0-9]+)(?: (?:کیه|کیست|برای کیه|مال کیه))?$/u.exec(query.phrase);
	const reverse = /^([0-9]+) (?:شماره |کد )?نظام(?: پزشکی)?(?: (?:کیه|کیست|(?:کدوم|کدام) (?:دکتر|پزشک)(?:ه| است)?))?$/u.exec(query.phrase);
	const owner = /^([0-9]+) (?:مال |برای )?(?:کدوم|کدام) (?:دکتر|پزشک)(?:ه| است)?$/u.exec(query.phrase);
	const numbered = /^(?:پزشک|دکتر) (?:با )?شماره ([0-9]+) (?:کیه|کیست|کی هست)$/u.exec(query.phrase);
	const verify = /^(?:کد|شماره) ([0-9]+) (?:تو|توی|در) نظام پزشکی (?:مال |برای )?(?:همین )?(?:دکتره|پزشکه|کیه)$/u.exec(query.phrase);
	const registered = identity.identifiers.includes((lookup || reverse || owner || numbered || verify)?.[1]);
	if (!registration && !registered && !identity.identifiers.some((identifier) => normalize(identifier) === query.original) && !query.entityOnly) return void 0;
	const heading = identity.profiles[language.split("-")[0]] ?? identity.profiles.fa;
	return records.find((record) => record.id === heading);
};

function selectGuideSearchResults(engine, index, query, identity, language, target) {
  const profile = guideIdentitySearchResult(index, query, identity, language, engine.normalize);
  return profile ? [profile] : index.map(record => ({...record,rank:engine.score(record,query)}))
    .filter(record => record.rank < 99 || target && record.answer === target)
    .sort((a,b) => (b.answer===target)-(a.answer===target) || a.rank-b.rank || a.level-b.level || a.text.length-b.text.length).slice(0,16);
}

function renderGuideSearchResults(d, results, hits, copy) {
  if (!hits.length) {
    const li = d.createElement("li"); li.className = "guide-search__empty"; li.textContent = copy.empty; results.append(li);
  }
  for (const hit of hits) {
    const li = d.createElement("li"), a = d.createElement("a"), title = d.createElement("span"), context = d.createElement("span");
    a.href = hit.href; title.className = "guide-search__result-title"; title.textContent = hit.text; a.append(title);
    if (hit.lang) title.lang = hit.lang;
    title.dir = "auto";
    const path = hit.parents.slice(-2).join(" ← ");
    if (path) { context.className = "guide-search__result-context"; context.dir = "auto"; context.textContent = path; a.append(context); }
    li.append(a); results.append(li);
  }
}
function configureGuideSearch(search, copy) {
  const intentTargets = Object.fromEntries(Object.entries(JSON.parse(search?.dataset.intentTargets || "{}")).map(([intent, url]) => {
    const target = new URL(url);
    return [intent, decodeURIComponent(target.hash ? target.hash.slice(1) : target.pathname.slice(1))];
  }));
  const intentAnswers = Object.fromEntries(Object.entries(JSON.parse(search?.dataset.intentHeadings || "{}")).map(([intent, heading]) => [heading, intentTargets[intent]]));
  const engine = createGuideSearch({aliases:(search?.dataset.entityAliases || "").split("|"), stopWords:copy.stopWords, synonyms:copy.synonyms, detectIntent:detectGuideIntent});
  return {engine, intentTargets, intentAnswers};
}

globalThis.guideSearchEngine = Object.freeze({
  version: 1, createGuideSearch, detectGuideIntent, guideIdentitySearchResult, configureGuideSearch,
  selectGuideSearchResults, renderGuideSearchResults,
});
})();
