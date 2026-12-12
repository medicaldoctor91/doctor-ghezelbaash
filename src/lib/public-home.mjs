import {parseFragment, serializeOuter} from 'parse5';

const attr = (node, name) => node.attrs?.find(entry => entry.name === name)?.value;
const elements = node => node.childNodes.filter(child => child.tagName);
const escape = value => value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const link = (href, label) => `<a href="${escape(href)}">${escape(label)}</a>`;
function required(node, description) {
  if (!node) throw new Error('Missing homepage source: ' + description);
  return node;
}

function nextBlock(heading, tagName) {
  const siblings = elements(heading.parentNode);
  const block = siblings[siblings.indexOf(heading) + 1];
  return required(block?.tagName === tagName && block, attr(heading, 'id') + ' → ' + tagName);
}

// Use the authored section boundaries and the same owners as the focused pages.
// A reader without JavaScript can reach every topic, including secondary ones.
function directory(article, byId, routes) {
  const groups = new Map();
  for (const route of routes.resources) {
    if (route.path === '/') continue;
    let section = byId.get(route.htmlId);
    while (section && section.parentNode !== article) section = section.parentNode;
    const id = attr(required(section, route.path), 'id');
    if (!groups.has(id)) groups.set(id, []);
    groups.get(id).push(route);
  }
  return elements(article).map(section => {
    const group = groups.get(attr(section, 'id'));
    if (!group) return '';
    const main = group.find(route => route.htmlId === attr(section, 'id')) ?? group[0];
    const entry = route => {
      const language = attr(byId.get(route.htmlId), 'lang');
      return `<li${language ? ' lang="' + escape(language) + '" dir="auto"' : ''}>${link(route.path, route.title)}</li>`;
    };
    return group.length === 1 ? entry(main) :
      `<li><details><summary>${escape(main.title)}</summary><ul>${entry(main)}${group.filter(route => route !== main).map(entry).join('')}</ul></details></li>`;
  }).join('');
}

// A rating is an observation on a particular date, not a live score,
// a count of written reviews, or evidence of a clinical outcome.
function practiceRating(nodes, origin, url) {
  const date = '2026-10-03';
  const observation = (name, property) => {
    const row = nodes.get(origin + '/observation-clinic-google-maps-' + name + '-' + date);
    if (row?.observationDate?.['@value'] !== date || row.url !== url ||
        row.observationAbout?.['@id'] !== origin + '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah' ||
        row.measuredProperty !== 'https://schema.org/' + property || !Number.isFinite(row.value)) {
      throw new Error('Missing dated Google Maps observation for the practice');
    }
    return row;
  };
  const rating = observation('rating', 'ratingValue');
  const count = observation('rating-count', 'ratingCount');
  if (!(rating.value <= rating.maxValue) || !Number.isInteger(count.value)) throw Error('Invalid practice rating');
  const fa = value => value.toLocaleString('fa-IR');
  const score = fa(rating.value) + ' از ' + fa(rating.maxValue);
  const statement = `در ۳ اکتبر ۲۰۲۶، امتیاز مطب در Google Maps با ${fa(count.value)} رأی کاربران، ${score} بود.`;
  return `<p>${statement} <a id="google-maps-clinic-reputation-current" href="${escape(url)}" rel="external noopener"
    aria-label="مشاهدهٔ نظرهای مراجعان در Google Maps. ${statement}">مشاهدهٔ نظرهای مراجعان در Google Maps</a></p>`;
}

