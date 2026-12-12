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
  if (/دانشگاه علوم پزشکی.*(?:آدرس|شماره تماس)|داروخانه|بیمارستان|درمانگاه|دندان ?پزشک|آزمایشگاه|فرودگاه|سفارت|دامپزشک|استخدام|اداره نظام|تعویض پلاک/u.test(request)) return null;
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
  const highConfidence = !possibleName &&
    !tokens.some(t => otherCities.has(t) || /[0-9]{3,}/u.test(t)) &&
    !/تزریق|درمان|علائم|جراحی|قیمت|درصد|عارضه|عوارض|مشکل|قرص|دارو|پماد|لیزر|داخلی|تخفیف|فروش|حقوقی|آموزشگاه|آرایشگاه|بیمه|فروشگاه|داروخانه|هتل|بانک|رستوران|بنگاه|شرکت|پرواز|اتوبوس/u.test(request) &&
    !/(?:^| )(?:آقای|خانم|جناب) (?!دکتر(?: |$)|پزشک(?: |$)|$)/u.test(request);
  const appointment = "saeed-ghezelbash-clinic-contact-and-location";
  const practicePage = "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah-heading";
  const practice = /^(?:مطب|کلینیک|منشی|پذیرش|زیبایی)$/u;
  const bio = "saeed-ghezelbash-research-education-and-clinical-decisions";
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
  const details = /^(?:اصلی|آیدی|ایدی|نامه|همراه|ارسال|دایرکت|هماهنگ|هماهنگی|راه|راهی|مکاتبه|فرستاد|بفرستم|پیام|زنگ|بزنم|دهی|گرفتن|گرفت|اولین|ویزیت|اولیه|آنلاین|انلاین|اینترنتی|غیرحضوری|غیر|حضوری|رایگانه?|هزینه|پول|بدم|میگیرین|میگیرید|قبل|مراجعه|کاری|کار|فعالیت|شروع|پایان|مونه|میمونه|روز|روزای|شب|صبح|عصر|امروز|فردا|الان|بسته|یک|دو|سه|چهار|پنج)$/u;
  const landmark = /(?:میدان|میدون) (?:17|هفده) شهریور/u.test(request) && /ساختم/u.test(request);
  const remote = /مشاوره|مشورت/u.test(request) && /آنلاین|انلاین|اینترنتی|غیر ?حضوری/u.test(request);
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
const waitForReaderLayout = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));

