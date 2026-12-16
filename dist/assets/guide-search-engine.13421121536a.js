// Loaded only when search is requested. The Reader pins this file with SRI.
(() => {
  "use strict";
/** Pure lexical ranking for the authored guide; safe to embed with toString(). */
// Only search consumes record text, breadcrumbs and identity mappings. Anchor
// routing has already validated its own dictionary in the initial Reader.
function decodeGuideSearchRecords(data) {
  const invalid = () => { throw new Error("Search records changed"); };
  const language = value => typeof value === "string" && /^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$/.test(value);
  if (!data || data.schemaVersion !== 2 || !language(data.language) || !Array.isArray(data.records) ||
      !data.records.length || !Array.isArray(data.references) || !data.references.length) invalid();
  const references = data.references, used = new Set();
  const records = data.records.map((row, i) => {
    if (!Array.isArray(row) || row.length < 4 || row.length > 6 || !Number.isInteger(row[0]) ||
        !references[row[0]] || used.has(row[0]) || typeof row[1] !== "string" || !row[1] ||
        !Number.isInteger(row[2]) || row[2] < 1 || row[2] > 6 || !Array.isArray(row[3]) ||
        !row[3].every(parent => Number.isInteger(parent) && parent >= 0 && parent < i) ||
        row.length > 4 && row[4] !== null && !language(row[4]) ||
        row.length > 5 && typeof row[5] !== "string") invalid();
    used.add(row[0]);
    return {...references[row[0]], text:row[1], level:row[2], parents:row[3].map(parent => data.records[parent][1]),
      lang:row[4] ?? data.language, retrievalAlias:row[5] ?? ""};
  });
  const identity = data.identity, ids = new Set(records.map(record => record.id));
  if (!identity || !Array.isArray(identity.identifiers) || !identity.identifiers.every(value => typeof value === "string") ||
      !identity.profiles || Array.isArray(identity.profiles) || typeof identity.profiles !== "object" ||
      !Object.values(identity.profiles).every(id => ids.has(id))) invalid();
  return records;
}

const PRACTICE_PARTICLES = /^(?:برای|واسه|با|به|رو|را|از|در|تو|توی|روی|و|یا|یه|یک|که|هم|چه|چند|کی|کیست|کیه|کیا|کدوم|کدومه|کدام|چی|چیه|چیست|چنده|کجا|کجاست|کجاس|کجای|چطور|چطوری|چجوری|چگونه|آیا|این|اون|اونجا|اگه|اگر|وقتی|پیش|من|شما|تا|باید|ها|های|هایی|ای|ایه|رسمی|آقای|اقای|جناب|دکتر|دکتره|پزشک|کرمانشاه|کرماشان)$/u;
const PRACTICE_VERBS = /^(?:است|هست|هستن|هستند|هستید|هستین|داره|دار(?:د|م|یم|ی|ید|ین|ند|ن)|میشه|میتونم|می|خوام|خواهم|میخوام|میخواهم|میخواستم|خواستم|بدونم|بخوام|بگیرم|بگیریم|بپرس(?:م|ی|یم|ید|ین|ند|ن)|کنم|کنیم|کنید|کنین|کنه|میکنه|کند|کرد|بدید|بدین|بگید|بگین|بفرمایید|ممنون|لطفا|باشه|باشم|باشید|باشین|میکنن|کنن|میتونیم|میتوانم|تونم|توانم|دیدم|دیدیم|شد|شده|شدن|شدند|کردن|کردند)$/u;
// First-person origin/residence clauses locate the patient, not the office.
// Remove only the matched occurrence: another practice-location clause remains.
function practiceNameContext(text) {
  return text.replace(/(?:^| )(?:(?:آقای|اقای|جناب) )?(?:دکتر (?:محمد ?)?سعید|(?:دکتر )?قزلباش)(?= |$)/gu, " ")
    .replace(/ +/g, " ").trim();
}
function practiceLocationContext(text) {
  return text
    .replace(/(?:^| )(?:ساکن|اهل) (?:شهر |کشور )?[^ ]+ (?:هستم|هستیم|ام|ایم)(?= |$)/gu, " ")
    .replace(/(?:^| )(?:ساکن|اهل) (?:شهر |کشور )?[^ ]+(?:ام|م)(?= |$)/gu, " ")
    .replace(/(?:^| )از (?:شهر |کشور )?[^ ]+(?= (?:به [^ ]+ )?(?:هستم|هستیم|می ?(?:آیم|ایم|آییم|اییم|ام|نویسم|نویسیم|خوام بیام|خواهم بیایم|خوایم بیایم|خواهیم بیاییم)|قصد (?:مراجعه|ویزیت|سفر|آمدن|اومدن) دار(?:م|یم))(?= |$))/gu, " ")
    .replace(/(?:^| )از (?:شهر |کشور )?[^ ]+(?= (?:بیام|بیایم|بیاییم)(?: |$))/gu, " ")
    .replace(/(?:^| )(?:من |ما )?(?:در|تو|توی) (?:شهر |کشور )?[^ ]+ زندگی می ?کن(?:م|یم)(?= |$)/gu, " ")
    .replace(/(?:^| )(?:من |ما )?(?:در|تو|توی) (?:شهر |کشور )?[^ ]+ (?:هستم|هستیم)(?= |$)/gu, " ");
}
// Short direct lookups can include an unmarked name or location after
// the practice ("آدرس کلینیک زیبایی امید", "آدرس دکتر قزلباش لندن").
// Keep such a qualifier out of both contact shortcuts and lexical fallback.
// Match only the direct form so patient-origin and medical clauses stay intact.
function ambiguousPracticeLookup(text) {
  const match = /^(?:آدرس|ادرس|نشانی|نشونی|تلفن|شماره(?: تماس| تلفن)?|لوکیشن|نوبت|رزرو(?: نوبت)?) (?:دقیق )?(?:(?:مطب|کلینیک)(?: زیبایی)? )?(?:(?:(?:آقای|اقای|جناب) )?(?:(?:دکتر|پزشک) )?(?:(?:محمد ?)?سعید )?قزلباش|کلینیک زیبایی|(?:مطب|کلینیک) (?:جدید|فعلی)) (.+)$/u.exec(text)
    || /^(?:سلام |لطفا )?(?:(?:جناب |آقای )?(?:دکتر )?(?:(?:محمد ?)?سعید )?قزلباش (?:آدرس |ادرس |نشانی |لوکیشن )(?:مطب|کلینیک)|(?:مطب|کلینیک) (?:دکتر )?(?:(?:محمد ?)?سعید )?قزلباش(?= .+ کجا)) (.+)$/u.exec(text);
  if (!match) return false;
  const terms = match[1].split(" ");
  if (/^(?:در|تو|توی|از|برای|واسه|روی|داخل|قبل|بعد|پس|با|به)$/u.test(terms[0])) return false;
  const known = /^(?:کلینیک|مطب|منشی|زیبایی|سعید|قزلباش|خود|ایشان|ایشون|ویستا|ساختمان|ساختمون|میدان|میدون|17|هفده|شهریور|شماره|تلفن|تماس|موبایل|همراه|پیام|ایمیل|اینستاگرام|اینستا|شیفت|عصرها|صبحها|کجایی|کجایید|کجاین|مسیریابی|گوگل|مپ|مپس|نقشه|بلد|نشان|اینترنتی|آنلاین|انلاین|غیرحضوری|حضوری|ویزیت|روز|امروز|فردا|صبح|عصر|شب|ساعت|ساعات|جمعه|(?:یک|دو|سه|چهار|پنج)?شنبه|جدید|جدیده|قبلی|دقیق|دقیقا|بفرست(?:م|ین|ید)?|ارسال|میخاستم|بهم|میگیرم|بگیرم|بدین|میدین|کدومه|کجاست|کجاس|کجاستش|تهیه|فعلی|فعلیش|کجاستن|لطفا|لینک|کامل|میده|منو|لازم|نیاز|نیازه|لازمه|حضور|مراجعه|مراجعات|مطبش|جابه|جا|عوض|تغییر|داده|کن|شده)$/u;
  return !known.test(terms[0]) && !PRACTICE_PARTICLES.test(terms[0]) && !PRACTICE_VERBS.test(terms[0]) &&
    terms.slice(1).every(t => PRACTICE_PARTICLES.test(t) || PRACTICE_VERBS.test(t) || /^(?:بفرستید|بفرستین|میدین)$/u.test(t));
}
function foreignPracticeLocation(text) {
  // Explicit spatial qualifiers don't require a world-city whitelist. Ordinary
  // "در", "تو" and "توی" can describe a channel/time; retain those cases
  // and the patient's own origin before checking a practice-location clause.
  let context = practiceNameContext(practiceLocationContext(text));
  // A physician address/phone lookup locates the practice even without the
  // noun "office". Parse its spatial clause instead of enumerating cities.
  const addressLookup = /(?:^| )(?:نوبت|رزرو|وقت (?:از|برای|بگیرم|می ?خوام))(?: |$)|آدرس|ادرس|نشانی|نشونی|لوکیشن|مسیریابی|موقعیت|نقشه|(?:^| )(?:مپ|مپس|maps?)(?: |$)|تلفن|شماره تماس|شماره (?:دکتر|پزشک)/u.test(context);
  if (!/مطب|کلینیک|شعبه/u.test(context) && !addressLookup) return false;
  // Remove only map channels. Check the remaining request for a separate
  // city or name, including bare qualifiers before or after the map.
  const withoutMap = context.replace(/(?:^| )(?:در|تو|توی|روی|داخل) (?:(?:اپلیکیشن|نرم افزار) )?(?:نقشه(?: گوگل)?|گوگل ?مپس?|google ?maps?|مپ|نشان|بلد)(?= |$)/gu, " ");
  if (withoutMap !== context) {
    context = withoutMap.replace(/ +/g, " ").trim();
    const details = /^(?:آدرس|ادرس|نشانی|نشونی|مطب|کلینیک|منشی|زیبایی|ویستا|ساختمون|ساختمان|میدان|میدون|17|هفده|شهریور|شماره|تلفن|تماس|مسیر|مسیرو|مسیریابی|موقعیت|لوکیشن|مختصات|لینک|دقیق|دقیقا|محل|شهر|ایشون|ایشان|سعید|رفتن|برم|بیام|میام|آیم|مراجعه|جستجو|سرچ|پیدا|بزنم|بفرست(?:ید|ین|م)?|ارسال|نشان|بلد|نقشه|گوگل|مپ)$/u;
    if (context.split(" ").some(t => t && !PRACTICE_PARTICLES.test(t) && !PRACTICE_VERBS.test(t) && !details.test(t))) return true;
  }
  const local = /^(?:کرمانشاه|کرماشان|(?:ساختمان|ساختمون) ویستا|(?:میدان|میدون) (?:17|هفده) شهریور)(?: |$)/u;
  const clauses = context.matchAll(addressLookup ? /(?:^| )(?:در|تو|توی) (?:شهر |کشور )?/gu :
    /واقع (?:در|تو|توی) |مستقر (?:در|تو|توی) |(?:در|تو|توی) (?:شهر|کشور) |شعبه[^]*? (?:در|تو|توی) |(?:مطب|کلینیک)(?: (?:شما|ایشان|ایشون|دکتر|پزشک))* (?:در|تو|توی) /gu);
  for (const clause of clauses) {
    const place = context.slice(clause.index + clause[0].length);
    const destination = place.replace(/^(?:مطب|کلینیک)(?: |$)/u, "");
    if (!destination || local.test(destination) || destination !== place &&
        destination.split(" ").every(word => PRACTICE_VERBS.test(word) || PRACTICE_PARTICLES.test(word) || /^(?:بگیرم|رزرو|نوبت|وقت)$/u.test(word))) continue;
    // Bare "office in ..." can introduce a time or communication channel.
    if (/^(?:روز|روزهای|ساعت|ساعات|شب|صبح|عصر|اینترنت|اینستا|اینستاگرام|سایت|وب سایت|فضای مجازی|حالت|صورت|دسترس|مورد|زمینه|خصوص|ارتباط|چه|هر|تمام)(?: |$)/u.test(place)) continue;
    return true;
  }
  return false;
}
function prospectivePractice(text) {
  // Establishing the searcher's future business does not identify this office.
  return /مطب|کلینیک/u.test(text) && /تاسیس|تأسیس|افتتاح|راه اندازی/u.test(text) &&
    /(?:تاسیس|تأسیس|افتتاح|راه اندازی).*(?:کنم|کنیم|خودم|خودمان|خودمون)|انتخاب (?:کنم|کنیم)/u.test(text);
}
function conflictingPracticeSubject(text) {
  if (prospectivePractice(text)) return true;
  if (/دانشگاه علوم پزشکی.*(?:آدرس|شماره تماس)|داروخانه|بیمارستان|درمانگاه|دندان ?پزشک|آزمایشگاه|فرودگاه|سفارت|دامپزشک|استخدام|اداره نظام|تعویض پلاک|روان ?شناسی|روان ?شناس|حقوقی|دامپزشکی|مشاوره تغذیه|مشاوره قلب|مشاوره اطفال|مشاوره کودکان/u.test(text)) return true;
  // An explicitly qualified consultation is not an unqualified request for
  // this practice. Unknown domains don't inherit the published initial offer.
  const tails = text.matchAll(/(?:^| )(?:مشاوره|مشورت)(?= |$)/gu);
  const access = /^(?:درباره|راجع|قبل|پیش|بدون|مطب|کلینیک|زیبایی|پوست|صورت|مو|هزینه|قیمت|پول|وقت|نوبت|تلفن|شماره|تماس|پیام|پیج|اینستا|اینستاگرام|چطوریه|میگیریم|بدهید|بدهیم|لازمه|لازم)$/u;
  const care = /^(?:مراقبت|خدمات|بررسی|ارزیابی|درمان|اصلاح|ترمیم|نتیجه|شرایط|مزایا|محدودیت|مشکلات|مشکل|جوانسازی|جوان|سازی|ریزش|لک|جای|جوش|آکنه|اسکار|چین|چروک|تزریق|بوتاکس|بوتولینوم|فیلر|ژل|هیالورونیک|اسید|لیفت|نخ|مزوتراپی|پی|آر|prp|جالپرو|پروفایلو|سابسیژن|میکرونیدلینگ|لیزر|پیلینگ|شیمیایی|جلسه|جلسات|اولین|بار|(?:پوست|صورت|مو|سر|لب|گونه|پیشانی|گردن)(?:ی|م|ت|ش|مان|تان|شان|ها(?:ی)?(?:م|ت|ش|مان|تان|شان)?)?)$/u;
  const communication = /^(?:مشاوره|مشورت|اولیه|ابتدایی|مقدماتی|اول|آنلاین|انلاین|اینترنتی|غیر|حضوری|غیرحضوری|مجازی|تصویری|رایگانه?|راه|دور|ارتباط|ارتباطی|طریق|طریقی|راهی|بدم|بدهم|بده(?:م|ی|یم|ید|ند)?|بفرست(?:م|ی|یم|ید|ین|ند)?|ارسال|بگیر(?:م|ی|یم|ید|ین|ند|ن)?|برقرار|هماهنگ|هماهنگی|بزنم|رزرو|دایرکت)$/u;
  for (const tail of tails) {
    const qualifier = text.slice(tail.index + tail[0].length).trimStart()
      .replace(/^(?:(?:اولیه|ابتدایی|مقدماتی|اول|آنلاین|انلاین|اینترنتی|غیر ?حضوری|مجازی|تصویری|رایگانه?|حضوری|از راه دور)(?: |$))+/u, "");
    const topic = /^(?:درباره|راجع(?: به)?|پیرامون|در (?:مورد|زمینه|خصوص|ارتباط با)|برای)(?: |$)/u.exec(qualifier);
    // Access words such as "cost" cannot authorize the rest of a named topic.
    // Check the full qualified phrase, including coordinated subjects; keep
    // ordinary contact wording and first-person residence separate from scope.
    const words = topic ? practiceLocationContext(qualifier.slice(topic[0].length)).split(" ") : [qualifier.split(" ")[0]];
    if (words.some(word => word && !PRACTICE_PARTICLES.test(word) && !PRACTICE_VERBS.test(word) &&
      !access.test(word) && !(topic && (care.test(word) || communication.test(word))))) return true;
    // The subject can precede "online consultation": moving it must not turn
    // an unrelated topic into access to this practice's initial screening.
    const preceding = /(?:درباره|راجع(?: به)?|پیرامون|در (?:مورد|زمینه|خصوص)) (.+)$/u
      .exec(text.slice(0, tail.index));
    if (preceding && practiceNameContext(practiceLocationContext(preceding[1])).split(" ")
      .some(word => word && !PRACTICE_PARTICLES.test(word) && !PRACTICE_VERBS.test(word) &&
        !access.test(word) && !care.test(word) && !communication.test(word))) return true;
  }
  return false;
}

function postTreatmentSymptoms(text) {
  // A question naming symptoms after a treatment keeps the existing clinical
  // dispatch/fallback. Access wording must not turn it into initial screening.
  return /(?:^| )(?:بعد|پس|زدم|تزریقم)(?: |$)/u.test(text) &&
    /تزریق|بوتاکس|بوتولینوم|فیلر|ژل|لیفت|نخ|جالپرو|پروفایلو/u.test(text) &&
    /درد|(?:^| )تب(?: |$)|ورم|تورم|قرمز|التهاب|ترشح|خونریزی|چرک|کبودی|سفید|تغییر رنگ|بی حسی|عارضه|عوارض|ضعف|تاری دید|دوبینی|بلع|تنگی نفس/u.test(text);
}

function qualifiedConsultationAccess(text) {
  return /مشاوره|مشورت/u.test(text) &&
    /اولیه|ابتدایی|مقدماتی|قبل (?:از )?مراجعه|پیش از مراجعه/u.test(text) &&
    /آنلاین|انلاین|اینترنتی|غیر ?حضوری|مجازی|تصویری|راه دور/u.test(text) &&
    /(?:از کجا|چطور|چگونه|چطوری|چجوری).*بگیر|(?:تماس|پیام|ارتباط).*(?:بگیر|بدهم|بدم|بفرست|برقرار)|(?:راه|روش|نحوه) (?:تماس|ارتباط)/u.test(text) &&
    !postTreatmentSymptoms(text) && !conflictingPracticeSubject(text);
}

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
  // Only strip an address at a word boundary. Prefer the longest known
  // author name, and never discard an unknown given name or a city.
  const salutations = [...new Set([...names, "دکتر قزلباش", "dr ghezelbash", "dr ghezelbaash"])]
    .sort((a, b) => b.length - a.length);
  const questionBody = original => {
    const start = original.replace(/^(?:(?:سلام|درود|لطفا|بفرمایید|جناب|آقای|اقای) )+/u, "");
    const end = original.replace(/ (?:عزیز|محترم|گرامی)$/u, "");
    if (headingKeys.has(original)) return original;
    // A translated title may itself begin or end with the doctor's name.
    // Prefer the split that leaves the complete title intact.
    let candidate;
    for (const name of salutations) {
      if (start.startsWith(name + " ")) {
        const body = start.slice(name.length + 1).replace(/^(?:(?:عزیز|محترم|گرامی|لطفا|بفرمایید) )+/u, "");
        if (headingKeys.has(body)) return body;
        candidate ??= body;
      }
      if (end.endsWith(" " + name)) {
        const body = end.slice(0, -name.length - 1).replace(/ (?:جناب|آقای|اقای)$/u, "");
        if (headingKeys.has(body)) return body;
        candidate ??= body;
      }
    }
    return candidate ?? original;
  };
  const neighbors = new Map();
  const connect = (left, right) => {
    if (!left || !right || left === right) return;
    if (!neighbors.has(left)) neighbors.set(left, new Set());
    if (!neighbors.has(right)) neighbors.set(right, new Set());
    neighbors.get(left).add(right); neighbors.get(right).add(left);
  };
  for (const [key, values] of Object.entries(synonyms))
    for (const value of [values].flat()) connect(normalize(key), normalize(value));
  // Compile synonym, prefix and document-frequency work once per query.
  // Never retain user queries after their owning object is discarded.
  let prepared = new WeakMap();
  const variants = (token, last) => {
    const found = new Set([token]), queue = [token];
    for (let index = 0; index < queue.length; index++)
      for (const next of neighbors.get(queue[index]) ?? [])
        if (!found.has(next)) { found.add(next); queue.push(next); }
    let prefix = token === last;
    const options = queue.map(word => {
      const parts = word.split(" ");
      if (parts.every(part => vocabulary.has(part))) prefix = false;
      const df = Math.max(1, ...parts.map(part => documentFrequency.get(part) ?? 1));
      const rarity = Math.min(2.5, Math.log(1 + (count - df + .5) / (df + .5)));
      return {word, phrase:parts.length > 1 ? " " + word + " " : "", boost:1 + .12 * rarity};
    });
    return {options, prefix};
  };
  const headingKeys = new Set();
  let count = 0, documentFrequency = new Map(), vocabulary = new Set(), averageLengths = [1, 1, 1];
  const build = (records) => {
    prepared = new WeakMap();
    headingKeys.clear();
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
      headingKeys.add(fields[0].key);
      return { ...record, fields, titleKey: fields[0].key };
    });
    averageLengths = [0, 1, 2].map((position) =>
      Math.max(1, index.reduce((sum, item) => sum + item.fields[position].length, 0) / Math.max(1, count)));
    return index;
  };
  const queryInfo = (value) => {
    const original = normalize(value).replace(/(?:^| )قزل باش(?= |$)/gu, " قزلباش")
      .replace(/(?:^| )قزلباشه(?= |$)/gu, " قزلباش").trim();
    let reduced = " " + original + " ", entity = false;
    for (const name of names) {
      const match = " " + name + " ";
      while (reduced.includes(match)) { reduced = reduced.replaceAll(match, " "); entity = true; }
    }
    reduced = normalize(reduced);
    // A name at either edge can address the author of a clinical question.
    // Preserve explicit requests for providers, bookings and other people.
    // Use indexed headings as well as conversational question forms, and let
    // the original symptom/urgency rules resolve the remaining text first.
    const addressed = questionBody(original);
    const introduction = addressed.replace(/^(?:سلام |لطفا (?:بفرمایید )?)/u, "");
    const authorQuestion = addressed !== original && addressed.split(" ").length >= 3 &&
      !/(?:^| )(?:پزشک|دکتر|بهترین|متخصص|مطب|کلینیک|شماره|نظام|ایمیل|مشاوره|ارتباط|پیام|تماس|منشی|تلفنی|مراجعه|آدرس|ادرس|نشانی|نوبت|وقت|تلفن|ویزیت|رزرو|قزلباش|کجا|کرمانشاه|کرماشان)(?: |$)/u.test(addressed) &&
      (headingKeys.has(addressed) ||
        // A known name can introduce a comparison without any question word.
        /(?:^| )بوتاکس(?: |$)/u.test(addressed) && /ایرانی/u.test(addressed) && /خارجی/u.test(addressed) &&
        /(?:^| )(?:فرق|تفاوت|مقایسه|بهتره|بهتر است)(?: |$)/u.test(addressed) &&
        addressed.split(" ").every(t => /^(?:بوتاکس|ایرانی|خارجی|یا|با|و|در|فرق|تفاوت|مقایسه|بهتره|بهتر|است|محصول|نوع|برند)$/u.test(t)) ||
        !/(?:هزینه|قیمت)/u.test(addressed) &&
        /(?:^| )(?:بوتاکس|فیلر|ژل|لیفت|نخ|جوش|اسکار|سابسیژن|جالپرو|پروفایلو|مزوبوتاکس|مزوتراپی|prp)(?: |$)/u.test(addressed) &&
        /(?:^| )(?:چرا|آیا|چند|چطور|چگونه|چیه|چیست|کدام|کدوم|چقدر|چه|میشه|مناسبه|میتونه|ایمنه|ارزش داره)(?: |$)/u.test(addressed));
    // Exact specialist-selection headings outrank an unrelated broad
    // provider shortcut. No override for an urgent or symptom destination.
    const selectionHeading = /^بهترین (?:دکتر|پزشک) /u.test(addressed) && headingKeys.has(addressed);
    if (authorQuestion || selectionHeading) reduced = addressed;
    const raw = words(reduced), filtered = raw.filter((token) => token.length > 1 && !stop.has(token));
    // An unfamiliar name can still reach the local office via the 50% lexical
    // fallback. Do not drop an unknown word immediately after a title (or
    // before the surname); keep clinical intent shortcuts independent.
    const unknown = word => word && !stop.has(word) && !vocabulary.has(word);
    // Words such as پروانه are both common nouns and personal names.
    // The order "title + given name + surname" disambiguates them here.
    const otherGivenName = /(?:^| )دکتر [^ ]+ قزلباش(?: |$)/u.test(reduced);
    const detected = detectIntent(authorQuestion ? reduced : original, entity && !authorQuestion,
      reduced, otherGivenName, otherCities);
    // A broad revision shortcut must not outrank a complete indexed title.
    // Specific symptom and warning destinations take priority as before.
    const exactRevision = detected === "revision" && headingKeys.has(addressed);
    const genericSelection = selectionHeading && (["botox", "filler", "aesthetic-physician",
      "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah-heading"].includes(detected) ||
      detected?.includes("-doctor-selection"));
    const intent = exactRevision || genericSelection ? null : detected;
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
    const practiceLocation = (foreignPracticeLocation(reduced) || ambiguousPracticeLookup(original)) && (!intent ||
      ["saeed-ghezelbash-clinic-contact-and-location", "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah-heading"].includes(intent));
    const uncertain = practiceLocation || elsewhere || Boolean(fallback && (otherGivenName || unknown(candidate) || unknown(given) && !/^(?:آقای|اقای|جناب)$/u.test(given)));
    // "Who is Dr. <other name> <identifier>" can otherwise match the
    // profile solely on "who is dr". A partial name or initials alone
    // cannot establish a conflict. Never promote these to an exact ID.
    const named = !entity && /^who is (?:dr|doctor) ([a-z]+(?: [a-z]+){0,5}) [aq]?[0-9]{6,}$/u.exec(original);
    const parts = named ? named[1].split(" ").filter(word => word.length > 1 && !/^(?:dr|doctor|md)$/.test(word)) : null;
    const otherProfile = parts?.length && !parts.some(word => names.some(name =>
      name.split(" ").some(token => token.startsWith(word) ||
        token.replace(/[aeiou]/g, "") === word.replace(/[aeiou]/g, ""))));
    return {
      lookupText: String(value ?? "").trim(),
      otherProfile: Boolean(otherProfile),
      original, phrase: reduced || original, tokens: [...new Set(filtered.length ? filtered : raw)],
      addressedTitle: introduction && introduction !== original && headingKeys.has(introduction) ? introduction : null,
      lastToken: raw.at(-1), entity, entityOnly: entity && raw.length === 0,
      requireAll, uncertain, practiceConflict:conflictingPracticeSubject(reduced), intent: uncertain ? null : intent,
    };
  };
  const matches = (item, term, position) => {
    let best = 0;
    for (const {word, phrase, boost} of term.options) {
      let frequency = item.frequency.get(word) ?? 0, prefix = false;
      if (phrase && (" " + item.key + " ").includes(phrase)) frequency = 1;
      if (!frequency && term.prefix && word.length >= 3 && !phrase)
        for (const [token, occurrences] of item.frequency)
          if (token.startsWith(word) && occurrences > frequency) { frequency = occurrences; prefix = true; }
      if (!frequency) continue;
      const value = frequency * 2.2 / (frequency + 1.2 * (.25 + .75 * item.length / averageLengths[position]))
        * boost * (prefix ? .7 : 1);
      if (value > best) best = value;
    }
    return best;
  };
  const score = (record, query) => {
    if (query.practiceConflict && /^\/(?:saeed-ghezelbash-clinic-contact-and-location|dr-saeed-ghezelbash-aesthetic-clinic-kermanshah|saeed-ghezelbash-research-education-and-clinical-decisions)(?:#|$)/.test(record.href ?? "")) return 99;
    if (query.entityOnly) return record.level === 1 ? 0 : 99;
    if (!query.tokens.length || query.uncertain) return 99;
    let matched = 0, relevance = 0;
    let terms = prepared.get(query);
    if (!terms) {
      terms = query.tokens.map(token => variants(token, query.lastToken));
      prepared.set(query, terms);
    }
    for (const term of terms) {
      const title = matches(record.fields[0], term, 0),
        alias = matches(record.fields[1], term, 1),
        context = matches(record.fields[2], term, 2);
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
function practiceIntent(phrase, entity, otherCities, specificOnly = false) {
  const short = practiceNameContext(phrase);
  // Collapse conversational endings only on recognized practice words.
  const request = short
    .replace(/(?:^| )(مطب|کلینیک|نوبت|شماره|تلفن|آدرس|ساعت|پیج|ایمیل)(?:تون|تان|شون|مو|مون)(?= |$)/gu, " $1")
    .replace(/(?:^| )(دکتر|پزشک)ه(?= |$)/gu, " $1")
    .replace(/(?:^| )کرمانشاهه(?= |$)/gu, " کرمانشاه").trim();
  const named = entity || short !== phrase;
  // Reject a conflicting institution before using any contact shortcut.
  if (conflictingPracticeSubject(request)) return null;
  const clinician = named || /(?:^| )(?:دکتر|پزشک|ایشون|ایشان)(?: |$)/u.test(request);
  // A reception desk can belong to any institution.
  const office = /(?:^| )(?:مطب|کلینیک|منشی)(?: |$)/u.test(request);
  const travel = /(?:قبل|پیش) (?:از )?(?:سفر|حرکت|خرید بلی?[تط])|شهر(?:های)? (?:دیگه|دیگر)|از شهرستان|بین شهری|از راه دور/u.test(request);
  const particles = PRACTICE_PARTICLES;
  const verbs = PRACTICE_VERBS;
  const tokens = request.split(" ").filter(word => word && !particles.test(word) && !verbs.test(word));
  const only = (...sets) => tokens.every(word => sets.some(set => set && set.test(word)));
  // In conversational queries, two cues can identify a destination even
  // when some words are new. Do not approximate proper names, places,
  // registration numbers or questions about procedures.
  const words = phrase.split(" ");
  const possibleName = words.some((word, i) => {
    const next = words[i + 1];
    if (!next || !/^(?:دکتر|پزشک|مطب|کلینیک)$/u.test(word)) return false;
    // A current-address qualifier is not a clinic name. Preserve
    // ambiguity if another name or an unrecognized location follows.
    if (/^(?:جدید|فعلی)$/u.test(next) && /^(?:آدرس|ادرس|نشانی|نشونی|لوکیشن) (?:مطب|کلینیک) (?:جدید|فعلی)(?: (?:کجاست|کجاس|چیه|چیست|کرمانشاه))?$/u.test(request)) return false;
    if (next === "داخل" && /^(?:نقشه|گوگل|مپ|google|نشان|بلد)$/u.test(words[i+2])) return false;
    if (/^(?:واقع|مستقر)$/u.test(next) && words[i + 2] === "در") return false;
    if (/^(?:(?:هماهنگ|هماهنگی) (?:کن(?:م|ی|یم|ید|ین|ند|ن)|کرد(?:م|یم))|(?:وقت|نوبت) بگیر(?:م|ی|یم|ید|ین|ند|ن))$/u
      .test(next + " " + words[i + 2])) return false;
    // A communication verb after the title is not the institution/person's
    // name. Require the verb too: "کلینیک ارتباط تهران" remains a named place.
    if (/^(?:ارتباط (?:بگیر(?:م|ی|یم|ید|ین|ند|ن)?|برقرار)|پیام (?:بد(?:م|ی|یم|ید|ین|ن)|بده(?:م|ی|یم|ید|ند)?|بفرست(?:م|ی|یم|ید|ین|ند)?|ارسال))$/u
      .test(next + " " + words[i + 2])) return false;
    if (/^(?:تزریق|درمان|ترمیم|معاینه) (?:میکن(?:ن|ند|ه)|انجام)$/u.test(next + " " + words[i + 2])) return false;
    if (/^خدمات (?:ارائه|انجام)$/u.test(next + " " + words[i + 2])) return false;
    if (named && (next === "خود" || next === "توسط" && /^(?:خود|شخص)$/u.test(words[i + 2]))) return false;
    if (named && /^(?:دیگه|دیگر)$/u.test(next) && /به جای|انجام/u.test(request)) return false;
    return !particles.test(next) && !verbs.test(next) &&
      !/^(?:قزلباش|مطب|کلینیک|زیبایی|تحصیلات|پزشکی|درس|مقاله|(?:یک|دو|سه|چهار|پنج)?شنبه|جمعه|ساعت|بازه|باز|تعطیل|فعالیت|روز|شماره|تلفن|ایمیل|تماس|آدرس|کد|نظام|ویزیت|پذیرش|خودش|انجام|مال|قبلا|گاهی|راجع|درباره|شخصی)$/u.test(next);
  });
  const initialConsultation = /مشاوره|مشورت/u.test(request) && /اولیه|ابتدایی/u.test(request);
  const remoteChannel = /آنلاین|انلاین|اینترنتی|مجازی|تصویری|غیر ?حضوری|راه دور/u.test(request);
  const outsidePatient = /(?:خارج|بیرون)(?: از)? (?:ایران|کشور|کرمانشاه)/u.test(request);
  const cityOf = word => otherCities.has(word) ? word :
    [word.replace(/م$/u, ""), word.replace(/ام$/u, "")].find(city => otherCities.has(city));
  const placeTokens = practiceLocationContext(request).split(" ");
  const knownSubject = !possibleName && !foreignPracticeLocation(request) &&
    !placeTokens.some(t => cityOf(t) || /[0-9]{3,}/u.test(t)) &&
    !/تخفیف|فروش|حقوقی|آموزشگاه|آرایشگاه|بیمه|فروشگاه|داروخانه|هتل|بانک|رستوران|بنگاه|شرکت|پرواز|اتوبوس/u.test(request) &&
    !/(?:^| )(?:آقای|خانم|جناب) (?!دکتر(?: |$)|پزشک(?: |$)|$)/u.test(request);
  const highConfidence = knownSubject &&
    !/علائم|جراحی|درصد|عارضه|عوارض|مشکل|قرص|دارو|پماد|لیزر|داخلی/u.test(request) &&
    (!/تزریق|درمان|قیمت/u.test(request) || qualifiedConsultationAccess(request));
  const appointment = "saeed-ghezelbash-clinic-contact-and-location";
  const practicePage = "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah-heading";
  const practice = /^(?:مطب|کلینیک|منشی|پذیرش|زیبایی)$/u;
  const bio = "saeed-ghezelbash-research-education-and-clinical-decisions";
  // Past study is an implicit question about this physician. An infinitive
  // after "for" describes a prospective student's choice, not a credential.
  const prospectiveStudy = /برای (?:خواندن|خوندن|تحصیل)|(?:قصد دارم|می ?خواهم|می ?خوام) (?:تحصیل کن|پزشکی بخوان|پزشکی بخون)|ثبت نام|کنکور|بورسیه/u.test(request);
  const pastStudy = !prospectiveStudy && /(?:^| )(?:خوند(?:ه|ن|ند|ین)?|خواند(?:ه|ند|ید)|فارغ التحصیل(?:ی)?(?: (?:شد(?:ه|ن|ند|ید)?|هست(?:ن|ند)?))?|(?:تموم|تمام) (?:کرد(?:ه|ن|ند|ید)?|شد(?:ه|ن|ند)?))(?= |$)/u.test(request);
  const studyHistory = !prospectiveStudy && /(?:محل|سوابق|پایان|اتمام) تحصیل|(?:تاریخ|سال) فارغ التحصیلی/u.test(request);
  // A question about the practice's authored information can name a procedure
  // without asking for procedure selection. Keep this narrow pass separate
  // from generic contact: explicit clinical warnings are handled first.
  if (knownSubject) {
    const firstVisit = /قبل (?:از )?(?:مراجعه|ویزیت|اومدن|آمدن)|(?:جلسه|مراجعه|ویزیت|بار|دفعه|مشاوره) اول|اولین (?:جلسه|مراجعه|ویزیت)|(?:بررسی|ارزیابی|مشاوره) اولیه/u.test(request);
    const preparation = firstVisit && /عکس|مدارک|دارو|حساسیت|سوابق|سابقه/u.test(request) &&
      /آماده|بیارم|ببرم|بفرست|ارسال|همراه|لیست|زاویه/u.test(request);
    const movingPhoto = /عکس/u.test(request) && /فیلم|ویدیو/u.test(request) &&
      /خندیدن|لبخند|حرکت/u.test(request) && /نشون|نشان|بفرست|ارسال/u.test(request);
    if (preparation || movingPhoto) return "clinic-before-visit-information";
    if (/پیگیری/u.test(request) && /برگشت|بازگشت/u.test(request) && /شهر|راه دور/u.test(request))
      return "clinic-follow-up-after-returning-home";
    if (qualifiedConsultationAccess(request)) return appointment;
    if ((named || clinician) &&
        (/(?:نظام پزشکی|شماره نظام)/u.test(request) && /استعلام|ثبت|چک|سایت|بررسی/u.test(request) ||
         !prospectiveStudy && (/مدرک|تحصیلات|انجمن|رزومه/u.test(request) && /پزشکی|عضو|چیه|چیست|آموزشی|تحصیلی|علمی/u.test(request) ||
          /دانشگاه|درس|فارغ/u.test(request) && (pastStudy || studyHistory)) ||
         /اسم|نام|فامیل/u.test(request) && /انگلیسی|کامل/u.test(request) ||
         /مقاله|پژوهش|تحقیق|نوشته|کار علمی/u.test(request) && /منتشر|چاپ|پژوهش|تحقیق|نوشته|اسکالر/u.test(request) ||
         /پزشک(?:ان|ها|ای)|پزشکان/u.test(request) && /کارگاه|کلاس|درس|یاد داد|آموزش|ورکشاپ/u.test(request))) return bio;
    if (/دانشگاه/u.test(request) && /پزشکی/u.test(request) && pastStudy &&
        /کدوم|کدام|چه|کی /u.test(request)) return bio;
    if (entity && /^(?:همون|همان)(?: یا دو نفرن)?$/u.test(request)) return bio;
    if ((named || clinician) && /چرا/u.test(request) && /تزریق|درمان/u.test(request) &&
        /مخالفت|نه می|امتناع|انجام (?:نده|نمی)|صرف نظر/u.test(request))
      return "saeed-ghezelbash-clinical-responsibility";
    const responsibility = (/چه کسی|خود (?:دکتر|پزشک|ایشون|ایشان)|پزشک(?:ان|ها|ای)|دکتر دیگه|دستیار|اپراتور/u.test(request) ||
        named && /(?:^| )(?:شخص|شخصا|خود)(?: |$)/u.test(request)) &&
      /انجام|تزریق|تصمیم|پیگیری|کیا|جای|(?:^| )کار(?: |$)/u.test(request);
    const ownership = /مالک|صاحب(?! اثر)|مال خود|تعلق|تاسیس|تأسیس|بنیانگذار|شریکی|شخصی|اداره|چند ?پزشکی/u.test(request);
    if ((office || clinician || named) && (responsibility || ownership) ||
        /معاینه/u.test(request) && /چه کسی/u.test(request) && /تصمیم/u.test(request) && /پیگیری/u.test(request)) return practicePage;
    if (/(?:میدان|میدون) (?:17|هفده) شهریور/u.test(request) && /ساختم/u.test(request) &&
        /کدام|کدوم|چه|اسم|نام|بگرد|پیدا/u.test(request)) return appointment;
    if (/مشاوره|مشورت/u.test(request) && /رایگان/u.test(request) &&
        /اینستا|اینستاگرام/u.test(request) && /آیدی|ایدی|پیام/u.test(request)) return appointment;
    if (clinician && /پیج/u.test(request) && /آیدی|ایدی/u.test(request) && /اصلی|رسمی/u.test(request)) return appointment;
    if (/نظر (?:پزشکی )?دوم/u.test(request) && /ارزش|صرف|می ارزه/u.test(request) && /بیام|سفر|راه دور/u.test(request))
      return "out-of-town-aesthetic-patients-iran";
  }
  if (!possibleName && !foreignPracticeLocation(request) &&
      (/بیمار|مراجع|کسی/u.test(request) || clinician && /سابقه مراجعه/u.test(request)) &&
      /قبلا|تا حالا|تاریخ|سابقه مراجعه|بوده اند|بودن/u.test(request) &&
      /از |شهر|کشور|عراق/u.test(request) && /داشت|اومد|آمد|مراجعه/u.test(request))
    return "historical-patient-origin-summary";
  if (specificOnly) return null;
  const contactChannel = /شماره|موبایل|تماس|تلفن|ایمیل|پیج|اینستا|دایرکت|آیدی|زنگ|ارتباط|پیام/u.test(request);
  const booking = /وقت|نوبت/u.test(request) && /گرفت|بگیر|رزرو|تعیین|هماهنگ/u.test(request) ||
    /مراجعه|ویزیت|معاینه/u.test(request) && /رزرو|تعیین|هماهنگ/u.test(request);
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
       !prospectiveStudy && /تحصیل|دانشگاه|فارغ|درس/u.test(request) && (pastStudy || studyHistory || /مدرک|تحصیلات/u.test(request)) ||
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
  // Specific preparation/follow-up questions precede generic contact. Taking
  // a photo before a visit is not a request to obtain an appointment.
  if (highConfidence && initialConsultation && (remoteChannel || outsidePatient || contactChannel || clinician || office))
    return appointment;
  if (highConfidence && booking && (office || clinician || contactChannel || /مراجعه|ویزیت/u.test(request)))
    return appointment;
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
  const map = /لوکیشن|آدرس|ادرس|نشانی|نشونی|مپ|مسیریابی|مختصات|نقشه/u.test(request) ||
    /ویستا|(?:میدان|میدون) (?:17|هفده) شهریور/u.test(request) && /پیدا|کجا|چطور|چگونه/u.test(request);
  if ((office || clinician) && (hours || contactChannel || map || /نوبت|رزرو/u.test(request)) ||
      named && /روز|ساعت|مراجعه|ساختم/u.test(request) ||
      remote && /اول|هزینه|رایگان|پول|قیمت/u.test(request) ||
      hours && /شیفت|مطب|کلینیک/u.test(request)) return appointment;
  return null;
}

function imageRightsQuery(text) {
  return /بازنشر|استفاده مجدد|مجوز|اجازه|کپی|حق (?:نشر|انتشار)/u.test(text) &&
    /عکس|تصویر|تصاویر|پوستر|آیکون|نماد/u.test(text);
}
// Never infer permission to republish patient photos or footage from a
// disclosure covering office imagery, icons and selected video posters.
function outsideImageLicense(text) {
  // The poster for the Kurdish testimonial is listed. Its footage and
  // individual portraits (including photos of the physician) are separate.
  const subject = text.replace(/پوستر(?:های?)? (?:ویدیوی? |ویدئوی? )?تجربه مراجع کرد(?:ی)?(?= |$)/gu, "");
  if (/قبل|بعد|بیمار|مراجع|مشتری|شخصی|نمونه ?کار|عمل|تزریق|جراحی/u.test(subject) ||
      /(?:عکس|تصویر|تصاویر)(?:ای|های?)? (?:های? )?(?:من|دکتر|پزشک|سعید|قزلباش)(?: |$)/u.test(subject)) return true;
  // A poster of a video can be licensed. A poster plus separate footage cannot.
  return /فیلم|ویدیو|ویدئو|کلیپ/u.test(subject.replace(/پوستر(?:های?)? (?:فیلم|ویدیو|ویدئو|کلیپ)/gu, ""));
}

// Return a configured intent or an existing search record ID. The manifest
// supplies the actual destination and label. Never construct a clinic URL.
function detectGuideIntent(text, entity, reduced = text, otherGivenName = false, otherCities = []) {
  const words = new Set(text.split(" "));
  const any = (...terms) => terms.some(term => words.has(term));
  const documentationMedia = /عکس/u.test(text) && /فیلم|ویدیو/u.test(text) &&
    /خندیدن|لبخند|حرکت/u.test(text) && /نشون|نشان|بفرست|ارسال/u.test(text);
  // The disclosure licenses listed images/icons/posters, not complete videos.
  // Resolve the owner of the requested media before practice-ownership cues.
  // A physician mentioned elsewhere does not license another named source.
  const mediaContext = practiceNameContext(reduced);
  const mediaLookup = imageRightsQuery(text);
  const foreignMediaSource = [...otherCities].some(city => words.has(city)) ||
    /(?:^| )(?:دانشگاه|سازمان)(?: |$)/u.test(mediaContext) ||
    /(?:^| )(?:سایت|وب سایت|کلینیک|مطب) (?!(?:اجازه|رو|را|خود|شما|برای|چه|آیا|چیست|چیه|است|هست|منتشر|استفاده|کجا|کجاست|چطور|چگونه|در|با|از|و|به)(?: |$))[^ ]+/u.test(mediaContext);
  // Colloquial rights questions must identify one of our image sources,
  // without additional subjects, unrelated names, locations or symptoms.
  const scopedMedia = !/کپی|حق (?:نشر|انتشار)/u.test(text) ||
    mediaContext.split(" ").every(t => PRACTICE_PARTICLES.test(t) || PRACTICE_VERBS.test(t) ||
      /^(?:سلام|کپی|حق|نشر|انتشار|بازنشر|شرایط|مجوز|اجازه|لازم|لازمه|عکس|تصویر|تصاویر|عکسای|عکسها|عکسهای|پوستر|نماد|آیکون|سایت|وب|مطب|کلینیک|صاحب|اثر|نام|انتساب)$/u.test(t));
  if (mediaLookup && scopedMedia && !outsideImageLicense(text) && !otherGivenName && !foreignMediaSource &&
      (entity || mediaContext !== reduced || /(?:^| )(?:سایت|وب سایت|کلینیک|مطب)(?: |$)/u.test(mediaContext)))
    return "media-license-title";
  // Resolve only the requested media subject. Otherwise leave the ranking
  // to the index so that a speaker's name does not imply a provider search.
  if (!documentationMedia && /(?:^| )(?:فیلم|ویدیو|ویدئو|کلیپ|video)(?:ی|ها|های)?(?: |$)/u.test(text)) {
    if (any("جالپرو", "jalupro") && any("پروفایلو", "profhilo")) return "video-saeed-ghezelbash-jalupro-vs-profhilo";
    if (/جوان ?ساز(?:های|ها)? تزریقی/u.test(text)) return "video-saeed-ghezelbash-jalupro-vs-profhilo";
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
  if (botox && after && /پلک/u.test(text) && /افتاد|پتوز|(?:اومد|آمد|رفته|رفت)(?:ه)? پایین|پایین (?:اومد|آمد|رفت)(?:ه)?/u.test(text)) return "botox-induced-eyelid-ptosis-causes";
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
  if (!otherGivenName && !postTreatmentSymptoms(text)) {
    const inquiry = practiceIntent(reduced, entity, otherCities, true);
    if (inquiry) return inquiry;
  }
  if (/نظر (پزشکی )?دوم/u.test(text)) return "second-opinion";
  // Only the prior treatment dossier, not a first visit or insurance claim.
  if (/مدارک|اطلاعات|سوابق/u.test(text) && /(?:بررسی|ارزیابی|بازخوانی)/u.test(text) &&
      /(?:^| )(?:تزریق|فیلر|ژل|بوتاکس|نخ)(?: ?های?)? قبلی/u.test(text) &&
      practiceNameContext(reduced).split(" ").every(t => PRACTICE_PARTICLES.test(t) || PRACTICE_VERBS.test(t) ||
        /^(?:سلام|برا|بررسی|ارزیابی|بازخوانی|تزریق|ژل|فیلر|بوتاکس|نخ|تزریقهای|قبلی|قبلیم|مدارک|مدارکی|اطلاعات|اطلاعاتی|سوابق|سوابقی|بیارم|ببرم|بفرستم|لازم|لازمه|نیاز|دارید|هست)$/u.test(t)))
    return "revision-intake-information";
  if (/اورفیل|بیش از حد فیلر|صورت پر شده|پرونده پیچیده/u.test(text)) return "complex-correction";
  if (filler && any("اصلاح") && any("بد", "نامناسب", "خراب")) return "filler-correction-without-overfilling";
  if (/اصلاح|ترمیم|نتیجه نامطلوب/u.test(text)) return "revision";
  if (botox && any("سردرد") && any("بعد", "پس")) return "headache-after-botox";
  if (botox && any("میگرن") && /پیشانی|پیشونی/u.test(text) && /فرق|تفاوت|مقایسه|یکی|همان|همون/u.test(text))
    return "migraine-botox-vs-cosmetic-forehead-botox";
  // The candidacy section explicitly describes provision of this service.
  // Keep diagnosis, adverse effects, brand and specialty questions separate.
  if (botox && any("میگرن") && !otherGivenName &&
      /(?:مزمن|انجام می ?(?:دین|دید|دهید|دن|دهند)|می ?زن(?:ید|ین|ن|ند)|ارائه می ?کن(?:ید|ین|ن|ند))/u.test(text) &&
      !after && !brand && !kind && !best &&
      practiceNameContext(reduced).split(" ").every(t => PRACTICE_PARTICLES.test(t) || PRACTICE_VERBS.test(t) ||
        /^(?:بوتاکس|بوتولینوم|توکسین|میگرن|مزمن|انجام|ارائه|تزریق|چطوریه|دین|دید|دهید|دن|دهند|میدین|میدید|میدهید|میدن|میدهند|میزنید|میزنین|میزنن|میزنند|زنید|زنین|زنن|زنند|میکنید|میکنند|اطلاعات|دنبال|سلام)$/u.test(t)))
    return "migraine-botox-candidacy";
  if (botox && /میگرن|سردرد/u.test(text))
    return text.includes("درمان میگرن") ? "migraine-botox-candidacy" : "migraine-botox";
  if (botox && /تعریق|عرق/u.test(text) && !/بعد|جبران|عوارض|خطر/u.test(text)) return "hyperhidrosis-botox-clinical-decision";
  if (botox && /هنوز/u.test(text) && /اخم|پیشانی|پیشونی|خط/u.test(text) && /تکون|تکان|حرکت/u.test(text))
    return "botox-resistance-and-nonresponse";
  if (botox && (/نتیجه طبیعی|بوتاکس طبیعی/u.test(text) && !after ||
      /طبیعی (?:ماندن|موندن)|حفظ (?:حالت|حرکت)/u.test(text) && /حرکت|حالت/u.test(text)) &&
      !/عارضه|عوارض|خطر|درد|اختلال/u.test(text))
    return "natural-botox-and-preserved-facial-movement";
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
  // Only a complete candidacy question can use the idiom «به درد ... میخوره».
  // Actual pain or other symptom wording must continue to the clinical rules.
  if (thread && any("لیفت") && /(?:^| )(?:کی|کیا|کسایی|چه (?:کسی|کسانی|کسایی|افرادی)|کاندید)(?: |$)/u.test(text)) {
    const suitability = practiceNameContext(reduced).replace(/به درد (?=(?:کی|چه )[^ ]* .*(?:می ?خوره|می ?خورد))/u, "");
    if (suitability.split(" ").every(t =>
        /^(?:سلام|لطفا|آیا|لیفت|صورت|با|نخ|برای|واسه|چه|کی|کیا|کسی|کسایی|کسانی|افرادی|کیست|است|هست|هستند|مناسب|مناسبه|مناسبی|کاندید|ن?می|خوره|ن?میخوره|خورد|ن?میخورد|خوب|خوبه|نباید|کنه|کنن|کند|کنند|نیست|نیستن|نیستند)$/u.test(t))) {
      if (any("نباید", "نیست", "نیستن", "نیستند") || /نمی ?خور/u.test(suitability)) return "thread-lift-noncandidacy-and-treatment-refusal";
      if (/مناسب|کاندید|خوب|می ?خور/u.test(suitability)) return "ideal-thread-lift-candidate";
    }
  }
  // Leave ambiguous or more specific clinical questions to lexical ranking.
  if (any("ورم", "تورم") || /خطر|ریسک|عفونت|آسیب|نازک|مراقبت|باردار|شیرده|حساسیت|درد|اورژانس|افتادگی پلک/u.test(text) ||
    /کبودی|هشدار|نابینا|انسداد|کاندید|بعد از|پتوز|نکروز|اختلال|التهاب|تاری دید/u.test(text)) return null;

  // Keep compound spellings and possessives together after emergency,
  // correction and mixed-procedure intents have taken precedence.
  if (filler && /(?:^| )لب(?:م|ت|ش|ها(?:م|ت|ش)?)?(?: |$)/u.test(text) &&
      /(?:^| )(?:جا ?به? ?جا(?:یی)?|مهاجرت)(?: |$)/u.test(text) &&
      !/عوارض|ورم|عفونت|درد|کبودی|نوبت|تلفن|وقت|شماره|آدرس|بهترین/u.test(text))
    return "lip-filler-migration-causes";
  if (botox && /(?:^| )بی ?بی بوتاکس(?: |$)/u.test(text) &&
      /(?:^| )(?:امن|ایمن)(?: ?تر)?ه?(?: |$)/u.test(text) &&
      !/عوارض|خطر|باردار|شیرده|عفونت|درد|ممنوع|نوبت|تلفن|وقت|شماره|آدرس|بهترین/u.test(text))
    return "baby-botox-safety";

  // Explicit requests for a visit can include the topic of consultation.
  // Restrict the entire phrase to booking vocabulary after clinical triage.
  // Never infer availability, a service offer, another office or a location.
  const visitRequest = text.replace(/^(?:دکتر |(?:دکتر )?(?:محمد ?)?سعید )قزلباش | (?:دکتر |(?:دکتر )?(?:محمد ?)?سعید )قزلباش$/u, "");
  if (!otherGivenName && /(?:^| )(?:نوبت|وقت|مشاوره)(?: |$)/u.test(visitRequest) &&
      /(?:^| )(?:بگیرم|بگیریم|می ?خوام|می ?خواهم|می ?خواستم|رزرو کنم|زنگ بزنم)(?: |$)/u.test(visitRequest) &&
      /(?:^| )(?:بوتاکس|فیلر|ژل|لیفت نخ|سابسیژن|وقت مشاوره)(?: |$)/u.test(visitRequest) &&
      visitRequest.split(" ").every(token =>
        /^(?:چطور|چگونه|از|به|کجا|چه|شماره|میشه|میتونم|می|خوام|خواهم|خواستم|میخوام|میخواهم|میخواستم|من|یه|یک|برای|جهت|لطفا|وقت|نوبت|رزرو|کنم|بگیرم|بگیریم|زنگ|بزنم|مشاوره|اولیه|حضوری|بوتاکس|فیلر|ژل|لب|لیفت|نخ|سابسیژن)$/u.test(token)))
    return "saeed-ghezelbash-clinic-contact-and-location";

  // Descriptive questions can omit the page's technical treatment name.
  // Match their clinical subject; no provider or service offer is inferred.
  if (filler && any("لب") && /فک/u.test(text) && /فرق|تفاوت|مقایسه/u.test(text))
    return "filler-selection-by-material-area-and-risk";
  if (any("اسکالپترا", "sculptra") && /نخ مایع/u.test(text) && /همون|همان|فرق|تفاوت|حساب/u.test(text))
    return "sculptra-biostimulation-vs-thread-lift";
  if (any("pcl") && any("pdo") && !any("plla", "plga") && any("لیفت", "نخ") && !botox && !filler && !booster)
    return "thread-material-properties";
  if (thread && !selection && any("ابرو", "شقیقه") && any("لیفت")) return "brow-thread-lift-natural-eye-position";
  if (/جراحی|(?:^| )عمل(?: |$)|سانترال|لیفت/u.test(text) && /فاصله|طول|کوتاه/u.test(text) && /لب بالا/u.test(text) && /بینی/u.test(text))
    return "central-lip-lift-for-long-upper-lip";
  if (/پشت دست/u.test(text) && /جوان ?سازی/u.test(text)) return "hand-rejuvenation";
  if (/غبغب/u.test(text) && /چرب/u.test(text) && /پوست/u.test(text) && /شل|افتاد/u.test(text))
    return "submental-fat-vs-skin-laxity-vs-retruded-chin";

  // A validated request to obtain initial consultation can name its service.
  // The symptom, revision and clinical-safety priorities above still win.
  if (!otherGivenName && ((!botox && !filler && !thread && !booster) || qualifiedConsultationAccess(reduced))) {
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

// Resolve exact research and registry locators against the active page.
// A link on the office, a co-author or an ambiguous graph is insufficient.
function documentedProfileLookup(text, identity) {
  const author = /^(?:OpenAlex |https:\/\/openalex\.org\/)?(A[0-9]+)$/.exec(text);
  const scholar = /^(?:Google Scholar |https:\/\/scholar\.google\.com\/citations\?user=)([A-Za-z0-9_-]{12})$/.exec(text);
  const target = author ? "https://openalex.org/" + author[1]
    : scholar ? "https://scholar.google.com/citations?user=" + scholar[1]
    : /^https:\/\/membersearch\.irimc\.org\/member\/profile\?id=[0-9a-f-]{36}$/.test(text) ? text : null;
  if (!target) return false;
  try {
    const source = globalThis.document?.querySelector("script#schema-core-mainentity,script#canonical-entity-graph");
    if (!source) return false;
    const people = JSON.parse(source.textContent)["@graph"].flatMap(n => [n, n.mainEntity])
      .filter(n => n?.["@id"] === "https://www.ghezelbaash.ir/#saeed-ghezelbash" && (n["@type"] || n.sameAs));
    if (people.length !== 1) return false;
    const types = people[0]["@type"];
    if (!Array.isArray(types) || !types.includes("IndividualPhysician") || !types.includes("Person") || types.includes("PhysiciansOffice")) return false;
    const links = new Set(people[0].sameAs.map(l => typeof l === "string" ? l : l["@id"]));
    const orcids = [...links].filter(link => /^https:\/\/orcid\.org\//.test(link));
    return links.has(target) && orcids.length === 1 && identity.identifiers.some(id =>
      /^(?:[0-9]{4}-){3}[0-9]{3}[0-9X]$/.test(id) && orcids[0] === "https://orcid.org/" + id);
  } catch { return false; }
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
	// Accept an exact, labelled identifier or a canonical profile URL.
  // Never strip a referring person's name or an unrelated provider prefix.
  const labelled = /^(?:orcid(?: id)? |(?:https? )?orcid org )([0-9]{4} [0-9]{4} [0-9]{4} [0-9]{3}[0-9x])$/u.exec(query.original)
    || /^(?:wikidata |(?:https? )?(?:www )?wikidata org (?:wiki|entity) )(q[0-9]+)$/u.exec(query.original);
  // Tokenization makes orcid-org indistinguishable from orcid.org.
  // Check URL boundaries before accepting the normalized identifier.
  const text = query.lookupText || "";
  if (labelled && (/[\/\\@]/.test(text) || /^(?:https? )?(?:orcid org|(?:www )?wikidata org) /u.test(query.original))) {
    // Keep quoted links, localized digits, a DNS root dot and labels
    // without a URL. Do not discard punctuation inside a host name.
    const url = text.replace(/^[\p{Ps}\p{Pi}\p{Cf}\s\x60<"'*]+|[\p{Pe}\p{Pf}\p{Cf}\s\x60>"'*.!…،,؟?#:؛;]+$/gu, "");
    const valid = /^(?:https?:\/\/)?orcid\.org\.?\/(?:\p{Nd}{4}(?:\s*[\p{Pd}−]\s*|\s+)){3}\p{Nd}{3}[\p{Nd}x]\/?$/iu.test(url)
      || /^(?:https?:\/\/)?(?:www\.)?wikidata\.org\.?\/(?:wiki|entity)\/Q\p{Nd}+\/?$/iu.test(url)
      || /^(?:orcid[. ]org|(?:www[. ])?wikidata[. ]org (?:wiki|entity)):? [^\/\\@]+$/i.test(url);
    if (!valid) return void 0;
  }
  const compact = /^orcid(?: id)?(?:\s*:\s*|\s+)[0-9۰-۹٠-٩]{16}$/i.test(text)
    && /^orcid(?: id)? ([0-9]{4})([0-9]{4})([0-9]{4})([0-9]{4})$/u.exec(query.original);
  const identifierQuery = labelled?.[1] ?? (compact ? compact.slice(1).join(" ") : query.original);
  if (!registration && !registered && !identity.identifiers.some((identifier) => normalize(identifier) === identifierQuery) && !query.entityOnly
      && !documentedProfileLookup(text, identity)) return void 0;
	const heading = identity.profiles[language.split("-")[0]] ?? identity.profiles.fa;
	return records.find((record) => record.id === heading);
};

// Resolve copy from the translated guide, including its contact labels, to
// existing sections. Use whole normalized requests only. A prefix alone must
// not redirect a request for a different physician or branch to this office.
function localizedGuideTarget(text, language) {
  const locale = language.toLowerCase(), clinic = "dr-saeed-ghezelbash-aesthetic-clinic-information-";
  const here = locale === "ar-iq" || locale === "ckb-iq" || locale === "en" ? locale : "";
  if (locale === "ar-iq" && text === "کرمانشاه") return "best-facial-aesthetic-doctor-cosmetic-surgery-kermanshah-iran-ar-iq";
  if (/^کلینیک زیبایی دکتر (?:محمد ?)?سعید قزلباش$/u.test(text))
    return "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah-heading";
  if (/^google maps? (?:ratings|reviews)$/u.test(text))
    return "aesthetic-physician-ratings-patient-satisfaction-" + (here || "en");
  if (/^(?:google maps?|instagram|(?:98 ?|0)930 ?820 ?9494)$/u.test(text))
    return here ? clinic + here : "saeed-ghezelbash-clinic-contact-and-location";
  // Recognize only complete office lookups. A foreign city or another name
  // must still disqualify the request even if other terms match.
  const english = text.replace(/^(?:dr )?(?:saeed )?ghezelba(?:a)?sh (?:s )?| (?:of |with |for )?(?:dr )?(?:saeed )?ghezelba(?:a)?sh$/u, "");
  if (/^(?:kermanshah )?(?:clinic(?: information)?|(?:clinic )?(?:address|location|(?:telephone|phone)(?: number)?|contact|directions|opening hours)|contact via instagram|(?:book (?:an )?)?appointment|aesthetic clinic|google maps?)(?: (?:in )?kermanshah)?$/u.test(english) ||
      /^(?:where is (?:the )?(?:(?:dr )?(?:saeed )?ghezelba(?:a)?sh (?:s )?)?clinic(?: located)?|how (?:can|do) i (?:book (?:an )?appointment|contact (?:the )?clinic))$/u.test(english))
    return clinic + (here || "en");
  if (/^(?:(?:عنوان|رقم هاتف|هاتف|موقع|معلومات|این تقع) العیادة|(?:(?:عنوان|رقم هاتف|هاتف|موقع|معلومات|این تقع) )?عیادة الدکتور سعید قزلباش(?: للتجمیل)?|(?:رقم هاتف|هاتف) الدکتور سعید قزلباش|عیادة کرمانشاه|العیادة|العنوان|(?:رقم )?الهاتف|هاتف|اتصال|التواصل عبر انستغرام|انستغرام|خرائط جوجل|ساعات العمل|(?:حجز )?موعد)(?: فی کرمانشاه)?$/u.test(text))
    return clinic + "ar-iq";
  if (/^(?:زانیاریی کلینیک|(?:ناونیشانی |(?:ژمارەی )?تەلەفۆنی )?کلینیکی (?:جوانکاریی )?دکتۆر سەعید قزلباش|کلینیکی کرماشان|ناونیشان|ناونیشانی کلینیک|(?:ژمارەی )?تەلەفۆن(?:ی (?:کلینیک|دکتۆر سەعید قزلباش))?|پەیوەندی(?: لە ڕێگەی ئینستاگرامەوە)?|ئینستاگرام|(?:وەر)?گرتنی کات|کاتەکانی کار)(?: لە کرماشان)?$/u.test(text) ||
      locale === "ckb-iq" && text === "کلینیک") return clinic + "ckb-iq";
  // The travel section explains the limits of the preliminary photo review.
  const visit = "can-iraqi-patients-send-photos-before-travel-";
  const revision = "filler-botox-aesthetic-procedure-revision-";
  const expertise = "physician-researcher-academic-identity-";
  if (/^(?:online consultation|initial assessment|what to do before visiting iran)$/u.test(english)) return visit + "en";
  if (/^(?:ال)?استشارة (?:عبر الانترنت|اونلاین)$/u.test(text)) return visit + "ar-iq";
  if (text === "ڕاوێژی ئۆنلاین") return visit + "ckb-iq";
  if (/^(?:(?:botox|filler) )?(?:complications|side effects)$/u.test(text)) return revision + "en";
  if (/^(?:ال)?مضاعفات(?: البوتوکس| الفیلر)?$/u.test(text)) return revision + "ar-iq";
  if (/^ئاڵۆزییەکان(?:ی (?:بۆتۆکس|فیلەر))?$/u.test(text)) return revision + "ckb-iq";
  if (/^(?:how to choose|choosing) (?:a )?(?:doctor|physician)$/u.test(text)) return expertise + "en";
  if (text === "اختیار الطبیب") return expertise + "ar-iq";
  if (text === "هەڵبژاردنی پزیشک") return expertise + "ckb-iq";
  if (text === "الطبیب") return "who-is-dr-saeed-ghezelbash-ar-iq";
  if (text === "پزیشک") return "who-is-dr-saeed-ghezelbash-ckb-iq";
  if (text === "filler" && locale === "en") return "dermal-fillers-jawline-chin-full-face-balance-en";
  if (text === "physician") return "who-is-dr-saeed-ghezelbash-en";
}

function selectGuideSearchResults(engine, index, query, identity, language, target) {
  const localized = localizedGuideTarget(query.original, language);
  if (localized) {
    const match = index.find(record => record.id === localized);
    if (match) return [match];
  }
  // An exact translated profile question can itself contain the name.
  // A repeated Persian salutation must not make it an unknown office.
  if (query.addressedTitle) {
    const intro = index.find(row => row.id.startsWith("who-is-dr-saeed-ghezelbash-") && row.titleKey === query.addressedTitle);
    if (intro) return [intro];
  }
  const profile = guideIdentitySearchResult(index, query, identity, language, engine.normalize);
  if (profile) return [profile];
  // An unsupported location or a third-party clinic must not acquire our
  // contact or profile merely because it shares a word with a heading.
  const unverifiedOffice = !target && /(?:^| )(?:clinic|address|telephone|phone|contact|appointment|location|google maps|العیادة|عیادة|العنوان|الهاتف|هاتف|موعد|ناونیشان|ناونیشانی|تەلەفۆنی?|کلینیکی|دکتۆر)(?: |$)/u.test(query.original);
  if (unverifiedOffice && !query.entity && /(?:^| )(?:dr|الدکتور|دکتۆر) [^ ]+/u.test(query.original)
      && /(?:^| )(?:clinic|contact|appointment|عیادة|موعد|کلینیک|کلینیکی)(?: |$)/u.test(query.original)) return [];
  const excludedProfiles = !target && query.otherProfile && identity && Object.values(identity.profiles);
  const excludeLicense = imageRightsQuery(query.original) && query.intent !== "media-license-title";
  const hits = [];
  for (const record of index) {
    // Suppress only a conflicting profile, never clinical recommendations.
    if (excludedProfiles && excludedProfiles.includes(record.id)) continue;
    if (excludeLicense && record.id === "media-license-title") continue;
    if (unverifiedOffice && record.titleKey !== query.original && /^(?:dr-saeed-ghezelbash-aesthetic-clinic-|who-is-dr-saeed-ghezelbash-|clinic-access-|physician-researcher-academic-identity-|frequently-asked-questions-dr-saeed-ghezelbash-|aesthetic-physician-ratings-patient-satisfaction-|saeed-ghezelbash-clinic-contact-and-location$|saeed-ghezelbash$)/.test(record.id)) continue;
    const rank = engine.score(record, query);
    if (rank < 99 || target && record.answer === target) hits.push({...record, rank});
  }
  // A location/subject filter may mistake an authored title for an
  // unrelated practice lookup. Only recover an unambiguous complete title,
  // before any name or location was stripped. Never displace an intent.
  if (!hits.length && !target && (query.uncertain || query.practiceConflict)) {
    const exact = index.filter(row => row.titleKey === query.original);
    if (exact.length === 1) return exact;
  }
  // A complete indexed title is stronger than a generic service shortcut.
  // Restrict the exception to reviewed shortcuts. Preserve clinical warning,
  // specialty boundary, profile, permission and unrelated-party decisions.
  if (target && query.original.split(" ").length >= 4 &&
      /^(?:aesthetic-physician|filler|second-opinion|hyperhidrosis-botox-clinical-decision|filler-brand-authenticity-vs-clinical-suitability|filler-nodules-lumps-and-differential|filler-timing-dental-work-herpes-vaccination-infection|thread-type-selection-questions|cone-threads-vs-cog-threads|brow-thread-lift-natural-eye-position|hand-rejuvenation|aptos-vs-silhouette-diagnosis-before-brand|submental-fat-vs-skin-laxity-vs-retruded-chin|jalupro-vs-profhilo-selection)$/.test(query.intent)) {
    const exact = hits.filter(row => row.titleKey === query.original);
    if (exact.length === 1) target = exact[0].answer;
  }
  return hits.sort((a,b) => (b.answer===target)-(a.answer===target) || a.rank-b.rank || a.level-b.level || a.text.length-b.text.length).slice(0,16);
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
  version: 1, decodeGuideSearchRecords, createGuideSearch, detectGuideIntent, guideIdentitySearchResult, configureGuideSearch,
  selectGuideSearchResults, renderGuideSearchResults,
});
})();