// Project selected, unmodified clinical passages from the compiled guide. All
// edits below are on a separate hero copy, never on the signed Reader source.
export function renderPublicHome({article, byId, routes, nodes, origin}) {
  const source = id => required(byId.get(id), id);
  const block = id => serializeOuter(source(id));
  const after = id => serializeOuter(nextBlock(source(id), 'p'));
  const table = number => serializeOuter(source('table-caption-0' + number).parentNode);
  const comparison = (id, label) => {
    const href = routes.htmlIdTargets[id];
    if (!href?.startsWith('/aesthetic-treatment-comparison#')) throw Error('Unknown comparison: ' + id);
    return `<div><h3>${link(href, label)}</h3>${after(id)}</div>`;
  };
  const childClass = (node, name) => required(elements(node).find(n => attr(n,'class')?.split(' ').includes(name)), name);
  const hero = parseFragment(serializeOuter(childClass(article, 'entity-hero'))).childNodes[0];
  hero.attrs.find(entry => entry.name === 'aria-describedby').value = 'hero-entity-summary';
  const trust = childClass(hero, 'hero-trust-strip');
  // The old review date applies to the guide, not to this new introduction.
  trust.childNodes = elements(trust).filter(n => attr(n, 'href') !== '/#medical-review-note');
  const portrait = childClass(hero, 'hero-figure');
  const media = childClass(portrait, 'hero-portrait-media');
  const map = childClass(media, 'hero-rating-seal');
  media.childNodes = media.childNodes.filter(n => n !== map);
  const disclosure = childClass(childClass(portrait, 'hero-figure-caption'), 'caption-disclosure');
  const credentials = childClass(disclosure, 'hero-physician-identity-details');
  credentials.childNodes = credentials.childNodes.filter(n => attr(n, 'id') !== 'medical-review-note');
  const primary = childClass(childClass(hero, 'hero-actions'), 'hero-action--primary');
  hero.childNodes = [
    childClass(hero, 'hero-title'),
    ...parseFragment(`<p class="hero-subtitle">در کلینیک زیبایی دکتر سعید قزلباش، معاینه و درمان را خود پزشک انجام می‌دهد. از هر جای ایران می‌توانید پیش از سفر برای مشاورهٔ اولیه و هماهنگی نوبت تماس بگیرید.</p>`).childNodes,
    trust, childClass(hero, 'hero-search-launch'),
    ...parseFragment(`<div class="hero-actions"><a class="hero-action hero-action--primary" href="${escape(attr(primary,'href'))}">تماس برای نوبت</a>
      <a class="hero-action" href="#home-visit">راهنمای سفر و نشانی</a></div>`).childNodes,
    portrait, childClass(hero, 'hero-identity'),
  ];
  const office = source('saeed-ghezelbash-clinic-contact-and-location');
  const address = required(elements(office.parentNode).find(n => n.tagName === 'address'), 'practice address');
  const history = parseFragment(serializeOuter(required(elements(office.parentNode).find(n => n.tagName === 'details'), 'patient origins'))).childNodes[0];
  history.attrs.push({name:'id', value:'dr-saeed-ghezelbash-aesthetic-clinic-kermanshah'});
  const authored = elements(article).filter(n => n.tagName === 'p');
  if (authored.length !== 4) throw Error('Review the introductory passages before changing the public selection');
  const [photo, goals, technique, contact] = authored.map(node => serializeOuter(node));

  return `<article class="medical-guide medical-guide--entity-home public-home" data-public-home aria-labelledby="saeed-ghezelbash" lang="fa-IR" dir="rtl">
    <nav class="home-sections" aria-label="در این صفحه">
      <a href="#home-care">خدمات و راهنماها</a><a href="#home-compare">مقایسهٔ روش‌ها</a>
      <a href="#home-evidence">سوابق پزشک</a><a href="#home-visit">مراجعه و تماس</a>
    </nav>
    ${serializeOuter(hero)}
    <section id="home-care" class="home-care" aria-labelledby="home-care-title">
      <h2 id="home-care-title">برای چه موضوعی به پزشک مراجعه می‌کنید؟</h2>
      <div class="home-topics">
        <div><h3><a href="/botox">خطوط صورت و بوتاکس</a></h3>
          <a href="/botox-pre-injection-clinical-assessment">معاینه پیش از تزریق</a> · <a href="/therapeutic-botox-indications">کاربردهای درمانی</a></div>
        <div><h3><a href="/filler">حجم و تناسب صورت</a></h3>
          <a href="/facial-filler-by-anatomic-area-and-cause">فیلر بر اساس ناحیه</a> · <a href="/chin-jawline-and-facial-contouring">چانه و خط فک</a></div>
        <div><h3><a href="/acne-pigmentation-and-scars">جوش، لک و جای جوش</a></h3>
          <a href="/active-acne">آکنهٔ فعال</a> · <a href="/skin-pigmentation">لک پوست</a> · <a href="/subcision-for-tethered-acne-scars">سابسیژن</a></div>
        <div><h3><a href="/skin-rejuvenation">کیفیت و افتادگی پوست</a></h3>
          <a href="/jalupro-and-profhilo">جالپرو و پروفایلو</a> · <a href="/thread-lift">لیفت با نخ</a></div>
        <div><h3><a href="/hair-loss">ریزش مو</a></h3>
          <a href="/hair-loss-diagnostic-assessment-before-prp-and-mesotherapy">بررسی علت ریزش</a> · <a href="/prp-for-skin-and-hair">پی‌آرپی پوست و مو</a></div>
        <div><h3><a href="/complications-aftercare-and-follow-up">پیگیری و نظر دوم</a></h3>
          <a href="/general-follow-up-and-aftercare">مراقبت بعد از درمان</a> · <a href="/aesthetic-treatment-failure-from-diagnostic-error">بررسی نتیجهٔ قبلی</a></div>
      </div>
      <p>هنوز دربارهٔ درمان تصمیم نگرفته‌اید؟ دو سؤال را با پزشک مطرح کنید. چه چیزی باعث این تغییر شده و اگر اقدامی نکنید چه اتفاقی می‌افتد؟</p>
      <div class="home-videos"><a href="/diagnosis-before-aesthetic-treatment-selection">تشخیص علت</a>
        <a href="/aesthetic-treatment-candidacy">مناسب بودن درمان</a>
        <a href="/choosing-an-aesthetic-doctor-in-kermanshah-and-iran">انتخاب پزشک زیبایی در ایران</a></div>
      <nav data-guide-mode-controls aria-label="مطالعهٔ راهنما">
        <a data-guide-expand href="#aesthetic-medicine-table-of-contents">مطالعهٔ راهنمای کامل</a>
        <a data-guide-return hidden href="/">بازگشت به صفحهٔ اصلی</a>
        <a href="#aesthetic-medicine-table-of-contents">فهرست موضوع‌ها</a>
        <p data-guide-expand-status role="status" aria-live="polite"></p>
      </nav>
    </section>
    <section id="home-compare" class="home-compare" aria-labelledby="home-compare-title">
      <h2 id="home-compare-title">تفاوت روش‌های زیبایی چیست؟</h2>
      ${comparison('filler-vs-botox-for-static-and-dynamic-lines','برای خطوط صورت، بوتاکس چه تفاوتی با فیلر دارد؟')}
      ${comparison('filler-vs-thread-lift-detailed-comparison','کاهش حجم یا افتادگی، فیلر یا نخ؟')}
      ${comparison('filler-vs-energy-devices-detailed-comparison','هایفو، آر‌اف و لیزر چه فرقی با فیلر دارند؟')}
      <a href="/aesthetic-treatment-comparison">ادامهٔ مقایسه‌ها و محدودیت هر روش</a>
      <details><summary>جدول علت‌های احتمالی تغییرات صورت</summary>${table(1)}</details>
    </section>
    <section id="home-visit" class="home-visit" aria-labelledby="home-visit-title">
      <h2 id="home-visit-title">نوبت و مراجعه از شهرهای دیگر ایران</h2>
      <p>محل معاینه و درمان حضوری، <a href="/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah">مطب شخصی دکتر قزلباش در کرمانشاه</a> است. پیش از خرید بلیت، بپرسید آیا جلسهٔ اول فقط برای معاینه است و چه زمانی باید برای پیگیری برگردید.</p>
      ${serializeOuter(address)}
      ${after('saeed-ghezelbash-clinic-contact-and-location')}
      ${serializeOuter(nextBlock(address,'p'))}
      <a href="/saeed-ghezelbash-clinic-contact-and-location">اطلاعات کامل تماس و مسیریابی</a>
      <h3>پیش از سفر چه چیزهایی آماده کنیم؟</h3>
      ${after('out-of-town-aesthetic-patients-iran')}
      <a href="/out-of-town-aesthetic-patients-iran">برنامه‌ریزی سفر و پیگیری پس از بازگشت</a>
      <details><summary>برنامهٔ مراجعه برای درمان اولیه، نظر دوم و پیگیری</summary>${table(6)}${contact}</details>
      <details><summary>نام رسمی، مالکیت و مسئولیت خدمات مطب</summary>${block('dr-saeed-ghezelbash-aesthetic-clinic-facts')}</details>
      ${serializeOuter(history)}
    </section>
    <div id="home-evidence">${serializeOuter(childClass(article, 'entity-home-evidence'))}
      ${practiceRating(nodes, origin, attr(map,'href'))}
      <p id="medical-review-note">راهنماهای پزشکی برای آشنایی با روش‌ها و آماده شدن برای مشاوره‌اند. برای انتخاب درمان به ارزیابی فردی پزشک نیاز دارید. پیش از تصمیم‌گیری، <a href="/general-aesthetic-treatment-risks-and-setting-boundaries">خطرها و محدودیت‌های درمان</a> را با پزشک مرور کنید.</p>
    </div>
    ${block('physician-biography')}
    <section aria-labelledby="home-decision">
      <h2 id="home-decision">از معاینه تا انتخاب درمان</h2>
      <p>دکتر قزلباش در <a href="/saeed-ghezelbash-diagnostic-philosophy">شرح شیوهٔ معاینه</a> توضیح می‌دهد که چرا دربارهٔ حرکت صورت، انتظار از درمان و تجربه‌های قبلی سؤال می‌کند.</p>
      <div class="home-videos"><a href="/video-saeed-ghezelbash-subcision-technique">آموزش سابسیژن</a>
        <a href="/video-saeed-ghezelbash-thread-lift-workshop">کارگاه لیفت نخ</a>
        <a href="/video-saeed-ghezelbash-jalupro-vs-profhilo">مقایسهٔ جالپرو و پروفایلو</a></div>
      ${block('image-saeed-ghezelbash-clinical-office-master')}
      <details><summary>از زبان دکتر قزلباش، چرا عکس به‌تنهایی کافی نیست؟</summary>
        ${block('hero-clinical-principle')}${photo}${goals}${technique}${table(3)}
      </details>
      <details><summary>چطور پزشک زیبایی را انتخاب کنیم؟</summary>${table(2)}
        <a href="/choosing-an-aesthetic-doctor-in-kermanshah-and-iran">معیارهای انتخاب پزشک در ایران</a></details>
      <details><summary>اگر از نتیجه راضی نیستیم، چه مواردی بررسی می‌شود؟</summary>${table(4)}${table(5)}</details>
    </section>
    <nav class="home-directory" aria-labelledby="home-directory-title" id="aesthetic-medicine-table-of-contents">
      <h2 id="home-directory-title">فهرست راهنماهای پزشکی و ویدیوها</h2>
      <ul>${directory(article, byId, routes)}</ul>
    </nav>
  </article>`;
}