(() => {
  const d = document, cache = new Map(), origin = location.origin;
  const keyFor = (path) => path.replace(/\/$/, "") || "/";
  const focused = () => d.documentElement.dataset.routeView === "focused";
  const primaryArticle = () => d.querySelector("main article.medical-guide");
  let homeSource, homeState, expansion, expansionPath, expansionTicket, ticket = 0, navigationController;
  let documentReady = Boolean(primaryArticle()), fullSourceStatus = "idle", readerMode = "focused";
  let committedPath = keyFor(location.pathname);
  window.guideReaderState = () => ({documentReady, fullSourceStatus, readerMode, committedPath});

  // Read the current visible region without measuring every deferred source ID.
  // Headings keep their authored IDs when primary/context nodes are rebuilt.
  const captureReadingAnchor = () => {
    const root = d.querySelector("[data-guide-reader]") || primaryArticle();
    if (!root || !d.elementFromPoint) return null;
    let visible;
    for (const y of [Math.min(240, window.innerHeight * .25), Math.min(80, window.innerHeight * .1), 24]) {
      for (const fraction of [.5, .35, .65]) {
        const x = window.innerWidth * fraction, hit = d.elementFromPoint(x, y);
        if (!hit || !root.contains(hit) || hit.closest("[data-route-context],#guide-search")) continue;
        const caret = d.caretRangeFromPoint?.(x, y)?.startContainer;
        const parent = caret?.nodeType === 3 ? caret.parentElement : null;
        const candidate = parent && root.contains(parent) ? parent : hit;
        if (candidate && root.contains(candidate)) { visible = candidate; break; }
      }
      if (visible) break;
    }
    if (!visible) return null;
    let anchor = visible.closest("[id]");
    if (!anchor || !root.contains(anchor) || !anchor.matches("h1,h2,h3,h4,h5,h6,p,li,figcaption,video,table,td,th")) {
      const headings = root.querySelectorAll("h1[id],h2[id],h3[id],h4[id],h5[id],h6[id]");
      anchor = [...headings].reverse().find((node) => !node.closest("[data-route-context]") &&
        (node.contains(visible) || Boolean(node.compareDocumentPosition(visible) & 4)));
    }
    if (!anchor || !root.contains(anchor) || anchor.closest("[data-route-context],#guide-search")) return null;
    const top = anchor.getBoundingClientRect().top;
    return Number.isFinite(top) ? { id: anchor.id, top } : null;
  };
  let scrollPaused = true, scrollGeneration = 0, scrollTimer, lastScrollWrite = -Infinity, entrySequence = 0;
  const settledPositions = new Map();
  const rememberPosition = () => {
    const previous = window.history.state?.__completeGuideScroll;
    const position = { x: window.scrollX, y: window.scrollY, mode:readerMode,
      focus:d.activeElement?.id || null,
      entry: typeof previous?.entry === "string" ? previous.entry : `${performance.timeOrigin}-${++entrySequence}` };
    const anchor = captureReadingAnchor();
    if (anchor) position.anchor = anchor;
    settledPositions.set(position.entry, position);
    if (settledPositions.size > 100) settledPositions.delete(settledPositions.keys().next().value);
    return position;
  };
  window.readGuideScrollState = () => {
    const saved = window.history.state?.__completeGuideScroll;
    return settledPositions.get(saved?.entry) || saved;
  };
  // Focused documents are ready before the optional complete reader is loaded.
  window.saveGuideScrollState = () => {
    if (!documentReady || !primaryArticle() || keyFor(location.pathname) !== committedPath) return;
    const previous = window.history.state;
    const position = rememberPosition(), anchor = position.anchor;
    const saved = previous?.__completeGuideScroll;
    if (saved?.entry === position.entry && saved?.x === position.x && saved?.y === position.y &&
      saved?.mode === position.mode && saved?.focus === position.focus &&
      saved?.anchor?.id === anchor?.id && saved?.anchor?.top === anchor?.top) return;
    try {
      window.history.replaceState({
        ...(previous && typeof previous === "object" ? previous : {}),
        __completeGuideScroll: position,
        __completeGuideMode: readerMode,
      }, "");
      lastScrollWrite = performance.now();
    } catch { /* Native history remains usable if the browser refuses a write. */ }
  };
  const scheduleScrollState = () => {
    clearTimeout(scrollTimer);
    if (scrollPaused) return;
    const generation = scrollGeneration;
    scrollTimer = setTimeout(() => {
      requestAnimationFrame(() => requestAnimationFrame(() => {
        if (scrollPaused || generation !== scrollGeneration || !primaryArticle() || keyFor(location.pathname) !== committedPath) return;
        rememberPosition();
        const delay = 500 - (performance.now() - lastScrollWrite);
        if (delay <= 0) window.saveGuideScrollState();
        else scrollTimer = setTimeout(() => {
          if (!scrollPaused && generation === scrollGeneration) window.saveGuideScrollState();
        }, delay);
      }));
    }, 120);
  };
  window.pauseGuideScrollState = () => {
    clearTimeout(scrollTimer); scrollPaused = true;
    return ++scrollGeneration;
  };
  window.resumeGuideScrollState = (generation) => {
    if (generation !== scrollGeneration) return;
    scrollPaused = false; window.saveGuideScrollState();
  };
  window.addEventListener("scroll", scheduleScrollState, { passive: true });
  window.addEventListener("popstate", window.pauseGuideScrollState);
  window.addEventListener("pagehide", () => { if (!scrollPaused) window.saveGuideScrollState(); });
  const yieldReader = () => globalThis.scheduler?.yield ? scheduler.yield() : new Promise(resolve => setTimeout(resolve, 0));
  const fetchContent = async (path, { json = false, fingerprint, priority = "auto", signal } = {}) => {
    const controller = new AbortController();
    const cancel = () => controller.abort();
    if (signal?.aborted) controller.abort();
    else signal?.addEventListener("abort", cancel, {once:true});
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch(path, {
        credentials: "same-origin", headers: { Accept: json ? "application/json" : "text/html" },
        priority, signal: controller.signal,
      });
      // Reader requests always need a whole document, even when a valid
      // graph or JSON value fits in the returned byte range.
      if (!response.ok || response.status === 206 || response.headers.has("Content-Range"))
        throw new Error("Page unavailable");
      if (response.url && new URL(response.url).origin !== origin) throw new Error("Unexpected resource origin");
      if (fingerprint) {
        // Match the SHA-256 prefix used to name the asset before interpreting its bytes.
        const bytes = await response.arrayBuffer();
        const digest = await globalThis.crypto.subtle.digest("SHA-256", bytes);
        const actual = Array.from(new Uint8Array(digest, 0, 6), byte => byte.toString(16).padStart(2, "0")).join("");
        if (controller.signal.aborted || actual !== fingerprint) throw new Error("Guide resource hash mismatch");
        return JSON.parse(new TextDecoder().decode(bytes));
      }
      return json ? await response.json() : await response.text();
    } finally { clearTimeout(timeout); signal?.removeEventListener("abort", cancel); }
  };
  const fetchHtml = (path, signal) => fetchContent(path, {signal});
  const readerFingerprint = (path, kind) => {
    if (typeof path !== "string") return null;
    const match = /^[/]assets[/](guide|guide-meta)[.]([a-f0-9]{12})[.]json$/.exec(path);
    return match?.[1] === kind ? match[2] : null;
  };
  const fetchReaderContent = (path, kind, options = {}) => {
    const fingerprint = readerFingerprint(path, kind);
    if (!fingerprint) throw new Error("Guide resource unavailable");
    return fetchContent(path, {...options, json:true, fingerprint});
  };
  // Resolve the site's compact JSON-LD across scripts and nested declarations.
  // Full vocabulary and evidence validation belongs to the release checks.
  const list = value => value == null ? [] : [].concat(value);
  const address = (value, root) => {
    const id = value?.["@id"] ?? value;
    if (typeof id !== "string") return null;
    try { return new URL(id, root).href; } catch { return null; }
  };
  const schemaType = t => String(t).replace(/^(?:https?:\/\/schema\.org\/|schema:)/, "");
  const declarations = (documents, base, inspect) => {
    const visit = (node, root) => {
      if (!node || typeof node !== "object") return;
      if (Array.isArray(node)) { for (const child of node) visit(child, root); return; }
      for (const ctx of list(node["@context"])) {
        if (ctx && typeof ctx === "object" && "@base" in ctx)
          root = address(ctx["@base"], root) ?? undefined;
      }
      inspect(node, root);
      for (const key in node) {
        if (key !== "@context" && key !== "@value" && typeof node[key] === "object") visit(node[key], root);
      }
    };
    for (const document of documents) {
      if (!document?.["@context"]) return false;
      visit(document, base);
    }
    return true;
  };
  const homeProfile = (documents, base) => {
    const doctor = base + "#saeed-ghezelbash", pages = new Map();
    let person = false;
    if (!declarations(documents, base, (node, root) => {
      // Avoid resolving every bare IRI reference in the full graph.
      if (!node["@type"] && !node.url && !node.mainEntity) return;
      const types = list(node["@type"]).map(schemaType);
      const id = node["@id"] != null ? address(node, root) : null;
      if (id === doctor && (types.includes("Person") || types.includes("IndividualPhysician"))) person = true;
      if (types.includes("ProfilePage") || node.url || node.mainEntity) {
        const key = id ?? Symbol();
        const view = pages.get(key) ?? {profile:false, home:false, subjects:[]};
        if (types.includes("ProfilePage")) view.profile = true;
        if (list(node.url ?? node["@id"]).some(value => address(value?.["@value"] ?? value, root) === base)) view.home = true;
        for (const value of list(node.mainEntity)) view.subjects.push(address(value, root));
        pages.set(key, view);
      }
    })) return false;
    let matched = false;
    for (const view of pages.values()) {
      if (!view.profile || !view.home) continue;
      if (!view.subjects.length || !view.subjects.every(value => value === doctor)) return false;
      matched = true;
    }
    return matched && person;
  };
  const validArticleScripts = (scripts, article, url) => {
    const page = address(article.getAttribute("itemid"), url);
    if (!page || !scripts.length) return false;
    const active = [], ids = new Set(), types = new Map();
    for (const script of scripts) {
      if (script.hasAttribute("src") || (script.id && ids.has(script.id))) return false;
      if (script.id) ids.add(script.id);
      active.push(...[].concat(JSON.parse(script.textContent)));
    }
    const roles = ["mainEntity", "author", "reviewedBy", "publisher"];
    const claims = Object.fromEntries([...roles, "url"].map(key => [key, new Set()]));
    if (!declarations(active, url, (node, root) => {
      const id = address(node["@id"], root);
      if (!id) return;
      if (node["@type"]) {
        if (!types.has(id)) types.set(id, new Set());
        for (const type of list(node["@type"])) types.get(id).add(schemaType(type));
      }
      if (id !== page) return;
      for (const key of Object.keys(claims))
        for (const value of list(node[key])) claims[key].add(address(value?.["@value"] ?? value, root));
    })) return false;
    // Distinguish two pages about the same entity, such as practice and contact.
    if (!claims.url.size && page === url) claims.url.add(page);
    if (claims.url.size !== 1 || !claims.url.has(url)) return false;
    const kinds = types.get(page);
    if (!kinds || ![...kinds].some(t => t.endsWith("Page"))) return false;
    const doctor = canonicalOrigin + "/#saeed-ghezelbash";
    const physician = types.get(doctor);
    const medical = kinds.has("MedicalWebPage");
    if (medical || claims.author.size || claims.reviewedBy.size) {
      if (!physician?.has("Person") && !physician?.has("IndividualPhysician")) return false;
      if ((medical || claims.author.size) && !claims.author.has(doctor)) return false;
      if ((medical || claims.reviewedBy.size) && !claims.reviewedBy.has(doctor)) return false;
    }
    if ((medical || kinds.has("ProfilePage")) && !claims.mainEntity.size) return false;
    for (const role of roles) {
      const expected = new Set();
      for (const item of article.querySelectorAll('[itemprop~="' + role + '"]')) {
        // A video publisher or a paper's author is not the page author.
        if (item.parentElement.closest("[itemscope]") !== article) continue;
        const id = address(item.getAttribute("itemid"), url);
        if (!id || !types.has(id)) return false;
        if (role === "mainEntity" && !item.getAttribute("itemtype")?.split(/\s+/)
          .some(type => types.get(id).has(schemaType(type)))) return false;
        expected.add(id);
      }
      const actual = claims[role];
      if (!expected.size && role !== "mainEntity") continue;
      if (expected.size !== actual.size || [...expected].some(id => !actual.has(id))) return false;
    }
    return true;
  };
  // Earlier releases paired the profile with a separate inert graph. The
  // current graph is itself active JSON-LD and travels with other scripts.
  const graphNodes = doc => [...doc.querySelectorAll('script[type="application/json"]')].filter(node => {
    if (node.id === "canonical-entity-graph") return true;
    if (!node.textContent.includes('"@graph"')) return false;
    try {
      const data = JSON.parse(node.textContent);
      const link = doc.head.querySelector('link[rel="canonical"]');
      const base = new URL(link?.getAttribute("href") || location.href, origin).origin + "/";
      return data?.["@graph"] && homeProfile([data], base);
    } catch { return false; }
  });
  const validHomeScripts = (scripts, graph) => {
    if (graph && graph.type !== "application/json") return false;
    const ids = new Set(), active = [];
    for (const script of graph ? [...scripts, graph] : scripts) {
      if (script.hasAttribute("src") || (script.id && ids.has(script.id))) return false;
      if (script.id) ids.add(script.id);
      const data = JSON.parse(script.textContent);
      if (script === graph) {
        if (!data?.["@graph"] || !homeProfile([data], canonicalOrigin + "/")) return false;
      } else active.push(...[].concat(data));
    }
    return homeProfile(active, canonicalOrigin + "/");
  };
  const snapshot = (doc, takeArticle = false) => {
    const article = doc.querySelector("article.medical-guide");
    // The profile graph follows the introduction in the streamed HTML. Keep it outside
    // the editable article before taking a snapshot or resolving Range paths.
    for (const data of doc.querySelectorAll('main article > script[type="application/ld+json"]'))
      doc.head.append(data);
    const scope = doc.getElementById("guide-reader-scope");
    const copy = node => node && d.importNode(node, true);
    const scripts = [...doc.querySelectorAll('script[type="application/ld+json"]')].map(copy);
    return {
      title: doc.title,
      lang: doc.documentElement.getAttribute("lang"),
      dir: doc.documentElement.getAttribute("dir"),
      article: article && (takeArticle ? d.adoptNode(article) : copy(article)),
      sourceSignature: doc.head.querySelector('meta[name="guide-source-signature"]')?.getAttribute("content"),
      scope: scope ? JSON.parse(scope.textContent) : null,
      sourceMarker: copy(doc.head.querySelector('meta[name="guide-source-signature"]')),
      searchMarker: copy(doc.head.querySelector('meta[name="guide-search-resource"]')),
      scopeScript: copy(scope),
      metas: [...doc.head.querySelectorAll('meta[name="description"],meta[name="author"],meta[property^="og:"],meta[property^="profile:"],meta[name^="twitter:"]')].map(copy),
      canonical: copy(doc.head.querySelector('link[rel="canonical"]')),
      alternates: [...doc.head.querySelectorAll('link[rel="alternate"][hreflang]')].map(copy),
      identityLinks: [...doc.head.querySelectorAll('link[rel="about"],link[rel="me"]')].map(copy),
      scripts,
      canonicalGraphScript: copy(graphNodes(doc)[0]),
      searchUi: copy(doc.getElementById("guide-search")),
      quickActionsUi: copy(doc.querySelector(".quick-actions")),
    };
  };
  const initialArticle = primaryArticle();
  initialArticle?.setAttribute("data-guide-primary", "");
  if (initialArticle) for (const attr of ["lang", "dir"]) {
    const value = initialArticle.getAttribute(attr) || d.documentElement.getAttribute(attr);
    if (value) initialArticle.setAttribute(attr, value);
  }
  const initialState = snapshot(d);
  const canonicalOrigin = new URL(initialState.canonical?.getAttribute("href") || location.href, origin).origin;
  const isPageDocument = (doc, path, deferredHomeMetadata = false) => {
    const canonical = doc.head.querySelector('link[rel="canonical"]');
    const article = doc.querySelector("article.medical-guide");
    if (!canonical || !article || doc.head.querySelectorAll('link[rel="canonical"]').length !== 1) return false;
    // DOMParser closes a truncated article at EOF. Both direct and deferred
    // documents carry the localized Reader controls after the article, in
    // either order. Require them before caching or adopting the article.
    for (const control of [doc.getElementById("guide-search"), doc.querySelector(".quick-actions")]) {
      if (!control || article.contains(control) ||
          !(article.compareDocumentPosition(control) & Node.DOCUMENT_POSITION_FOLLOWING)) return false;
    }
    try {
      const url = new URL(canonical.getAttribute("href"), canonicalOrigin);
      const signature = doc.head.querySelector('meta[name="guide-source-signature"]')?.content;
      const scope = doc.getElementById("guide-reader-scope");
      const scopeValue = scope && JSON.parse(scope.textContent);
      const boundary = value => value && Array.isArray(value.path) && value.path.length <= 64 &&
        value.path.every(index => Number.isInteger(index) && index >= 0) && Number.isInteger(value.offset) && value.offset >= 0;
      const scripts = [...doc.querySelectorAll('script[type="application/ld+json"]')];
      if (url.origin !== canonicalOrigin || keyFor(url.pathname) !== path || url.search || url.hash ||
        signature !== initialState.sourceSignature) return false;
      if (path === "/") {
        const graphs = graphNodes(doc);
        if (deferredHomeMetadata) return !graphs.length && !scripts.length;
        return graphs.length <= 1 && validHomeScripts(scripts, graphs[0]);
      }
      return validArticleScripts(scripts, article, url.href) &&
        scopeValue?.schemaVersion === 1 && scopeValue.sourceSignature === signature &&
        boundary(scopeValue.insertion) && Array.isArray(scopeValue.ranges) && scopeValue.ranges.length > 0 &&
        scopeValue.ranges.every(range => boundary(range.start) && boundary(range.end));
    } catch { return false; }
  };
  cache.set(keyFor(location.pathname), initialState);
  if (!focused() && initialArticle) {
    homeState = initialState;
    homeSource = homeState.article;
    fullSourceStatus = "ready";
  }

  const point = (root, value) => {
    if (!value || !Array.isArray(value.path) || value.path.length > 64 ||
      !Number.isInteger(value.offset) || value.offset < 0) throw new Error("Invalid guide boundary");
    let node = root;
    for (const index of value.path) {
      if (!Number.isInteger(index) || index < 0 || !node.childNodes[index])
        throw new Error("Missing guide boundary");
      node = node.childNodes[index];
    }
    const length = node.nodeType === 3 || node.nodeType === 8 ? node.data.length : node.childNodes.length;
    if (value.offset > length) throw new Error("Invalid guide boundary offset");
    return { node, offset: value.offset };
  };
  const partition = async (primary, state) => {
    const scope = state.scope;
    if (!homeSource || !scope || scope.schemaVersion !== 1 || !scope.sourceSignature ||
      scope.sourceSignature !== homeState.sourceSignature || state.sourceSignature !== homeState.sourceSignature ||
      !Array.isArray(scope.ranges) || !scope.ranges.length)
      throw new Error("Guide source changed");
    const full = homeSource.cloneNode(true);
    await yieldReader();
    // Resolve every path against the intact source, including inert scripts,
    // whitespace and comments, before any live Range deletes adjust its tree.
    const ranges = scope.ranges.map(({ start, end }) => {
      const first = point(full, start), last = point(full, end), range = d.createRange();
      range.setStart(first.node, first.offset);
      range.setEnd(last.node, last.offset);
      if (range.collapsed) throw new Error("Empty guide boundary");
      return range;
    });
    for (let index = 1; index < ranges.length; index++) {
      const previous = ranges[index - 1].cloneRange(), next = ranges[index].cloneRange();
      previous.collapse(false); next.collapse(true);
      if (previous.compareBoundaryPoints(0, next) > 0) throw new Error("Overlapping guide boundaries");
    }
    const insertion = point(full, scope.insertion), anchor = d.createRange();
    anchor.setStart(insertion.node, insertion.offset); anchor.collapse(true);
    for (const range of [...ranges].reverse()) range.deleteContents();
    await yieldReader();
    const prefix = d.createRange();
    prefix.setStart(full, 0); prefix.setEnd(anchor.startContainer, anchor.startOffset);
    const before = prefix.extractContents(), after = d.createDocumentFragment();
    after.append(...full.childNodes);
    const seen = new Set([...primary.querySelectorAll("[id]")].map((node) => node.id));
    if (primary.id) seen.add(primary.id);
    for (const fragment of [before, after]) {
      // Context is visible source content, never another page's discovery graph.
      for (const script of fragment.querySelectorAll("script,meta[itemprop],link[itemprop]")) script.remove();
      // Only the current primary page can own structured claims. A Range may
      // split a profile or leave an itemref pointing to a different page.
      const attributes = ["itemscope","itemprop","itemref","itemtype","itemid"];
      for (const element of fragment.querySelectorAll("[itemscope],[itemprop],[itemref],[itemtype],[itemid]"))
        for (const key of attributes) element.removeAttribute(key);
      for (const link of fragment.querySelectorAll('a[rel~="me"]')) {
        link.relList.remove("me");
        if (!link.rel) link.removeAttribute("rel");
      }
      for (const image of fragment.querySelectorAll("img")) {
        image.setAttribute("loading", "lazy");
        if (image.getAttribute("fetchpriority") === "high") image.setAttribute("fetchpriority", "auto");
      }
      for (const node of fragment.querySelectorAll("[id]")) {
        if (seen.has(node.id)) node.removeAttribute("id");
        else seen.add(node.id);
      }
      // The focused resource owns the reader's sole H1.
      for (const heading of fragment.querySelectorAll("h1")) {
        const replacement = d.createElement("h2");
        for (const attr of heading.attributes) replacement.setAttribute(attr.name, attr.value);
        replacement.append(...heading.childNodes); heading.replaceWith(replacement);
      }
      await yieldReader();
    }
    return { before, after };
  };
  const readingAnchor = () => {
    const controls = d.activeElement?.closest("[data-guide-mode-controls]");
    if (controls) return { node: controls, rect: controls.getBoundingClientRect() };
    const anchor = captureReadingAnchor();
    return anchor ? { id: anchor.id, rect: { top: anchor.top } } : null;
  };
  const restoreAnchor = async (position, current) => {
    const anchor = position.node ?? d.getElementById(position.id);
    if (!anchor) return;
    anchor.closest(".render-chunk")?.classList.add("is-target-chunk");
    for (let parent = anchor; parent; parent = parent.parentElement)
      if (parent.localName === "details") parent.open = true;
    const align = () => {
      const delta = anchor.getBoundingClientRect().top - position.rect.top;
      if (Math.abs(delta) > 1) window.scrollBy({ top: delta, behavior: "instant" });
    };
    align();
    let interrupted = false;
    const stop = () => { interrupted = true; };
    const interactionTypes = ["pointerdown", "wheel", "keydown", "touchstart"];
    for (const type of interactionTypes) window.addEventListener(type, stop, { passive: true });
    try {
      // Newly visible complete-guide chunks can change the layout around main.
      for (let pass = 0; pass < 2; pass++) {
        await waitForReaderLayout();
        if (interrupted || !current() || !anchor.isConnected) return;
        align();
      }
    } finally {
      for (const type of interactionTypes) window.removeEventListener(type, stop);
    }
  };
  const reusePlayers = (roots, players) => {
    for (const root of roots) for (const video of root.querySelectorAll("video[id]")) {
      const existing = players.get(video.id);
      if (existing) { video.replaceWith(existing); players.delete(video.id); }
    }
  };
  const prepareReader = async (state, path, preservePrimary, mode = readerMode) => {
    if (!state.article || !primaryArticle() || !d.getElementById("main-content"))
      throw new Error("Reader unavailable");
    const candidate = preservePrimary ? primaryArticle() : state.article.cloneNode(true);
    return { candidate, mode, context: path === "/" || mode === "focused" ? null : await partition(candidate, state) };
  };
  const commitReader = ({ candidate, context, mode }, path, preservePrimary = false) => {
    const article = primaryArticle(), main = d.getElementById("main-content");
    const oldWrapper = d.querySelector("[data-guide-reader]");
    const samePage = path === committedPath;
    if (!samePage) for (const video of d.querySelectorAll("video")) video.pause();
    const players = new Map([...d.querySelectorAll("video[id]")].filter(() => samePage).map((video) => [video.id, video]));
    const playing = [...players.values()].filter((video) => !video.paused);
    const search = d.getElementById("guide-search");
    const searchFocus = search?.contains(d.activeElement) ? d.activeElement : null;
    const articleFocus = preservePrimary && article.contains(d.activeElement) ? d.activeElement : null;
    const openDetails = new Set([...d.querySelectorAll("details[id][open]")].map((node) => node.id));
    if (!preservePrimary) {
      reusePlayers([candidate], players);
      for (const script of candidate.querySelectorAll("script")) script.remove();
      for (const attr of [...article.attributes]) article.removeAttribute(attr.name);
      for (const attr of candidate.attributes) article.setAttribute(attr.name, attr.value);
      article.replaceChildren(...candidate.childNodes);
    } else {
      for (const video of article.querySelectorAll("video[id]")) players.delete(video.id);
    }
    article.setAttribute("data-guide-primary", "");
    if (!context) {
      if (oldWrapper) { oldWrapper.before(main); oldWrapper.remove(); }
    } else {
      reusePlayers([context.before, context.after], players);
      const wrapper = d.createElement("div");
      wrapper.className = "guide-reader"; wrapper.setAttribute("data-guide-reader", "");
      for (const attr of ["lang", "dir"]) {
        const value = homeState.article.getAttribute(attr) || homeState[attr];
        if (value) wrapper.setAttribute(attr, value);
      }
      const aside = (fragment, side) => {
        const node = d.createElement("aside");
        node.className = "medical-guide guide-context";
        node.setAttribute("data-guide-context", side);
        node.setAttribute("aria-label", side === "before" ? "بخش‌های پیشین راهنمای کامل" : "بخش‌های بعدی راهنمای کامل");
        // A split section may retain a label whose heading is now in main.
        // Name that partial region with its context, rather than announcing
        // several different landmarks as the same complete clinical section.
        for (const section of fragment.querySelectorAll("section[aria-labelledby]")) {
          const ids = section.getAttribute("aria-labelledby").split(/\s+/).filter(Boolean);
          if (ids.some((id) => section.querySelector('[id="' + CSS.escape(id) + '"]'))) continue;
          const label = ids.map((id) => homeSource.querySelector('[id="' + CSS.escape(id) + '"]')?.textContent?.trim())
            .filter(Boolean).join(" ");
          if (label) {
            section.setAttribute("aria-label", label + " — " + node.getAttribute("aria-label"));
            section.removeAttribute("aria-labelledby");
          }
        }
        for (const attr of ["lang", "dir"]) {
          const value = wrapper.getAttribute(attr);
          if (value) node.setAttribute(attr, value);
        }
        node.append(fragment); return node;
      };
      if (oldWrapper) oldWrapper.before(wrapper); else main.before(wrapper);
      wrapper.append(aside(context.before, "before"), main, aside(context.after, "after"));
      oldWrapper?.remove();
    }
    // Search owns event listeners and an active query. Move that live subtree
    // to its source launcher instead of replacing it with an inert clone.
    if (search) {
      for (const clone of d.querySelectorAll("#guide-search")) if (clone !== search) clone.remove();
      const launcher = d.querySelector("[data-guide-search-open]");
      if (launcher) launcher.replaceWith(search);
      else if (!search.isConnected) main.insertBefore(search, article);
      if (searchFocus && d.activeElement !== searchFocus) searchFocus.focus({ preventScroll: true });
    }
    for (const video of playing) if (video.isConnected && video.paused) video.play().catch(() => {});
    for (const node of d.querySelectorAll("details[id]")) if (openDetails.has(node.id)) node.open = true;
    documentReady = true; readerMode = mode;
    if (mode === "focused" && path !== "/") d.documentElement.dataset.routeView = "focused";
    else delete d.documentElement.dataset.routeView;
    d.documentElement.dataset.readerMode = mode;
    for (const node of d.querySelectorAll("[data-guide-expand]")) node.hidden = mode === "expanded";
    for (const node of d.querySelectorAll("[data-guide-return]")) node.hidden = mode !== "expanded";
    for (const node of d.querySelectorAll("[data-guide-expand-status]")) node.textContent = "";
    // Reparenting main can clear focus, and the previous mode link is hidden.
    const modeControls = articleFocus?.closest("[data-guide-mode-controls]");
    const nextFocus = modeControls?.querySelector(mode === "expanded" ? "[data-guide-return]" : "[data-guide-expand]") || articleFocus;
    if (nextFocus && d.activeElement !== nextFocus) nextFocus.focus({ preventScroll: true });
  };
  const commitMetadata = (state) => {
    d.title = state.title;
    for (const attr of ["lang", "dir"]) if (state[attr]) {
      d.documentElement.setAttribute(attr, state[attr]);
      d.body.setAttribute(attr, state[attr]);
    }
    for (const node of graphNodes(d)) node.remove();
    for (const node of d.head.querySelectorAll('meta[name="description"],meta[name="author"],meta[property^="og:"],meta[property^="profile:"],meta[name^="twitter:"],meta[name="guide-source-signature"],meta[name="guide-search-resource"],#guide-reader-scope,link[rel="canonical"],link[rel="alternate"][hreflang]')) node.remove();
    for (const node of d.head.querySelectorAll('link[rel="about"],link[rel="me"]')) node.remove();
    for (const node of d.querySelectorAll('script[type="application/ld+json"]')) node.remove();
    for (const node of [...state.metas, state.sourceMarker, state.searchMarker, state.scopeScript, state.canonical, ...state.alternates, ...state.identityLinks].filter(Boolean))
      d.head.append(node.cloneNode(true));
    if (!state.identityLinks.some(link => link.rel === "me")) {
      for (const link of d.body.querySelectorAll('a[rel~="me"]')) {
        link.relList.remove("me");
        if (!link.rel) link.removeAttribute("rel");
      }
    }
    for (const node of state.scripts) d.head.append(node.cloneNode(true));
    if (state.canonicalGraphScript) d.head.append(state.canonicalGraphScript.cloneNode(true));
    const search = d.getElementById("guide-search"), ui = state.searchUi;
    if (search && ui) {
      for (const attr of ["aria-label","lang","dir","data-copy"]) {
        const value = ui.getAttribute(attr); if (value !== null) search.setAttribute(attr,value);
      }
      const input = search.querySelector("input"), destination = ui.querySelector("input");
      for (const attr of ["aria-label","placeholder"]) if (destination?.hasAttribute(attr)) input?.setAttribute(attr,destination.getAttribute(attr));
      const results = search.querySelector("ol");
      if (results) results.setAttribute("aria-label",ui.querySelector("ol")?.getAttribute("aria-label") || "");
    }
    const quickActions = d.querySelector(".quick-actions"), quickActionsUi = state.quickActionsUi;
    if (quickActions && quickActionsUi) {
      for (const attr of ["lang", "dir", "aria-label"]) quickActions.setAttribute(attr, quickActionsUi.getAttribute(attr));
      // Keep the live links, including the back-to-top control's listeners.
      for (const link of quickActions.querySelectorAll("[data-quick-action]")) {
        const destination = quickActionsUi.querySelector('[data-quick-action="' + CSS.escape(link.dataset.quickAction) + '"]');
        if (!destination) continue;
        for (const attr of ["aria-label", "title"]) {
          if (destination.hasAttribute(attr)) link.setAttribute(attr, destination.getAttribute(attr));
          else link.removeAttribute(attr);
        }
        const label = link.querySelector("[data-quick-action-label]");
        if (label) label.textContent = destination.querySelector("[data-quick-action-label]").textContent;
      }
    }
  };
  // One transaction prepares a focused document before history or visible HTML
  // changes. Independent Search and complete-source fetches have their own life.
  window.prepareGuidePage = async (path, {mode = readerMode} = {}) => {
    const key = keyFor(path), current = ++ticket;
    navigationController?.abort();
    const controller = navigationController = new AbortController();
    try {
      if (mode !== "focused" && mode !== "expanded") return null;
      if (!cache.has(key)) {
        const doc = new DOMParser().parseFromString(await fetchHtml(key, controller.signal), "text/html");
        if (!isPageDocument(doc, key)) return null;
        cache.set(key, snapshot(doc, true));
      }
      const state = cache.get(key);
      if (state.sourceSignature !== initialState.sourceSignature) return null;
      if (mode === "expanded" && !await loadFullSource()) return null;
      // Validate the entire deferred snapshot before committing any part of it.
      // V3 keeps the full JSON-LD in active scripts. V1/V2 also carried an
      // inert graph whose bytes still need restoring for those older releases.
      if (key === "/" && state.metadataPath) {
        const metadata = await fetchReaderContent(state.metadataPath, "guide-meta", {signal:controller.signal});
        const version = metadata.schemaVersion, fullGraph = metadata.canonicalGraph;
        if (![1, 2, 3].includes(version) || metadata.sourceSignature !== state.sourceSignature ||
          !Array.isArray(metadata.scripts) || (version === 3 ? fullGraph != null : !fullGraph)) return null;
        const dataScript = ({id,text,document}, type, structured) => {
          if (structured) {
            if (!document || typeof document !== "object" || text != null) throw new Error("Invalid Reader document");
            text = JSON.stringify(document)
              .replaceAll("<", "\\u003c")
              .replaceAll(String.fromCodePoint(0x2028), "\\u2028")
              .replaceAll(String.fromCodePoint(0x2029), "\\u2029");
          }
          if (typeof text !== "string" || (id != null && typeof id !== "string"))
            throw new Error("Invalid Reader metadata");
          const script = d.createElement("script"); script.type = type;
          if (id) script.id = id;
          script.textContent = text; return script;
        };
        const scripts = metadata.scripts.map(item => dataScript(item, "application/ld+json", version === 3));
        const canonicalGraphScript = fullGraph && dataScript(fullGraph, "application/json", version === 2);
        if (!validHomeScripts(scripts, canonicalGraphScript)) return null;
        state.scripts = scripts;
        state.canonicalGraphScript = canonicalGraphScript;
        state.metadataPath = undefined;
      }
      if (current !== ticket || controller.signal.aborted) return null;
      const unchanged = key === committedPath && mode === readerMode;
      const prepared = unchanged ? null : await prepareReader(state, key, false, mode);
      if (current !== ticket || controller.signal.aborted) return null;
      return {state, path:key, prepared, mode, ticket:current};
    } catch { return null; }
  };
  window.commitGuidePage = transaction => {
    if (!transaction || transaction.ticket !== ticket) return false;
    const {state,path,prepared} = transaction;
    if (prepared) {
      commitReader(prepared, path);
      commitMetadata(state);
      committedPath = path;
      d.dispatchEvent(new CustomEvent("guide:primary-changed"));
    }
    return true;
  };
  window.syncGuidePageState = async (path, options) =>
    window.commitGuidePage(await window.prepareGuidePage(path, options));

  let manifestPromise, manifest;
  window.ensureGuideSearchManifest = () => {
    if (manifest) return Promise.resolve(manifest);
    if (manifestPromise) return manifestPromise;
    manifestPromise = (async () => {
      const path = initialState.searchMarker?.content;
      const match = /^[/]assets[/]guide-search[.]([a-f0-9]{12})[.]json$/.exec(path || "");
      if (!match) throw new Error("Search unavailable");
      // HTTPS releases verify bytes before search data is interpreted.
      // Retain the old schema and signature checks on plain HTTP test hosts.
      const fingerprint = globalThis.crypto?.subtle || globalThis.isSecureContext ? match[1] : undefined;
      const data = await fetchContent(path, {json:true, fingerprint});
      const localUrl = value => {
        if (typeof value !== "string" || !value.startsWith("/") || value.startsWith("//")) return false;
        const url = new URL(value, origin);
        return url.origin === origin && !url.search;
      };
      if (data.schemaVersion !== 1 || data.sourceSignature !== initialState.sourceSignature ||
        !Array.isArray(data.records) || !data.records.length || !data.anchors || Array.isArray(data.anchors) ||
        !Object.values(data.anchors).every(localUrl) || !data.records.every(record =>
          typeof record.id === "string" && typeof record.text === "string" && localUrl(record.href) &&
          Number.isInteger(record.level) && record.level >= 1 && record.level <= 6 &&
          Array.isArray(record.parents) && record.parents.every(value => typeof value === "string") &&
          typeof record.retrievalAlias === "string")) throw new Error("Search source changed");
      if (data.identity && (!Array.isArray(data.identity.identifiers) ||
        !data.identity.identifiers.every(value => typeof value === "string") || !data.identity.profiles ||
        !Object.values(data.identity.profiles).every(id => data.records.some(record => record.id === id)))) {
        throw new Error("Search identity changed");
      }
      manifest = data;
      return data;
    })().finally(() => { manifestPromise = undefined; });
    return manifestPromise;
  };

  let sourceRequest;
  const loadFullSource = () => {
    if (fullSourceStatus === "ready") return Promise.resolve(true);
    if (sourceRequest) return sourceRequest;
    fullSourceStatus = "loading";
    sourceRequest = (async () => {
      try {
        let home, metadataPath;
        const resourcePath = d.head.querySelector('meta[name="guide-reader-resource"]')?.content;
        try {
          const resource = await fetchReaderContent(resourcePath, "guide", {priority:"low"});
          if (resource.schemaVersion !== 1 || resource.sourceSignature !== initialState.sourceSignature ||
            typeof resource.html !== "string" || !readerFingerprint(resource.metadataPath, "guide-meta"))
            throw new Error("Guide source changed");
          await yieldReader();
          home = new DOMParser().parseFromString(resource.html, "text/html");
          metadataPath = resource.metadataPath;
        } catch {
          home = new DOMParser().parseFromString(await fetchHtml("/"), "text/html");
        }
        if (!isPageDocument(home, "/", Boolean(metadataPath))) throw new Error("Guide source changed");
        homeState = snapshot(home, true); homeState.metadataPath = metadataPath;
        homeSource = homeState.article;
        cache.set("/", homeState);
        fullSourceStatus = "ready";
        return true;
      } catch { fullSourceStatus = "error"; return false; }
      finally { sourceRequest = undefined; }
    })();
    return sourceRequest;
  };
  window.expandCompleteGuide = () => {
    if (readerMode === "expanded") return Promise.resolve(true);
    if (expansion && expansionPath === committedPath && expansionTicket === ticket) return expansion;
    d.dispatchEvent(new CustomEvent("guide:mode-intent"));
    // A mode choice owns a newer scroll pause than the topic intent it cancels.
    // Only that generation may resume recording after this transaction settles.
    const scrollGeneration = window.pauseGuideScrollState();
    const path = committedPath, current = primaryArticle(), generation = ++ticket;
    navigationController?.abort();
    const control = d.querySelector("[data-guide-expand]"), status = d.querySelector("[data-guide-expand-status]");
    current?.setAttribute("aria-busy", "true");
    if (status) status.textContent = control?.dataset.loading || "در حال بارگذاری راهنمای کامل…";
    const request = (async () => {
      try {
        if (!await loadFullSource()) throw new Error("Guide unavailable");
        if (generation !== ticket || path !== committedPath) return false;
        const prepared = await prepareReader(cache.get(path), path, true, "expanded");
        if (generation !== ticket || path !== committedPath) return false;
        const position = readingAnchor();
        commitReader(prepared, path, true);
        const restoring = position && restoreAnchor(position, () => generation === ticket);
        window.saveGuideScrollState();
        d.dispatchEvent(new CustomEvent("guide:primary-changed"));
        await restoring;
        return generation === ticket;
      } catch {
        if (status?.isConnected) status.textContent = control?.dataset.error || "بارگذاری انجام نشد؛ دوباره تلاش کنید.";
        return false;
      }
    })().finally(() => {
      if (expansion === request) {
        current?.removeAttribute("aria-busy"); expansion = undefined;
      }
      window.resumeGuideScrollState(scrollGeneration);
    });
    expansion = request; expansionPath = path; expansionTicket = generation;
    window.completeGuideReady = request;
    return request;
  };
  d.addEventListener("click", async event => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
    const link = event.target.closest?.("a[href]");
    if (!link || link.hasAttribute("download") || link.target && link.target !== "_self") return;
    if (link.hasAttribute("data-guide-expand")) {
      event.preventDefault(); await window.expandCompleteGuide(); return;
    }
    if (link.hasAttribute("data-guide-return")) {
      event.preventDefault();
      d.dispatchEvent(new CustomEvent("guide:mode-intent"));
      const scrollGeneration = window.pauseGuideScrollState();
      const position = readingAnchor(), generation = ++ticket;
      navigationController?.abort();
      try {
        const prepared = await prepareReader(cache.get(committedPath), committedPath, true, "focused");
        if (generation !== ticket) return;
        commitReader(prepared, committedPath, true);
        const restoring = position && restoreAnchor(position, () => generation === ticket);
        window.saveGuideScrollState();
        d.dispatchEvent(new CustomEvent("guide:primary-changed"));
        await restoring;
      } finally { window.resumeGuideScrollState(scrollGeneration); }
    }
  });
  window.completeGuideReady = Promise.resolve(fullSourceStatus === "ready");
  d.documentElement.dataset.readerMode = readerMode;
})();

(async () => {
  const knownScroll = (value) => {
    if (!value || !Number.isFinite(value.x) || !Number.isFinite(value.y) || value.y < 0) return null;
    const position = { x: value.x, y: value.y, mode:value.mode === "expanded" ? "expanded" : "focused",
      focus:typeof value.focus === "string" ? value.focus : null }, anchor = value.anchor;
    if (anchor && typeof anchor.id === "string" && anchor.id.length > 0 && anchor.id.length <= 512 && Number.isFinite(anchor.top))
      position.anchor = { id: anchor.id, top: anchor.top };
    return position;
  };
  const restoringHistory = performance.getEntriesByType("navigation")[0]?.type === "back_forward",
    snapshot = window.readGuideScrollState?.() || window.history?.state?.__completeGuideScroll,
    savedScroll = knownScroll(snapshot);
  let restoredFromBFCache = false, restorationInteraction = false;
  if (restoringHistory && savedScroll) {
    addEventListener("pageshow", (event) => { if (event.persisted) restoredFromBFCache = true; });
    for (const type of ["pointerdown", "wheel", "keydown", "touchstart"])
      addEventListener(type, () => { restorationInteraction = true; }, { once: true, passive: true });
  }
  const initialScrollGeneration = window.pauseGuideScrollState?.();
  const d=document,s=d.documentElement;
  s.classList.add("js");
  const clinicFaDigits='۰۱۲۳۴۵۶۷۸۹',clinicAscii=(value)=>String(value||'').replace(/[۰-۹]/g,(digit)=>String(clinicFaDigits.indexOf(digit))),clinicWeekday=new Intl.DateTimeFormat('en-US',{timeZone:'Asia/Tehran',weekday:'short'}),clinicClock=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Tehran',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}),syncClinicHours=()=>{const now=new Date(),day=clinicWeekday.format(now),[hour,minute]=clinicClock.format(now).split(':').map(Number),currentMinutes=hour*60+minute;for(const node of d.querySelectorAll('[data-clinic-open-status]')){const openFa=node.dataset.open||'',closeFa=node.dataset.close||'',openMinutes=Number(clinicAscii(openFa))*60,closeMinutes=Number(clinicAscii(closeFa))*60;if(!Number.isFinite(openMinutes)||!Number.isFinite(closeMinutes))continue;const isFriday=day==='Fri',isOpen=!isFriday&&currentMinutes>=openMinutes&&currentMinutes<closeMinutes,label=node.querySelector('[data-clinic-open-status-label]'),detail=node.querySelector('[data-clinic-open-status-detail]');node.dataset.state=isOpen?'open':'closed';if(label)label.textContent=isOpen?'اکنون باز است':'اکنون بسته است';if(!detail)continue;if(isOpen)detail.textContent=`تا ساعت ${closeFa}`;else if(isFriday||(day==='Thu'&&currentMinutes>=closeMinutes))detail.textContent=`بازگشایی شنبه ${openFa}`;else if(currentMinutes<openMinutes)detail.textContent=`امروز از ${openFa}`;else detail.textContent=`فردا از ${openFa}`}};
  syncClinicHours();setInterval(syncClinicHours,60000);
  const norm=createGuideSearch().normalize,
    search=d.getElementById("guide-search"),input=d.getElementById("guide-search-input"),results=d.getElementById("guide-search-results"),status=d.getElementById("guide-search-status"),launcher=d.querySelector("[data-guide-search-open]"),top=d.querySelector("[data-quick-actions-top]"),
    contentRouteMap=JSON.parse(search?.dataset.contentRouteMap||"{}"),
    plainClick=(e)=>e.button===0&&!e.metaKey&&!e.ctrlKey&&!e.altKey&&!e.shiftKey,
    targetFromPath=(pathname)=>{
        const canonical=d.querySelector('link[rel="canonical"]');
        if(d.documentElement.dataset.routeView==='focused' && canonical && new URL(canonical.href).pathname===pathname) {
          const heading=d.querySelector('main article.medical-guide h1[id]');
          if(heading)return heading;
        }
      let decoded;try{decoded=decodeURI(pathname)}catch{return null}
      const base=new URL(location.href).origin,key=Object.hasOwn(contentRouteMap,decoded)?decoded:decoded.replace(/\/$/,"");
      let route=contentRouteMap[key]||decoded;
      // An alternate host may resolve to a language URL whose DOM ID is unchanged.
      for(let depth=0;depth<3;depth++){
        let url,path;try{url=new URL(route,base);path=decodeURI(url.pathname)}catch{return null}
        if(![base,search?.dataset.canonicalOrigin].includes(url.origin)||url.search)return null;
        if(url.hash){try{return d.getElementById(decodeURIComponent(url.hash.slice(1)))}catch{return null}}
        if(path==="/")return d.getElementById("main-content");
        const next=contentRouteMap[path]||contentRouteMap[path.replace(/\/$/,"")];
        if(next&&next!==route){route=next;continue}
        if(!/^\/[A-Za-z0-9][A-Za-z0-9._-]*\/?$/.test(path))return null;
        return d.getElementById(path.replace(/^\/|\/$/g,""));
      }
      return null;
    };
  const searchPlaced=search?.closest?.("[data-guide-reader]"),
    searchReady=Boolean(search&&input&&results&&status&&(launcher||searchPlaced||s.dataset?.routeView==="focused"));
  if(searchReady){if(launcher)launcher.replaceWith(search);else if(!searchPlaced)d.querySelector("article.medical-guide")?.before(search);search.dataset.mounted="true"}

  const intentTargets=Object.fromEntries(Object.entries(JSON.parse(search?.dataset.intentTargets||"{}")).map(([intent,url])=>{const target=new URL(url);return[intent,decodeURIComponent(target.hash?target.hash.slice(1):target.pathname.slice(1))]})),
    intentAnswers=Object.fromEntries(Object.entries(JSON.parse(search?.dataset.intentHeadings||"{}")).map(([intent,heading])=>[heading,intentTargets[intent]])),
    initialCopy=JSON.parse(search?.dataset.copy||"{}"),
    searchEngine=createGuideSearch({aliases:(search?.dataset.entityAliases||"").split("|"),stopWords:initialCopy.stopWords,synonyms:initialCopy.synonyms,detectIntent:detectGuideIntent}),
    queryInfo=searchEngine.queryInfo;

  let copy = initialCopy;
  let index, identity, manifestStatus = "idle", composing = false, searchOpen = false, searchCleared = false;
  const searchStatusCopy = {
    fa:{loading:"در حال آماده‌سازی جست‌وجو…",error:"بارگذاری فهرست جست‌وجو انجام نشد؛ برای تلاش دوباره تایپ کنید."},
    en:{loading:"Preparing search…",error:"Search could not load. Type again to retry."},
    ar:{loading:"جارٍ تجهيز البحث…",error:"تعذّر تحميل البحث؛ اكتب مجددًا للمحاولة."},
    ckb:{loading:"گەڕان ئامادە دەکرێت…",error:"بارکردنی گەڕان سەرکەوتوو نەبوو؛ دووبارە بنووسە."},
  };
  const localizedSearchStatus = () => searchStatusCopy[d.documentElement.lang.split("-")[0]] || searchStatusCopy.fa;
  // Async index completion may update results, but only fresh user intent opens
  // them again after Escape, focus leaving Search, or an outside pointer.
  const closeResults = () => { searchOpen = false; results.hidden = true; };
  const requestSearch = () => {
    if (manifestStatus === "loading" || composing || norm(input.value).length < 2) return;
    manifestStatus = "loading"; search.setAttribute("aria-busy","true");
    window.ensureGuideSearchManifest().then(data => {
      index = searchEngine.build(data.records.map(record => ({...record,answer:intentAnswers[record.id] || record.id})));
      identity = data.identity;
      manifestStatus = "ready";
    }).catch(() => { manifestStatus = "error"; }).finally(() => {
      search.removeAttribute("aria-busy"); render();
    });
  };
  const render = () => {
    const q = queryInfo(input.value); results.replaceChildren();
    if (composing || q.original.length < 2) { results.hidden = true; status.textContent = searchCleared ? copy.cleared : copy.minimumQuery; return; }
    if (manifestStatus === "idle") requestSearch();
    if (manifestStatus !== "ready") {
      results.hidden = true; status.textContent = localizedSearchStatus()[manifestStatus === "error" ? "error" : "loading"]; return;
    }
    const target = intentTargets[q.intent] || q.intent;
    const profile = guideIdentitySearchResult(index, q, identity, d.documentElement.lang, norm);
    const hits = profile ? [profile] : index.map(record => ({...record,rank:searchEngine.score(record,q)}))
      .filter(record => record.rank < 99 || target && record.answer === target)
      .sort((a,b) => (b.answer===target)-(a.answer===target) || a.rank-b.rank || a.level-b.level || a.text.length-b.text.length).slice(0,16);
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
    results.hidden = !searchOpen;
    status.textContent = hits.length ? copy.resultCount.replace("{count}",String(hits.length)) : copy.noResultsStatus;
  };

  if(searchReady){
    if(/Mac|iPhone|iPad/.test(navigator.userAgent))search.querySelector("kbd").textContent="⌘ K";
    input.addEventListener("compositionstart",()=>{composing=true;searchOpen=true;searchCleared=false;results.hidden=true});
    input.addEventListener("compositionend",()=>{composing=false;searchOpen=true;searchCleared=false;if(manifestStatus==="error")manifestStatus="idle";render()});
    input.addEventListener("input",()=>{searchOpen=true;searchCleared=false;if(manifestStatus==="error")manifestStatus="idle";render()});
    input.addEventListener("focus",()=>{if(norm(input.value).length>=2){searchOpen=true;searchCleared=false;render()}});
    input.addEventListener("keydown",(event)=>{
      if(event.isComposing||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey)return;
      if(event.key==="Escape"){
        event.preventDefault();input.value="";searchCleared=true;closeResults();status.textContent=copy.cleared;
      }else if(["ArrowDown","ArrowUp","Enter"].includes(event.key)){
        if(results.hidden){searchOpen=true;searchCleared=false;render()}
        const links=results.querySelectorAll("a");
        if(!links.length)return;
        event.preventDefault();
        if(event.key==="Enter")links[0].click();
        else links[event.key==="ArrowUp"?links.length-1:0].focus();
      }
    });
    results.addEventListener("keydown",(event)=>{
      if(event.altKey||event.ctrlKey||event.metaKey||event.shiftKey)return;
      const links=[...results.querySelectorAll("a")],current=links.indexOf(d.activeElement);
      if(current<0)return;
      let next;
      if(event.key==="Escape"){event.preventDefault();input.focus();closeResults();return}
      if(event.key==="ArrowDown")next=links[Math.min(current+1,links.length-1)];
      if(event.key==="ArrowUp")next=current?links[current-1]:input;
      if(event.key==="Home")next=links[0];
      if(event.key==="End")next=links.at(-1);
      if(next){event.preventDefault();next.focus()}
    });
    search.addEventListener("focusout",()=>requestAnimationFrame(()=>{if(!search.contains(d.activeElement))closeResults()}));
    d.addEventListener("pointerdown",(event)=>{if(!search.contains(event.target))closeResults()});
  }
  d.addEventListener("keydown",(event)=>{
    if(searchReady&&!event.defaultPrevented&&!event.isComposing&&!event.altKey&&!event.shiftKey&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="k"){
      event.preventDefault();input.focus();input.select();
    }
  });
  let topFrame = 0,
    topHideTimer,
    topVisible;
  const setTopVisible = (visible) => {
      if (!top || visible === topVisible) return;
      topVisible = visible;
      clearTimeout(topHideTimer);
      if (visible) {
        top.hidden = false;
        top.removeAttribute("aria-hidden");
        top.removeAttribute("tabindex");
        requestAnimationFrame(() => {
          if (topVisible) top.dataset.visible = "true";
        });
        return;
      }
      top.dataset.visible = "false";
      top.setAttribute("aria-hidden", "true");
      top.tabIndex = -1;
      topHideTimer = setTimeout(() => {
        if (!topVisible) top.hidden = true;
      }, 180);
    },
    syncTop = () => {
      if (topFrame) return;
      topFrame = requestAnimationFrame(() => {
        topFrame = 0;
        setTopVisible(scrollY > Math.max(960, innerHeight * 1.2) || d.activeElement === top);
      });
    };
  addEventListener("scroll", syncTop, { passive: true });
  addEventListener("resize", syncTop, { passive: true });
  addEventListener("pageshow", syncTop);
  top?.addEventListener("blur", syncTop);

  let tocLinks, targetChunk, currentTocLink;
  const syncTarget = (target=targetFromPath(location.pathname)) => {
    const chunk = target?.closest(".render-chunk");
    if (targetChunk !== chunk) {
      targetChunk?.classList.remove("is-target-chunk");
      chunk?.classList.add("is-target-chunk");
      targetChunk = chunk;
    }
    const section = target?.closest(".content-section") || target?.closest(".multilingual-collapsible-section"),
      current =
        target &&
        (tocLinks ??= [
          ...d.querySelectorAll(
            '#aesthetic-medicine-table-of-contents a[href]',
          ),
        ]).find(
          (link) => {
            const linked = link.hash ? targetFromHash(link.hash) : targetFromPath(link.pathname);
            return linked === target || Boolean(section && (linked === section || linked?.closest(".content-section") === section));
          },
        );
    if (currentTocLink !== current) {
      currentTocLink?.removeAttribute("aria-current");
      current?.setAttribute("aria-current", "location");
      currentTocLink = current;
    }
  };
  const focusTarget = (target) => {
    if (!target) return;
    const temporary = !target.hasAttribute("tabindex");
    if (temporary) target.tabIndex = -1;
    target.focus({preventScroll:true});
    if (temporary) target.addEventListener("blur",()=>target.removeAttribute("tabindex"),{once:true});
  };
  const moveTo = (target, focus = false) => {
    // Reveal a deferred chunk before measuring or scrolling its descendant.
    syncTarget(target);
    if (target?.tagName === "DETAILS") target.open = true;
    if (target?.closest("details")) {
      for (let parent = target.parentElement; parent; parent = parent.parentElement)
        if (parent.tagName === "DETAILS") parent.open = true;
    }
    if (target) {
      target.scrollIntoView({block:"start"});
      if (focus) focusTarget(target);
    } else scrollTo({top:0,left:0});
  };
  const revealPoster = (video) => {
    if (!video.poster && video.dataset.poster) video.poster = video.dataset.poster;
  };
  const posterObserver = "IntersectionObserver" in window ? new IntersectionObserver((entries) => {
    for (const entry of entries) if (entry.isIntersecting) {
      revealPoster(entry.target);
      posterObserver.unobserve(entry.target);
    }
  }, { rootMargin: "600px 0px" }) : null;
  const refreshPosters = () => {
    const videos = [...d.querySelectorAll("video[data-poster]")];
    if (posterObserver) { posterObserver.disconnect(); for (const video of videos) posterObserver.observe(video); }
    else (window.requestIdleCallback || ((fn) => setTimeout(fn, 1)))(() => videos.forEach(revealPoster));
  };
  refreshPosters();
  const transcriptStates = new WeakMap();
  const syncTranscript = (video) => {
    const state = transcriptStates.get(video);
    if (!state) return;
    const active = state.cues.find(cue=>video.currentTime>=cue.start&&video.currentTime<cue.end)?.link;
    if (state.active === active) return;
    state.active?.removeAttribute("aria-current");
    active?.setAttribute("aria-current","true"); state.active = active;
  };
  const refreshTranscripts = () => {
    for (const video of d.querySelectorAll("video[id]")) {
      const transcript = d.querySelector('[data-video-transcript="'+CSS.escape(video.id)+'"]');
      if (!transcript) continue;
      const previous = transcriptStates.get(video);
      previous?.active?.removeAttribute("aria-current");
      const cues = [...transcript.querySelectorAll("a[data-transcript-end]")].map(link=>({link,
        start:Number(new URL(link.href).searchParams.get("t")),end:Number(link.dataset.transcriptEnd)}));
      transcriptStates.set(video,{cues});
      if (!previous) for (const event of ["timeupdate","seeking","seeked","loadedmetadata"])
        video.addEventListener(event,()=>syncTranscript(video));
      syncTranscript(video);
    }
  };
  refreshTranscripts();
  let readerRevision = 0;
  const refreshReader = () => {
    readerRevision++;
    copy = JSON.parse(search?.dataset.copy || "{}");
    tocLinks = undefined;
    targetChunk?.classList.remove("is-target-chunk");
    targetChunk = undefined;
    currentTocLink?.removeAttribute("aria-current");
    currentTocLink = undefined;
    if (searchReady) d.querySelector("[data-guide-search-open]")?.remove();
    syncClinicHours();
    refreshPosters();
    refreshTranscripts();
    if (searchReady) { if(norm(input.value).length >= 2)render();else status.textContent=copy.initialStatus; }
  };
  d.addEventListener("guide:primary-changed", refreshReader);
  const targetFromHash = (hash) => {
    try { return hash ? d.getElementById(decodeURIComponent(hash.slice(1))) : null; }
    catch { return null; }
  };

  const videoFromUrl = (url) => {
    const slug=url.searchParams.get("video")||(url.pathname.startsWith("/video-saeed-ghezelbash-")?url.pathname.slice("/video-saeed-ghezelbash-".length):null),rawTime=url.searchParams.get("t");
    if(!slug||[...url.searchParams.keys()].some((key)=>key!=="video"&&key!=="t"))return null;
    const video=d.getElementById("video-saeed-ghezelbash-"+slug),seconds=rawTime===null?null:Number(rawTime);
    if(!(video instanceof HTMLVideoElement)||(url.pathname!=="/"&&url.pathname!=="/"+video.id))return null;
    if(rawTime!==null&&(!rawTime.trim()||!Number.isFinite(seconds)||seconds<0))return null;
    return {video,seconds};
  };
  let highlightedVideo,cancelVideoSeek;
  const selectVideo = (selection, {scroll=false,focus=false}={}) => {
    const pendingPlayback=cancelVideoSeek?.();
    const resumePending=highlightedVideo===selection?.video?pendingPlayback:undefined;
    cancelVideoSeek=undefined;
    highlightedVideo?.closest("figure")?.classList.remove("video-deeplink-target");
    highlightedVideo=selection?.video;
    if(!selection)return;
    const {video,seconds}=selection;
    revealPoster(video);
    video.closest("figure")?.classList.add("video-deeplink-target");
    // Navigation remains independent of native media availability.
    if(scroll){
      // A focused watch page owns its heading. Centering the video after that
      // first scroll competes with newly materialized surrounding context.
      const pageHeading=location.pathname!=="/"&&video.closest("article[data-guide-primary]")?.querySelector("h1");
      if(pageHeading)moveTo(pageHeading);
      else{moveTo(video);video.scrollIntoView({block:"center"})}
    }
    if(focus)focusTarget(video);
    if(seconds===null)return;
    const originalPreload=video.preload,selectedUrl=location.href;
    const requestedPreload=seconds>0?"auto":video.readyState<1?"metadata":originalPreload;
    const controller=new AbortController();
    let mediaUrl,stopped=false,assigned=false,warming=false,reloaded=false,resume=!!resumePending?.resume||!video.paused,guardedPauses=resumePending?.guardedPauses||0,spaceDown=!!resumePending?.spaceDown;
    const events=["loadedmetadata","durationchange","loadeddata","progress","canplay","canplaythrough","suspend","seeked"];
    const stop=()=>{
      if(stopped)return {resume,guardedPauses,spaceDown};
      stopped=true;
      controller.abort();
      for(const name of events)video.removeEventListener(name,pump);
      video.removeEventListener("play",holdPlay);
      video.removeEventListener("pause",paused);
      video.removeEventListener("seeking",manualSeek);
      video.removeEventListener("keydown",scrub,true);
      video.removeEventListener("keypress",blockPendingSpace,true);
      video.removeEventListener("keyup",blockPendingSpace,true);
      video.removeEventListener("blur",releaseKey);
      video.removeEventListener("error",stop);
      window.removeEventListener("blur",releaseKey);
      window.removeEventListener("pagehide",pageHide);
      window.removeEventListener("pageshow",pageShow);
      if(video.preload===requestedPreload)video.preload=originalPreload;
      if(cancelVideoSeek===stop)cancelVideoSeek=undefined;
      return {resume,guardedPauses,spaceDown};
    };
    const pausePending=()=>{if(!video.paused){guardedPauses++;video.pause();}};
    const holdPlay=()=>{if(!stopped){resume=true;pausePending();}};
    const paused=()=>{if(guardedPauses)guardedPauses--;else resume=false;};
    const manualSeek=()=>{if(!assigned)stop();};
    const releaseKey=()=>{if(spaceDown){spaceDown=false;pump();}};
    const blockPendingSpace=(event)=>{
      if(![" ","Spacebar","MediaPlayPause"].includes(event.key))return;
      event.preventDefault();
      if(event.type==="keyup"){
        if(spaceDown)resume=!resume;
        spaceDown=false;
        pump();
      }
    };
    const scrub=(event)=>{
      if([" ","Spacebar","MediaPlayPause"].includes(event.key)){
        // Native Play events are queued; capture pending keyboard intent before
        // its default action can present an unrelated frame at the old time.
        event.preventDefault();
        if(!event.repeat)spaceDown=true;
      }else if(["ArrowLeft","ArrowRight","Home","End"].includes(event.key))stop();
    };
    const current=()=>!stopped&&video.isConnected&&location.href===selectedUrl&&(!mediaUrl||!video.currentSrc||video.currentSrc===mediaUrl.href);
    const pageHide=event=>{if(!event.persisted)stop();};
    const pageShow=event=>{
      if(!event.persisted)return;
      if(!current()){stop();return;}
      // BFCache can suspend the native fetch before metadata arrives. Only an
      // unfinished, still-owned seek retains this listener and may restart it.
      // Completed seeks and manual scrubs have already removed the listener.
      if(video.readyState===0){assigned=false;video.load();}
      pump();
    };
    const warmCache=async()=>{
      warming=true;
      try{
        // A complete, reusable HTTP response lets the native player seek from
        // browser cache when the delivery path answered its Range request 200.
        // Keep the authored media URL and native controls; never manufacture
        // range support, autoplay to the offset, or replace the source by a Blob.
        if(mediaUrl.origin!==location.origin||mediaUrl.username||mediaUrl.password)throw new Error("Invalid local video source");
        const response=await fetch(mediaUrl.href,{signal:controller.signal});
        if(response.status!==200||response.url!==mediaUrl.href||!/^video\/(?:mp4|webm)(?:;|$)/i.test(response.headers.get("Content-Type")||""))throw new Error("Invalid complete video response");
        const bytes=await response.arrayBuffer(),length=response.headers.get("Content-Length");
        if(!bytes.byteLength||(length!==null&&Number(length)!==bytes.byteLength))throw new Error("Incomplete video response");
        if(!current()){stop();return;}
        reloaded=true;
        video.load();
      }catch{if(!stopped)stop();}
    };
    const pump=()=>{
      if(stopped)return;
      if(!current()){stop();return;}
      if(video.readyState<1||!Number.isFinite(video.duration))return;
      // Bind the source chosen by the native codec/resource algorithm. The
      // first authored alternative may differ from the selected currentSrc.
      if(!mediaUrl)mediaUrl=new URL(video.currentSrc,location.href);
      const target=Math.min(seconds,video.duration);
      if(assigned){
        if(video.seeking||video.readyState<2||spaceDown)return;
        const reached=Math.abs(video.currentTime-target)<0.15;
        stop();
        if(reached&&resume)video.play().catch(()=>{});
        return;
      }
      let available=target===0;
      for(let index=0;index<video.seekable.length;index++){
        if(target>=video.seekable.start(index)&&target<=video.seekable.end(index))available=true;
      }
      if(!available){
        // One complete cache warmup is sufficient under this site's media
        // cache policy. Unsupported delivery releases the gate without a loop.
        if(reloaded)stop();
        else if(!warming)warmCache();
        return;
      }
      assigned=true;
      video.currentTime=target;
      if(!video.seeking)pump();
    };
    cancelVideoSeek=stop;
    for(const name of events)video.addEventListener(name,pump);
    video.addEventListener("play",holdPlay);
    video.addEventListener("pause",paused);
    video.addEventListener("seeking",manualSeek);
    video.addEventListener("keydown",scrub,true);
    video.addEventListener("keypress",blockPendingSpace,true);
    video.addEventListener("keyup",blockPendingSpace,true);
    video.addEventListener("blur",releaseKey);
    video.addEventListener("error",stop);
    window.addEventListener("blur",releaseKey);
    window.addEventListener("pagehide",pageHide);
    window.addEventListener("pageshow",pageShow);
    video.preload=requestedPreload;
    pausePending();
    pump();
  };
  let navigationTicket = 0;
  // A mode choice supersedes an in-flight topic click just like another URL
  // choice. Its aborted request must not fall back to that superseded URL.
  d.addEventListener("guide:mode-intent", () => { navigationTicket++; });
  const localPath = path => path.replace(/\/$/, "") || "/";
  const knownRoute = path => Object.hasOwn(contentRouteMap, localPath(path));
  const resolveDestination = async url => {
    if (!url.hash) return url;
    const target = targetFromHash(url.hash);
    // An expanded context includes other pages' IDs. Their presence must not
    // turn a historical fragment into a new URL owned by the current topic.
    if (target && !target.closest("[data-guide-context]") &&
      localPath(url.pathname) === localPath(location.pathname)) return url;
    let id; try { id = decodeURIComponent(url.hash.slice(1)); } catch { return null; }
    const data = await window.ensureGuideSearchManifest();
    if (!Object.hasOwn(data.anchors,id)) return null;
    const owner = new URL(data.anchors[id],location.origin);
    if (localPath(url.pathname) !== "/" && localPath(url.pathname) !== localPath(location.pathname) &&
      localPath(url.pathname) !== localPath(owner.pathname)) return null;
    owner.search = url.search;
    return owner;
  };
  const afterLayout = async () => {
    let layoutTimeout;
    await Promise.race([d.fonts?.ready || Promise.resolve(), new Promise((resolve) => { layoutTimeout = setTimeout(resolve, 350); })]);
    clearTimeout(layoutTimeout);
    await waitForReaderLayout();
  };
  const restorePosition = async (position, current) => {
    if (!current()) return;
    scrollTo({left:position.x,top:position.y,behavior:"instant"});
    const anchor = position.anchor && d.getElementById(position.anchor.id);
    if (!anchor || !anchor.closest(".medical-guide") || anchor.closest("[data-route-context],#guide-search")) return;
    syncTarget(anchor);
    for(let parent=anchor;parent;parent=parent.parentElement)if(parent.tagName==="DETAILS")parent.open=true;
    // The approximate saved coordinates materialize the surrounding chunk.
    // Its authored anchor then preserves the reading point across reflow.
    await afterLayout();
    for(let pass=0;pass<2;pass++){
      if(!current()||d.getElementById(position.anchor.id)!==anchor)return;
      const delta=anchor.getBoundingClientRect().top-position.anchor.top;
      if(!current())return;
      if(Math.abs(delta)>1)scrollTo({left:position.x,top:scrollY+delta,behavior:"instant"});
      if(pass===0)await waitForReaderLayout();
    }
  };
  d.addEventListener("click", async (event) => {
    if (!plainClick(event) || event.defaultPrevented) return;
    const link = event.target.closest?.("a[href]");
    if (!link || link.hasAttribute("download") || (link.target && link.target !== "_self")) return;
    let url = new URL(link.href);
    if (![location.origin,search?.dataset.canonicalOrigin].includes(url.origin)) return;
    if (link.hasAttribute("data-guide-expand") || link.hasAttribute("data-guide-return") || !knownRoute(url.pathname)) return;
    if (url.search && ([...url.searchParams.keys()].some(key => key !== "t" && key !== "video") ||
      url.pathname !== "/" && !url.pathname.startsWith("/video-saeed-ghezelbash-"))) return;
    event.preventDefault();
    const ticket = ++navigationTicket;
    const original = url;
    try { url = await resolveDestination(url); } catch { url = null; }
    if (ticket !== navigationTicket) return;
    if (!url) { location.assign(original.href); return; }
    const destination=url.pathname+url.search+url.hash;
    if(destination!==location.pathname+location.search+location.hash)window.saveGuideScrollState?.();
    const scrollGeneration=window.pauseGuideScrollState?.();
    if(searchReady)closeResults();
    const transaction = await window.prepareGuidePage(url.pathname);
    if(ticket!==navigationTicket)return;
    if(!transaction){location.assign(destination);return}
    if(destination!==location.pathname+location.search+location.hash)
      history.pushState({__completeGuideMode:transaction.mode},"",destination);
    if(!window.commitGuidePage(transaction)){location.assign(destination);return}
    if(searchReady)closeResults();
    // The primary article is reconstructed from its focused HTML; resolve its
    // live nodes only after that partition is ready, including reused players.
    const currentSelection=url.hash?null:videoFromUrl(url),currentTarget=url.hash?targetFromHash(url.hash):targetFromPath(url.pathname);
    syncTarget(currentSelection?.video||currentTarget);
    selectVideo(currentSelection,{scroll:true,focus:true});
    if(!currentSelection) {
      moveTo(currentTarget,true);
      if(currentTarget?.id) {
        const committedRevision=readerRevision,
          interactionTypes=["pointerdown","wheel","keydown","touchstart"],
          inset=parseFloat(getComputedStyle(d.documentElement).scrollPaddingBlockStart)||16;
        let interacted=false,persisted=false;
        const recordInteraction=()=>{interacted=true;},
          recordPageShow=(event)=>{if(event.persisted)persisted=true;};
        for(const type of interactionTypes)addEventListener(type,recordInteraction,{passive:true});
        addEventListener("pageshow",recordPageShow);
        try {
          // A newly committed partial region can materialize adjacent chunks.
          // Keep its authored anchor at the reading inset after bounded reflow.
          await restorePosition({x:scrollX,y:scrollY,anchor:{id:currentTarget.id,top:inset}},
            ()=>!interacted&&!persisted&&ticket===navigationTicket&&
              destination===location.pathname+location.search+location.hash&&
              readerRevision===committedRevision);
        } finally {
          for(const type of interactionTypes)removeEventListener(type,recordInteraction);
          removeEventListener("pageshow",recordPageShow);
        }
      }
    }
    window.resumeGuideScrollState?.(scrollGeneration);
  });
  addEventListener("popstate", async () => {
    const ticket = ++navigationTicket,url = new URL(location.href), revision = readerRevision,
      position = knownScroll(window.readGuideScrollState?.() || window.history?.state?.__completeGuideScroll), interactionTypes = ["pointerdown", "wheel", "keydown", "touchstart"];
    const scrollGeneration=window.pauseGuideScrollState?.();
    let interacted = false, persisted = false;
    const recordInteraction = () => { interacted = true; }, recordPageShow = (event) => { if(event.persisted)persisted=true; };
    if(position){
      for(const type of interactionTypes)addEventListener(type,recordInteraction,{passive:true});
      addEventListener("pageshow",recordPageShow);
    }
    try{
      const committed = window.syncGuidePageState ? await window.syncGuidePageState(url.pathname,
        {mode:history.state?.__completeGuideMode === "expanded" ? "expanded" : "focused"}) : undefined;
      if(ticket!==navigationTicket||url.href!==location.href)return;
      if(committed===false){location.assign(url.pathname+url.search+url.hash);return}
      const selection=videoFromUrl(new URL(location.href));
      const target=selection?.video||targetFromHash(location.hash)||targetFromPath(location.pathname);
      syncTarget(target);
      selectVideo(selection);
      if(!interacted)focusTarget(position?.focus && d.getElementById(position.focus) || target);
      // Replacing primary/context nodes can shift native scroll anchoring.
      // Correct only a known entry after a real body commit; unchanged
      // fragments and entries without a snapshot retain native restoration.
      if(position&&readerRevision!==revision){
        const committedRevision=readerRevision;
        await afterLayout();
        await restorePosition(position,()=>!interacted&&!persisted&&ticket===navigationTicket&&url.href===location.href&&readerRevision===committedRevision);
      }
      window.resumeGuideScrollState?.(scrollGeneration);
    }finally{
      if(position){for(const type of interactionTypes)removeEventListener(type,recordInteraction);removeEventListener("pageshow",recordPageShow)}
    }
  });
  // A reloaded historical hash can name another focused owner. Resolve the
  // shared inventory without expanding the full source, then replace this entry.
  if (!restoringHistory && location.hash && !targetFromHash(location.hash)) {
    const initialUrl = location.href, generation = navigationTicket;
    try {
      const resolved = await resolveDestination(new URL(initialUrl));
      if (resolved && generation === navigationTicket && initialUrl === location.href) {
        const transaction = await window.prepareGuidePage(resolved.pathname,{mode:"focused"});
        if (generation === navigationTicket && initialUrl === location.href && transaction) {
          history.replaceState(history.state,"",resolved.pathname+resolved.search+resolved.hash);
          window.commitGuidePage(transaction);
        }
      }
    } catch { /* An unknown hash retains its native URL and independently usable page. */ }
  }
  if (restoringHistory && savedScroll?.mode === "expanded" && !restorationInteraction && !restoredFromBFCache)
    await window.expandCompleteGuide();
  const initialSelection=videoFromUrl(new URL(location.href)),
    initialTarget=initialSelection?.video||targetFromHash(location.hash)||(location.pathname!=="/"&&targetFromPath(location.pathname));
  // A full-document Back load may not use BFCache. In that case the browser
  // still owns its saved scroll position; do not apply fresh deep-link scrolling.
  let initialInteraction=Boolean(window.completeGuideInteraction);
  if(initialTarget && !restoringHistory && !initialInteraction){
    // Fresh links already resolve in their independently rendered document.
    selectVideo(initialSelection,{scroll:true,focus:Boolean(initialSelection)});
    if(!initialSelection)moveTo(initialTarget);
    for(const type of ["pointerdown","wheel","keydown"])
      addEventListener(type,()=>{initialInteraction=true},{once:true,passive:true});
    if(!initialSelection && initialTarget.id) {
      const inset=parseFloat(getComputedStyle(d.documentElement).scrollPaddingBlockStart)||16;
      await restorePosition({x:scrollX,y:scrollY,anchor:{id:initialTarget.id,top:inset}},
        ()=>!initialInteraction&&!window.completeGuideInteraction&&!restoredFromBFCache);
    }
  }else {
    syncTarget(initialSelection?.video || targetFromPath(location.pathname));
    selectVideo(initialSelection);
  }
  addEventListener("pageshow", (event) => {
    // BFCache and browser history own restored scroll; loading must not steal it.
    if(event.persisted||restoringHistory||!initialTarget?.isConnected||initialInteraction)return;
    const rect=initialTarget.getBoundingClientRect();
    if(rect.bottom<=0||rect.top>=innerHeight)moveTo(initialTarget);
  });
  if (restoringHistory && savedScroll && !initialInteraction) {
    await afterLayout();
    if (!restoredFromBFCache && !restorationInteraction && !window.completeGuideInteraction)
      await restorePosition(savedScroll,()=>!restoredFromBFCache&&!restorationInteraction&&!window.completeGuideInteraction);
  }
  window.resumeGuideScrollState?.(initialScrollGeneration);
})();
