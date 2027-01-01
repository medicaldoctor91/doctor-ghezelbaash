// SRI-pinned search loads on demand, parallel with its data.
const GUIDE_SEARCH_ENGINE = {"src": "/assets/guide-search-engine.89f745c2b9e8.js", "integrity": "sha384-7X2hS43XeKLWVxJr3DCnUbQbdaG2Z7cpnjoGpJhJawwfedRcMf3eIKDAXGGnsy0X"};
const hasGuideQuery = value => String(value ?? "").normalize("NFKC").replace(/[ـ]|[^\p{L}\p{N}]/gu, "").length >= 2;
let guideSearchRuntime, guideSearchRuntimePromise, guideSearchAttempt = 0;
function loadGuideSearchEngine() {
  if (guideSearchRuntime) return Promise.resolve(guideSearchRuntime);
  if (guideSearchRuntimePromise) return guideSearchRuntimePromise;
  guideSearchRuntimePromise = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    const attempt = guideSearchAttempt++;
    // A removed timed-out script can still own a pending browser request.
    script.src = GUIDE_SEARCH_ENGINE.src + (attempt ? "?retry=" + attempt : "");
    script.integrity = GUIDE_SEARCH_ENGINE.integrity;
    script.crossOrigin = "anonymous";
    script.async = true;
    let settled = false;
    const finish = (error) => {
      if (settled) return;
      settled = true; clearTimeout(timer); script.remove();
      if (error) { reject(error); return; }
      const api = globalThis.guideSearchEngine;
      if (api?.version !== 1) {
        reject(new Error("Search engine unavailable")); return;
      }
      guideSearchRuntime = api; resolve(api);
    };
    const timer = setTimeout(() => finish(new Error("Search engine timeout")), 15000);
    script.onload = () => finish();
    script.onerror = () => finish(new Error("Search engine unavailable"));
    document.head.append(script);
  }).catch(error => { guideSearchRuntimePromise = undefined; throw error; });
  return guideSearchRuntimePromise;
}

// Schema 2 anchor decoding stays independent of the lazy ranking engine.
// Wire contract: tools/search_projection.py.
function decodeGuideSearchManifest(data, signature, origin) {
  const invalid = () => { throw new Error("Search source changed"); };
  if (!data || data.schemaVersion !== 2 || data.sourceSignature !== signature ||
      !Array.isArray(data.anchorGroups) || !data.anchorGroups.length ||
      !Array.isArray(data.records) || !data.records.length) invalid();
  const anchors = Object.create(null), references = [], routes = new Set();
  for (const group of data.anchorGroups) {
    if (!Array.isArray(group) || group.length !== 2 || typeof group[0] !== "string" ||
        !/^\/[A-Za-z0-9._~/-]*$/.test(group[0]) || group[0].startsWith("//") || routes.has(group[0]) ||
        !Array.isArray(group[1]) || !group[1].length) invalid();
    const url = new URL(group[0], origin);
    if (url.origin !== origin || url.pathname !== group[0] || url.search || url.hash) invalid();
    routes.add(group[0]);
    for (const entry of group[1]) {
      const bare = Array.isArray(entry), id = bare ? entry[0] : entry;
      if (bare && entry.length !== 1 || typeof id !== "string" ||
          !/^[A-Za-z0-9][A-Za-z0-9_.:-]*$/.test(id) || Object.hasOwn(anchors, id)) invalid();
      const href = group[0] + (bare ? "" : "#" + id);
      anchors[id] = href; references.push({id, href});
    }
  }
  return {...data, anchors, references};
}

// Only compact widgets inherit these defaults. Full widgets and localized
// overrides remain self-contained. Keep this table in sync with the full guide.
const GUIDE_WIDGET = {
  "routes": ["acne-pigmentation-and-scars","acne-scar-resurfacing-microneedling-fractional-laser-and-peeling","acne-scars","active-acne","aesthetic-clinical-decision-pathway","aesthetic-terminology-and-treatment-errors","aesthetic-treatment-candidacy","aesthetic-treatment-comparison","aesthetic-treatment-failure-from-diagnostic-error","aesthetic-treatment-selection","blepharoplasty-for-excess-eyelid-skin-and-fat","body-filler","botox","botox-complications-longevity-and-aftercare","botox-contraindications-and-precautions","botox-for-jaw-neck-body-and-hyperhidrosis","botox-mechanism-indications-and-limitations","botox-pre-injection-clinical-assessment","buccal-fat-removal-facial-fullness-assessment","central-lip-lift-for-long-upper-lip","chin-jawline-and-facial-contouring","choosing-an-aesthetic-doctor-in-kermanshah-and-iran","collagen-stimulation-sculptra-and-liquid-thread","complications-aftercare-and-follow-up","diagnosis-before-aesthetic-treatment-selection","dr-saeed-ghezelbash-aesthetic-clinic-kermanshah","facial-aging-differential-diagnosis","facial-filler-by-anatomic-area-and-cause","filler","filler-complications-correction-and-aftercare","filler-material-selection-and-tissue-behavior","filler-treatment-exclusion-criteria","filler-volume-shadow-and-proportion-assessment","general-aesthetic-treatment-risks-and-setting-boundaries","general-follow-up-and-aftercare","hair-loss","hair-loss-diagnostic-assessment-before-prp-and-mesotherapy","hand-rejuvenation","historical-patient-origin-summary","hyaluronidase-filler-dissolution-limitations","jalupro-and-profhilo","lower-face-proportion-and-contouring","mesobotox-and-borderline-treatments","out-of-town-aesthetic-patients-iran","perioral-and-lip-botox","prp-for-skin-and-hair","saeed-ghezelbash-clinic-contact-and-location","saeed-ghezelbash-diagnostic-philosophy","saeed-ghezelbash-research-education-and-clinical-decisions","skin-pigmentation","skin-rejuvenation","skin-treatment-and-fat-grafting-aftercare","subcision-for-tethered-acne-scars","submental-fat-and-neck-contour","submental-liposuction-for-fat-dominant-fullness","therapeutic-botox-indications","thread-lift","thread-lift-by-anatomic-area","thread-lift-complications-preparation-and-aftercare","thread-lift-contraindications","thread-lift-pre-treatment-assessment","thread-lift-vs-surgery-hifu-and-radiofrequency","thread-types-and-selection","upper-face-botox","video-saeed-ghezelbash-jalupro-vs-profhilo","video-saeed-ghezelbash-kurdish-patient-review","video-saeed-ghezelbash-subcision-technique","video-saeed-ghezelbash-thread-lift-workshop"],
  "anchors": {"/":"/#main-content","/aesthetic-guide-ar-iq":"/#iraqi-arabic-facial-aesthetic-doctor-section","/aesthetic-guide-ckb-iq":"/#sorani-kurdish-facial-aesthetic-doctor-section","/aesthetic-guide-en":"/#english-facial-aesthetic-doctor-section"},
  "entityAliases": "Mohammad Saeed Ghezelbash|Dr. Mohammad Saeed Ghezelbash|Saeed Ghezelbash|Dr. Saeed Ghezelbash|محمد‌سعید قزلباش|دکتر محمد‌سعید قزلباش|محمدسعید قزلباش|دکتر محمدسعید قزلباش|محمد سعید قزلباش|دکتر محمد سعید قزلباش|سعید قزلباش|دکتر سعید قزلباش|Saeed Ghezelbaash|Dr. Saeed Ghezelbaash|Dr Saeed Ghezelbash|MohammadSaeed Ghezelbash|Mohamadsaeed Ghezelbash|Mohammad Saeed Ghezelbaash|Dr. Mohammad Saeed Ghezelbaash|Mohammadssaeed Ghezelbash|Mohammadssaeed Ghezelbaash|Mohammad Saeed Ghazlbash|Dr. Mohammad Saeed Ghazlbash|Doctor Ghezelbaash|Ghezelbash MS|الدكتور سعيد قزلباش|د. سعيد قزلباش|دکتۆر سەعید قزلباش|سەعید قزلباش",
  "intentTargets": {"botox":"https://www.ghezelbaash.ir/botox#botox-doctor-selection-criteria-kermanshah","filler":"https://www.ghezelbaash.ir/filler#filler-doctor-selection-criteria-kermanshah","aesthetic-physician":"https://www.ghezelbaash.ir/choosing-an-aesthetic-doctor-in-kermanshah-and-iran","migraine-botox":"https://www.ghezelbaash.ir/therapeutic-botox-indications#therapeutic-botox-specialty-boundaries","revision":"https://www.ghezelbaash.ir/aesthetic-treatment-failure-from-diagnostic-error#revision-decision-wait-correct-dissolve-refer","second-opinion":"https://www.ghezelbaash.ir/aesthetic-treatment-failure-from-diagnostic-error#revision-intake-information","complex-correction":"https://www.ghezelbaash.ir/aesthetic-treatment-failure-from-diagnostic-error#why-aesthetic-treatment-fails-despite-correct-technique"},
  "intentHeadings": {"botox":"botox-doctor-selection-criteria-kermanshah","filler":"filler-doctor-selection-criteria-kermanshah","aesthetic-physician":"choosing-an-aesthetic-doctor-in-kermanshah-and-iran","migraine-botox":"therapeutic-botox-specialty-boundaries","revision":"revision-decision-wait-correct-dissolve-refer","second-opinion":"revision-intake-information","complex-correction":"why-aesthetic-treatment-fails-despite-correct-technique"},
  "copy": {"ariaLabel":"جست‌وجوی درون راهنمای پزشکی زیبایی","inputAriaLabel":"جست‌وجو در راهنمای پزشکی زیبایی","placeholder":"بوتاکس، فیلر، عوارض یا انتخاب پزشک…","initialStatus":"عنوان‌ها و موضوع‌های همین راهنما جست‌وجو می‌شوند.","resultsAriaLabel":"نتایج جست‌وجوی همین صفحه","minimumQuery":"برای جست‌وجوی دقیق‌تر دست‌کم دو حرف وارد کنید.","empty":"نتیجه‌ای پیدا نشد؛ عبارت کوتاه‌تر یا اصطلاح نزدیک‌تری را امتحان کنید.","cleared":"جست‌وجو پاک شد.","resultCount":"{count} نتیجه مرتبط پیدا شد.","noResultsStatus":"نتیجه‌ای پیدا نشد.","stopWords":["از","با","به","برای","در","روی","و","یا","چه","چطور","چگونه","آیا","بهترین","دکتر","پزشک","متخصص","کلینیک","خوب","کرمانشاه","کرماشان","ایران"],"synonyms":{"بوتاکس":"بوتولینوم","بوتولینوم":"بوتاکس","فیلر":"ژل","ژل":"فیلر","پتوز":"افتادگی","افتادگی":"پتوز","اصلاح":"ترمیم","ترمیم":"اصلاح"}}
};
function hydrateGuideWidget(widget) {
  if (!widget?.hasAttribute("data-guide-shared")) return;
  const data = widget.dataset;
  if (data.contentRouteMap === undefined) {
    const routes = {...GUIDE_WIDGET.anchors};
    for (const slug of GUIDE_WIDGET.routes) routes["/" + slug] = "/#" + slug;
    data.contentRouteMap = JSON.stringify(routes);
  }
  data.entityAliases ??= GUIDE_WIDGET.entityAliases;
  for (const key of ["intentTargets", "intentHeadings", "copy"]) {
    if (data[key] === undefined) data[key] = JSON.stringify(GUIDE_WIDGET[key]);
  }
  widget.removeAttribute("data-guide-shared");
}

// The Reader keeps the footer. Rebuild only the two known links from local constants.
const GUIDE_OFFICE_NAME = "footer.site-footer > address > strong";
const clinicPath = "/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah";
const biographyPath = "/saeed-ghezelbash-research-education-and-clinical-decisions";
const clinicLabel = "کلینیک زیبایی";
const physicianLabel = "دکتر سعید قزلباش";
const fullLabel = clinicLabel + " " + physicianLabel;
function readGuideOfficeLink(doc) {
  const name = doc.querySelector(GUIDE_OFFICE_NAME);
  if (!name || name.textContent !== fullLabel ||
      name.closest?.('[hidden],[inert],[aria-hidden="true"],[style]')) return null;
  const nodes = [...name.childNodes];
  const anchor = (n, to, label) => n?.nodeName === "A" && n.attributes.length === 1 &&
    n.getAttribute("href") === to && n.childNodes.length === 1 &&
    n.childNodes[0].nodeType === 3 && n.textContent === label;
  if (nodes.length === 1 && anchor(nodes[0], clinicPath, fullLabel)) return "office";
  if (nodes.length === 2 && nodes[0].nodeType === 3 && nodes[0].data === clinicLabel + " " &&
      anchor(nodes[1], biographyPath, physicianLabel)) return "bio";
  if (nodes.length === 3 && anchor(nodes[0], clinicPath, clinicLabel) &&
      nodes[1].nodeType === 3 && nodes[1].data === " " &&
      anchor(nodes[2], biographyPath, physicianLabel)) return "both";
  return null;
}
function syncGuideOfficeLink(mode) {
  const name = document.querySelector(GUIDE_OFFICE_NAME);
  if (!name || name.textContent !== fullLabel) return;
  if (mode === readGuideOfficeLink(document) && (mode || !name.childElementCount)) return;
  const link = (href, label) => {
    const a = document.createElement("a");
    a.setAttribute("href", href);
    a.textContent = label;
    return a;
  };
  if (mode === "office") name.replaceChildren(link(clinicPath, fullLabel));
  else if (mode === "bio") name.replaceChildren(clinicLabel + " ", link(biographyPath, physicianLabel));
  else if (mode === "both") name.replaceChildren(link(clinicPath, clinicLabel), " ", link(biographyPath, physicianLabel));
  else name.textContent = fullLabel;
}

const waitForReaderLayout = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
(()=>{const e=document,t=new Map,r=location.origin;const n=e=>e.replace(/\/$/,"")||"/";const o=()=>e.documentElement.dataset.routeView==="focused";const a=()=>e.querySelector("main article.medical-guide");let i,s,c,l,d,u=0,f;let p=Boolean(a()),h="idle",m="focused";let g=n(location.pathname);window.guideReaderState=()=>({documentReady:p,fullSourceStatus:h,readerMode:m,committedPath:g});const y=()=>{const t=e.querySelector("[data-guide-reader]")||a();if(!t||!e.elementFromPoint)return null;let r;for(const n of[Math.min(240,window.innerHeight*.25),Math.min(80,window.innerHeight*.1),24]){for(const o of[.5,.35,.65]){const a=window.innerWidth*o,i=e.elementFromPoint(a,n);if(!i||!t.contains(i)||i.closest("[data-route-context],#guide-search"))continue;const s=e.caretRangeFromPoint?.(a,n)?.startContainer;const c=s?.nodeType===3?s.parentElement:null;const l=c&&t.contains(c)?c:i;if(l&&t.contains(l)){
r=l;break}}if(r)break}if(!r)return null;let n=r.closest("[id]");if(!n||!t.contains(n)||!n.matches("h1,h2,h3,h4,h5,h6,p,li,figcaption,video,table,td,th,div.answer-projection")){const e=t.querySelectorAll("h1[id],h2[id],h3[id],h4[id],h5[id],h6[id]");n=[...e].reverse().find(e=>!e.closest("[data-route-context]")&&(e.contains(r)||Boolean(e.compareDocumentPosition(r)&4)))}if(!n||!t.contains(n)||n.closest("[data-route-context],#guide-search"))return null;const o=n.getBoundingClientRect().top;return Number.isFinite(o)?{id:n.id,top:o}:null};let w=true,v=0,S,b=-Infinity,E=0;const A=new Map;const L=()=>{const t=window.history.state?.__completeGuideScroll;const r={x:window.scrollX,y:window.scrollY,mode:m,focus:e.activeElement?.id||null,entry:typeof t?.entry==="string"?t.entry:`${performance.timeOrigin}-${++E}`};const n=y();if(n)r.anchor=n;A.set(r.entry,r);if(A.size>100)A.delete(A.keys().next().value);return r}
;window.readGuideScrollState=()=>{const e=window.history.state?.__completeGuideScroll;return A.get(e?.entry)||e};window.saveGuideScrollState=()=>{if(!p||!a()||n(location.pathname)!==g)return;const e=window.history.state;const t=L(),r=t.anchor;const o=e?.__completeGuideScroll;if(o?.entry===t.entry&&o?.x===t.x&&o?.y===t.y&&o?.mode===t.mode&&o?.focus===t.focus&&o?.anchor?.id===r?.id&&o?.anchor?.top===r?.top)return;try{window.history.replaceState({...e&&typeof e==="object"?e:{},__completeGuideScroll:t,__completeGuideMode:m},"");b=performance.now()}catch{}};const k=()=>{clearTimeout(S);if(w)return;const e=v;S=setTimeout(()=>{requestAnimationFrame(()=>requestAnimationFrame(()=>{if(w||e!==v||!a()||n(location.pathname)!==g)return;L();const t=500-(performance.now()-b);if(t<=0)window.saveGuideScrollState();else S=setTimeout(()=>{if(!w&&e===v)window.saveGuideScrollState()},t)}))},120)}
;window.pauseGuideScrollState=()=>{clearTimeout(S);w=true;return++v};window.resumeGuideScrollState=e=>{if(e!==v)return;w=false;window.saveGuideScrollState()};window.addEventListener("scroll",k,{passive:true});window.addEventListener("popstate",window.pauseGuideScrollState);window.addEventListener("pagehide",()=>{if(!w)window.saveGuideScrollState()});const q=()=>globalThis.scheduler?.yield?scheduler.yield():new Promise(e=>setTimeout(e,0));const x=async(e,{json:t=false,fingerprint:n,priority:o="auto",signal:a}={})=>{const i=new AbortController;const s=()=>i.abort();if(a?.aborted)i.abort();else a?.addEventListener("abort",s,{once:true});const c=setTimeout(()=>i.abort(),15e3);try{const a=await fetch(e,{credentials:"same-origin",headers:{Accept:t?"application/json":"text/html"},priority:o,signal:i.signal})
;if(!a.ok||a.status===206||a.headers.has("Content-Range"))throw new Error("Page unavailable");if(a.url&&new URL(a.url).origin!==r)throw new Error("Unexpected resource origin");if(n){const e=await a.arrayBuffer();const t=await globalThis.crypto.subtle.digest("SHA-256",e);const r=Array.from(new Uint8Array(t,0,6),e=>e.toString(16).padStart(2,"0")).join("");if(i.signal.aborted||r!==n)throw new Error("Guide resource hash mismatch");return JSON.parse((new TextDecoder).decode(e))}return t?await a.json():await a.text()}finally{clearTimeout(c);a?.removeEventListener("abort",s)}};const G=(e,t)=>x(e,{signal:t});const C=(e,t)=>{if(typeof e!=="string")return null;const r=/^[/]assets[/](guide|guide-meta)[.]([a-f0-9]{12})[.]json$/.exec(e);return r?.[1]===t?r[2]:null};const P=(e,t,r={})=>{const n=C(e,t);if(!n)throw new Error("Guide resource unavailable");return x(e,{...r,json:true,fingerprint:n})}
;const I=e=>e==null?[]:Array.isArray(e)?e:[e];const N=(e,t)=>{const r=e?.["@id"]??e;if(typeof r!=="string")return null;try{return new URL(r,t).href}catch{return null}};const R=e=>String(e).replace(/^(?:https?:\/\/schema\.org\/|schema:)/,"");const B=(e,t,r)=>{const n=(e,t)=>{if(!e||typeof e!=="object")return;if(Array.isArray(e)){for(const r of e)n(r,t);return}if(e["@context"]!=null)for(const r of I(e["@context"])){if(r&&typeof r==="object"&&"@base"in r)t=N(r["@base"],t)??undefined}r(e,t);for(const r in e){if(r!=="@context"&&r!=="@value"&&typeof e[r]==="object")n(e[r],t)}};for(const r of e){if(!r?.["@context"])return false;n(r,t)}return true};const T=(e,t)=>{const r=t+"#saeed-ghezelbash",n=new Map;let o=false;if(!B(e,t,(e,a)=>{if(!e["@type"]&&!e.url&&!e.mainEntity)return;const i=I(e["@type"]).map(R);const s=e["@id"]!=null?N(e,a):null;if(s===r&&(i.includes("Person")||i.includes("IndividualPhysician")))o=true
;if(i.includes("ProfilePage")||e.url||e.mainEntity){const r=s??Symbol();const o=n.get(r)??{profile:false,home:false,subjects:[]};if(i.includes("ProfilePage"))o.profile=true;if(I(e.url??e["@id"]).some(e=>N(e?.["@value"]??e,a)===t))o.home=true;for(const t of I(e.mainEntity))o.subjects.push(N(t,a));n.set(r,o)}}))return false;let a=false;for(const e of n.values()){if(!e.profile||!e.home)continue;if(!e.subjects.length||!e.subjects.every(e=>e===r))return false;a=true}return a&&o};const M=(e,t,r)=>{const n=N(t.getAttribute("itemid"),r);if(!n||!e.length)return false;const o=[],a=new Set,i=new Map;for(const t of e){if(t.hasAttribute("src")||t.id&&a.has(t.id))return false;if(t.id)a.add(t.id);o.push(...[].concat(JSON.parse(t.textContent)))}const s=["mainEntity","author","reviewedBy","publisher"];const c=Object.fromEntries([...s,"url"].map(e=>[e,new Set]));if(!B(o,r,(e,t)=>{if(e["@id"]==null||!e["@type"]&&Object.keys(e).length===1)return;const r=N(e["@id"],t)
;if(!r)return;if(e["@type"]){if(!i.has(r))i.set(r,new Set);for(const t of I(e["@type"]))i.get(r).add(R(t))}if(r!==n)return;for(const r of Object.keys(c))for(const n of I(e[r]))c[r].add(N(n?.["@value"]??n,t))}))return false;if(!c.url.size&&n===r)c.url.add(n);if(c.url.size!==1||!c.url.has(r))return false;const l=i.get(n);if(!l||![...l].some(e=>e.endsWith("Page")))return false;const d=_+"/#saeed-ghezelbash";const u=i.get(d);const f=l.has("MedicalWebPage");if(f||c.author.size||c.reviewedBy.size){if(!u?.has("Person")&&!u?.has("IndividualPhysician"))return false;if((f||c.author.size)&&!c.author.has(d))return false;if((f||c.reviewedBy.size)&&!c.reviewedBy.has(d))return false}if((f||l.has("ProfilePage"))&&!c.mainEntity.size)return false;for(const e of s){const n=new Set;for(const o of t.querySelectorAll('[itemprop~="'+e+'"]')){if(o.parentElement.closest("[itemscope]")!==t)continue
;const a=N(o.getAttribute("itemid"),r);if(!a||!i.has(a))return false;if(e==="mainEntity"&&!o.getAttribute("itemtype")?.split(/\s+/).some(e=>i.get(a).has(R(e))))return false;n.add(a)}const o=c[e];if(!n.size&&e!=="mainEntity")continue;if(n.size!==o.size||[...n].some(e=>!o.has(e)))return false}return true};const O=e=>[...e.querySelectorAll('script[type="application/json"]')].filter(t=>{if(t.id==="canonical-entity-graph")return true;if(!t.textContent.includes('"@graph"'))return false;try{const n=JSON.parse(t.textContent);const o=e.head.querySelector('link[rel="canonical"]');const a=new URL(o?.getAttribute("href")||location.href,r).origin+"/";return n?.["@graph"]&&T([n],a)}catch{return false}});const j=(e,t)=>{if(t&&t.type!=="application/json")return false;const r=new Set,n=[];for(const o of t?[...e,t]:e){if(o.hasAttribute("src")||o.id&&r.has(o.id))return false;if(o.id)r.add(o.id)
;const e=JSON.parse(o.textContent);if(o===t){if(!e?.["@graph"]||!T([e],_+"/"))return false}else n.push(...[].concat(e))}return T(n,_+"/")};
// Keep cached picture elements inert until a Reader view mounts them.
const articleCache=e.createElement("template").content.ownerDocument;
const U=(t,r=false)=>{hydrateGuideWidget(t.getElementById("guide-search"));const n=t.querySelector("article.medical-guide");
if(n?.classList?.contains("medical-guide--entity-home")){
 for(const block of n.querySelectorAll(".content-section>div"))block.classList.add("render-chunk");
 for(const answer of n.querySelectorAll('[id^="answer-"]'))answer.classList.add("answer-projection");
}
for(const e of t.querySelectorAll('main article > script[type="application/ld+json"],main article script[type="application/ld+json"][data-page-answers]'))t.head.append(e);const o=t.getElementById("guide-reader-scope");const a=t=>t&&e.importNode(t,true);const i=[...t.querySelectorAll('script[type="application/ld+json"]')].map(a);return{title:t.title,prefix:t.documentElement.getAttribute("prefix"),lang:t.documentElement.getAttribute("lang"),dir:t.documentElement.getAttribute("dir"),article:n&&(r?articleCache.adoptNode(n):articleCache.importNode(n,true)),sourceSignature:t.head.querySelector('meta[name="guide-source-signature"]')?.getAttribute("content"),scope:o?JSON.parse(o.textContent):null,
sourceMarker:a(t.head.querySelector('meta[name="guide-source-signature"]')),searchMarker:a(t.head.querySelector('meta[name="guide-search-resource"]')),scopeScript:a(o),metas:[...t.head.querySelectorAll('meta[name="description"],meta[name="author"],meta[property^="og:"],meta[property^="profile:"],meta[property^="article:"],meta[name^="twitter:"]')].map(a),canonical:a(t.head.querySelector('link[rel="canonical"]')),alternates:[...t.head.querySelectorAll('link[rel="alternate"][hreflang]')].map(a),identityLinks:[...t.head.querySelectorAll('link[rel="about"],link[rel="me"]')].map(a),scripts:i,canonicalGraphScript:a(O(t)[0]),searchUi:a(t.getElementById("guide-search")),officeLink:readGuideOfficeLink(t),quickActionsUi:a(t.querySelector(".quick-actions"))}};const D=a();D?.setAttribute("data-guide-primary","");if(D)for(const t of["lang","dir"]){const r=D.getAttribute(t)||e.documentElement.getAttribute(t);if(r)D.setAttribute(t,r)}const F=U(e)
;const _=new URL(F.canonical?.getAttribute("href")||location.href,r).origin;const z=(e,t,r=false)=>{const o=e.head.querySelector('link[rel="canonical"]');const a=e.querySelector("article.medical-guide");if(!o||!a||e.head.querySelectorAll('link[rel="canonical"]').length!==1)return false;for(const t of[e.getElementById("guide-search"),e.querySelector(".quick-actions")]){if(!t||a.contains(t)||!(a.compareDocumentPosition(t)&Node.DOCUMENT_POSITION_FOLLOWING))return false}try{const i=new URL(o.getAttribute("href"),_);const s=e.head.querySelector('meta[name="guide-source-signature"]')?.content;const c=e.getElementById("guide-reader-scope");const l=c&&JSON.parse(c.textContent);const d=e=>e&&Array.isArray(e.path)&&e.path.length<=64&&e.path.every(e=>Number.isInteger(e)&&e>=0)&&Number.isInteger(e.offset)&&e.offset>=0;const u=[...e.querySelectorAll('script[type="application/ld+json"]')]
;if(i.origin!==_||n(i.pathname)!==t||i.search||i.hash||s!==F.sourceSignature)return false;if(t==="/"){const t=O(e);if(r)return!t.length&&!u.length;return t.length<=1&&j(u,t[0])}return M(u,a,i.href)&&l?.schemaVersion===1&&l.sourceSignature===s&&d(l.insertion)&&Array.isArray(l.ranges)&&l.ranges.length>0&&l.ranges.every(e=>d(e.start)&&d(e.end))}catch{return false}};t.set(n(location.pathname),F);if(!o()&&D){s=F;i=s.article;h="ready"}const K=(e,t)=>{if(!t||!Array.isArray(t.path)||t.path.length>64||!Number.isInteger(t.offset)||t.offset<0)throw new Error("Invalid guide boundary");let r=e;for(const e of t.path){if(!Number.isInteger(e)||e<0||!r.childNodes[e])throw new Error("Missing guide boundary");r=r.childNodes[e]}const n=r.nodeType===3||r.nodeType===8?r.data.length:r.childNodes.length;if(t.offset>n)throw new Error("Invalid guide boundary offset");return{node:r,offset:t.offset}}
;const $=async(t,r)=>{const n=r.scope;if(!i||!n||n.schemaVersion!==1||!n.sourceSignature||n.sourceSignature!==s.sourceSignature||r.sourceSignature!==s.sourceSignature||!Array.isArray(n.ranges)||!n.ranges.length)throw new Error("Guide source changed");const o=i.cloneNode(true);await q();const a=n.ranges.map(({start:t,end:r})=>{const n=K(o,t),a=K(o,r),i=e.createRange();i.setStart(n.node,n.offset);i.setEnd(a.node,a.offset);if(i.collapsed)throw new Error("Empty guide boundary");return i});for(let e=1;e<a.length;e++){const t=a[e-1].cloneRange(),r=a[e].cloneRange();t.collapse(false);r.collapse(true);if(t.compareBoundaryPoints(0,r)>0)throw new Error("Overlapping guide boundaries")}const c=K(o,n.insertion),l=e.createRange();l.setStart(c.node,c.offset);l.collapse(true);for(const e of[...a].reverse())e.deleteContents();await q();const d=e.createRange();d.setStart(o,0)
;d.setEnd(l.startContainer,l.startOffset);const u=d.extractContents(),f=e.createDocumentFragment();f.append(...o.childNodes);const p=new Set([...t.querySelectorAll("[id]")].map(e=>e.id));if(t.id)p.add(t.id);for(const t of[u,f]){for(const e of t.querySelectorAll("script,meta[itemprop],link[itemprop]"))e.remove();const r=["itemscope","itemprop","itemref","itemtype","itemid"];for(const e of t.querySelectorAll("[itemscope],[itemprop],[itemref],[itemtype],[itemid]"))for(const t of r)e.removeAttribute(t);for(const e of t.querySelectorAll('a[rel~="me"]')){e.relList.remove("me");if(!e.rel)e.removeAttribute("rel")}for(const e of t.querySelectorAll("img")){e.setAttribute("loading","lazy");if(e.getAttribute("fetchpriority")==="high")e.setAttribute("fetchpriority","auto")}for(const e of t.querySelectorAll("[id]")){if(p.has(e.id))e.removeAttribute("id");else p.add(e.id)}
for(const r of t.querySelectorAll("h1")){const t=e.createElement("h2");for(const e of r.attributes)t.setAttribute(e.name,e.value);t.append(...r.childNodes);r.replaceWith(t)}await q()}return{before:u,after:f}};const V=()=>{const t=e.activeElement?.closest("[data-guide-mode-controls]");if(t)return{node:t,rect:t.getBoundingClientRect()};const r=y();return r?{id:r.id,rect:{top:r.top}}:null};const W=async(t,r)=>{const n=t.node??e.getElementById(t.id);if(!n)return;n.closest(".render-chunk")?.classList.add("is-target-chunk");for(let e=n;e;e=e.parentElement)if(e.localName==="details")e.open=true;const o=()=>{const e=n.getBoundingClientRect().top-t.rect.top;if(Math.abs(e)>1)window.scrollBy({top:e,behavior:"instant"})};o();let a=false;const i=()=>{a=true};const s=["pointerdown","wheel","keydown","touchstart"];for(const e of s)window.addEventListener(e,i,{passive:true});try{for(let e=0;e<2;e++){
await waitForReaderLayout();if(a||!r()||!n.isConnected)return;o()}}finally{for(const e of s)window.removeEventListener(e,i)}};const J=(e,t)=>{if(!t.size)return;for(const r of e)for(const e of r.querySelectorAll("video[id]")){const r=t.get(e.id);if(r){e.replaceWith(r);t.delete(e.id)}}};const H=async(t,r,n,o=m)=>{if(!t.article||!a()||!e.getElementById("main-content"))throw new Error("Reader unavailable");const i=n?a():t.article.cloneNode(true);return{candidate:i,mode:o,context:r==="/"||o==="focused"?null:await $(i,t)}};const Q=({candidate:t,context:r,mode:n},o,c=false)=>{const l=a(),d=e.getElementById("main-content");const u=e.querySelector("[data-guide-reader]");const f=o===g;if(!f)for(const t of e.querySelectorAll("video"))t.pause();const h=new Map(f?[...e.querySelectorAll("video[id]")].map(e=>[e.id,e]):[]);const y=[...h.values()].filter(e=>!e.paused);const w=e.getElementById("guide-search")
;const v=w?.contains(e.activeElement)?e.activeElement:null;const S=c&&l.contains(e.activeElement)?e.activeElement:null;const b=new Set([...e.querySelectorAll("details[id][open]")].map(e=>e.id));if(!c){J([t],h);for(const e of t.querySelectorAll("script"))e.remove();for(const e of[...l.attributes])l.removeAttribute(e.name);for(const e of t.attributes)l.setAttribute(e.name,e.value);l.replaceChildren(...t.childNodes)}else{for(const e of l.querySelectorAll("video[id]"))h.delete(e.id)}l.setAttribute("data-guide-primary","");if(!r){if(u){u.before(d);u.remove()}}else{J([r.before,r.after],h);const t=e.createElement("div");t.className="guide-reader";t.setAttribute("data-guide-reader","");for(const e of["lang","dir"]){const r=s.article.getAttribute(e)||s[e];if(r)t.setAttribute(e,r)}const n=(r,n)=>{const o=e.createElement("aside");o.className="medical-guide guide-context"
;o.setAttribute("data-guide-context",n);o.setAttribute("aria-label",n==="before"?"بخش‌های پیشین راهنمای کامل":"بخش‌های بعدی راهنمای کامل");for(const e of r.querySelectorAll("section[aria-labelledby]")){const t=e.getAttribute("aria-labelledby").split(/\s+/).filter(Boolean);if(t.some(t=>e.querySelector('[id="'+CSS.escape(t)+'"]')))continue;const r=t.map(e=>i.querySelector('[id="'+CSS.escape(e)+'"]')?.textContent?.trim()).filter(Boolean).join(" ");if(r){e.setAttribute("aria-label",r+" — "+o.getAttribute("aria-label"));e.removeAttribute("aria-labelledby")}}for(const e of["lang","dir"]){const r=t.getAttribute(e);if(r)o.setAttribute(e,r)}o.append(r);return o};if(u)u.before(t);else d.before(t);t.append(n(r.before,"before"),d,n(r.after,"after"));u?.remove()}if(w){for(const t of e.querySelectorAll("#guide-search"))if(t!==w)t.remove();const t=e.querySelector("[data-guide-search-open]")
;if(t)t.replaceWith(w);else if(!w.isConnected)d.insertBefore(w,l);if(v&&e.activeElement!==v)v.focus({preventScroll:true})}for(const e of y)if(e.isConnected&&e.paused)e.play().catch(()=>{});if(b.size)for(const t of e.querySelectorAll("details[id]"))if(b.has(t.id))t.open=true;p=true;m=n;if(n==="focused"&&o!=="/")e.documentElement.dataset.routeView="focused";else delete e.documentElement.dataset.routeView;e.documentElement.dataset.readerMode=n;for(const t of e.querySelectorAll("[data-guide-expand]"))t.hidden=n==="expanded";for(const t of e.querySelectorAll("[data-guide-return]"))t.hidden=n!=="expanded";for(const t of e.querySelectorAll("[data-guide-expand-status]"))t.textContent="";const E=S?.closest("[data-guide-mode-controls]");const A=E?.querySelector(n==="expanded"?"[data-guide-return]":"[data-guide-expand]")||S;if(A&&e.activeElement!==A)A.focus({preventScroll:true})};const Y=t=>{syncGuideOfficeLink(t.officeLink);e.title=t.title;if(t.prefix===null)e.documentElement.removeAttribute("prefix");else e.documentElement.setAttribute("prefix",t.prefix)
;for(const r of["lang","dir"])if(t[r]){e.documentElement.setAttribute(r,t[r]);e.body.setAttribute(r,t[r])}for(const t of O(e))t.remove();for(const t of e.head.querySelectorAll('meta[name="description"],meta[name="author"],meta[property^="og:"],meta[property^="profile:"],meta[property^="article:"],meta[name^="twitter:"],meta[name="guide-source-signature"],meta[name="guide-search-resource"],#guide-reader-scope,link[rel="canonical"],link[rel="alternate"][hreflang]'))t.remove();for(const t of e.head.querySelectorAll('link[rel="about"],link[rel="me"]'))t.remove();for(const t of e.querySelectorAll('script[type="application/ld+json"]'))t.remove();e.head.append(...[...t.metas,t.sourceMarker,t.searchMarker,t.scopeScript,t.canonical,...t.alternates,...t.identityLinks].filter(Boolean).map(r=>r.cloneNode(true)));if(!t.identityLinks.some(e=>e.rel==="me")){for(const t of e.body.querySelectorAll('a[rel~="me"]')){
t.relList.remove("me");if(!t.rel)t.removeAttribute("rel")}}e.head.append(...t.scripts.map(r=>r.cloneNode(true)));if(t.canonicalGraphScript)e.head.append(t.canonicalGraphScript.cloneNode(true));const r=e.getElementById("guide-search"),n=t.searchUi;if(r&&n){for(const e of["aria-label","lang","dir","data-copy"]){const t=n.getAttribute(e);if(t!==null)r.setAttribute(e,t)}const e=r.querySelector("input"),t=n.querySelector("input");for(const r of["aria-label","placeholder"])if(t?.hasAttribute(r))e?.setAttribute(r,t.getAttribute(r));const o=r.querySelector("ol");if(o)o.setAttribute("aria-label",n.querySelector("ol")?.getAttribute("aria-label")||"")}const o=e.querySelector(".quick-actions"),a=t.quickActionsUi;if(o&&a){for(const e of["lang","dir","aria-label"])o.setAttribute(e,a.getAttribute(e));for(const e of o.querySelectorAll("[data-quick-action]")){
const t=a.querySelector('[data-quick-action="'+CSS.escape(e.dataset.quickAction)+'"]');if(!t)continue;for(const r of["aria-label","title"]){if(t.hasAttribute(r))e.setAttribute(r,t.getAttribute(r));else e.removeAttribute(r)}const r=e.querySelector("[data-quick-action-label]");if(r)r.textContent=t.querySelector("[data-quick-action-label]").textContent}}};window.prepareGuidePage=async(r,{mode:o=m}={})=>{const a=n(r),i=++u;f?.abort();const s=f=new AbortController;try{if(o!=="focused"&&o!=="expanded")return null;if(!t.has(a)){const e=(new DOMParser).parseFromString(await G(a,s.signal),"text/html");if(!z(e,a))return null;t.set(a,U(e,true))}const r=t.get(a);if(r.sourceSignature!==F.sourceSignature)return null;if(o==="expanded"&&!await te())return null;if(a==="/"&&r.metadataPath){const t=await P(r.metadataPath,"guide-meta",{signal:s.signal});const n=t.schemaVersion,o=t.canonicalGraph
;if(![1,2,3].includes(n)||t.sourceSignature!==r.sourceSignature||!Array.isArray(t.scripts)||(n===3?o!=null:!o))return null;const a=({id:t,text:r,document:n},o,a)=>{if(a){if(!n||typeof n!=="object"||r!=null)throw new Error("Invalid Reader document");r=JSON.stringify(n).replaceAll("<","\\u003c").replaceAll(String.fromCodePoint(8232),"\\u2028").replaceAll(String.fromCodePoint(8233),"\\u2029")}if(typeof r!=="string"||t!=null&&typeof t!=="string")throw new Error("Invalid Reader metadata");const i=e.createElement("script");i.type=o;if(t)i.id=t;i.textContent=r;return i};const i=t.scripts.map(e=>a(e,"application/ld+json",n===3));const c=o&&a(o,"application/json",n===2);if(!j(i,c))return null;r.scripts=i;r.canonicalGraphScript=c;r.metadataPath=undefined}if(i!==u||s.signal.aborted)return null;const n=a===g&&o===m;const c=n?null:await H(r,a,false,o);if(i!==u||s.signal.aborted)return null;return{
state:r,path:a,prepared:c,mode:o,ticket:i}}catch{return null}};window.commitGuidePage=t=>{if(!t||t.ticket!==u)return false;const{state:r,path:n,prepared:o}=t;if(o){Q(o,n);Y(r);g=n;e.dispatchEvent(new CustomEvent("guide:primary-changed"))}return true};window.syncGuidePageState=async(e,t)=>window.commitGuidePage(await window.prepareGuidePage(e,t));let Z,X;window.ensureGuideSearchManifest=()=>{if(X)return Promise.resolve(X);if(Z)return Z;Z=(async()=>{const e=F.searchMarker?.content;const t=/^[/]assets[/]guide-search[.]([a-f0-9]{12})[.]json$/.exec(e||"");if(!t)throw new Error("Search unavailable");const n=globalThis.crypto?.subtle||globalThis.isSecureContext?t[1]:undefined;const o=await x(e,{json:true,fingerprint:n});X=decodeGuideSearchManifest(o,F.sourceSignature,r);return X})().finally(()=>{Z=undefined});return Z};let ee;const te=()=>{if(h==="ready")return Promise.resolve(true)
;if(ee)return ee;h="loading";ee=(async()=>{try{let r,n;const o=e.head.querySelector('meta[name="guide-reader-resource"]')?.content;try{const e=await P(o,"guide",{priority:"low"});if(e.schemaVersion!==1||e.sourceSignature!==F.sourceSignature||typeof e.html!=="string"||!C(e.metadataPath,"guide-meta"))throw new Error("Guide source changed");await q();r=(new DOMParser).parseFromString(e.html,"text/html");n=e.metadataPath}catch{r=(new DOMParser).parseFromString(await G("/"),"text/html")}if(!z(r,"/",Boolean(n)))throw new Error("Guide source changed");s=U(r,true);s.metadataPath=n;i=s.article;t.set("/",s);h="ready";return true}catch{h="error";return false}finally{ee=undefined}})();return ee};window.expandCompleteGuide=()=>{if(m==="expanded")return Promise.resolve(true);if(c&&l===g&&d===u)return c;e.dispatchEvent(new CustomEvent("guide:mode-intent"));const r=window.pauseGuideScrollState()
;const n=g,o=a(),i=++u;f?.abort();const s=e.querySelector("[data-guide-expand]"),p=e.querySelector("[data-guide-expand-status]");o?.setAttribute("aria-busy","true");if(p)p.textContent=s?.dataset.loading||"در حال بارگذاری راهنمای کامل…";const h=(async()=>{try{if(!await te())throw new Error("Guide unavailable");if(i!==u||n!==g)return false;const r=await H(t.get(n),n,true,"expanded");if(i!==u||n!==g)return false;const o=V();Q(r,n,true);const a=o&&W(o,()=>i===u);window.saveGuideScrollState();e.dispatchEvent(new CustomEvent("guide:primary-changed"));await a;return i===u}catch{if(p?.isConnected)p.textContent=s?.dataset.error||"بارگذاری انجام نشد؛ دوباره تلاش کنید.";return false}})().finally(()=>{if(c===h){o?.removeAttribute("aria-busy");c=undefined}window.resumeGuideScrollState(r)});c=h;l=n;d=i;window.completeGuideReady=h;return h};e.addEventListener("click",async r=>{
if(r.defaultPrevented||r.button!==0||r.metaKey||r.ctrlKey||r.altKey||r.shiftKey)return;const n=r.target.closest?.("a[href]");if(!n||n.hasAttribute("download")||n.target&&n.target!=="_self")return;if(n.hasAttribute("data-guide-expand")){r.preventDefault();await window.expandCompleteGuide();return}if(n.hasAttribute("data-guide-return")){r.preventDefault();e.dispatchEvent(new CustomEvent("guide:mode-intent"));const n=window.pauseGuideScrollState();const o=V(),a=++u;f?.abort();try{const r=await H(t.get(g),g,true,"focused");if(a!==u)return;Q(r,g,true);const n=o&&W(o,()=>a===u);window.saveGuideScrollState();e.dispatchEvent(new CustomEvent("guide:primary-changed"));await n}finally{window.resumeGuideScrollState(n)}}});window.completeGuideReady=Promise.resolve(h==="ready");e.documentElement.dataset.readerMode=m})();(async()=>{const e=e=>{
if(!e||!Number.isFinite(e.x)||!Number.isFinite(e.y)||e.y<0)return null;const t={x:e.x,y:e.y,mode:e.mode==="expanded"?"expanded":"focused",focus:typeof e.focus==="string"?e.focus:null},r=e.anchor;if(r&&typeof r.id==="string"&&r.id.length>0&&r.id.length<=512&&Number.isFinite(r.top))t.anchor={id:r.id,top:r.top};return t};const t=performance.getEntriesByType("navigation")[0]?.type==="back_forward",r=window.readGuideScrollState?.()||window.history?.state?.__completeGuideScroll,n=e(r);let o=false,a=false;if(t&&n){addEventListener("pageshow",e=>{if(e.persisted)o=true});for(const e of["pointerdown","wheel","keydown","touchstart"])addEventListener(e,()=>{a=true},{once:true,passive:true})}const i=window.pauseGuideScrollState?.();const s=document,c=s.documentElement;c.classList.add("js")
;const l="۰۱۲۳۴۵۶۷۸۹",d=e=>String(e||"").replace(/[۰-۹]/g,e=>String(l.indexOf(e)));let u,f;const p=()=>{const entries=s.querySelectorAll("[data-clinic-open-status]");if(!entries.length)return;u??=new Intl.DateTimeFormat("en-US",{timeZone:"Asia/Tehran",weekday:"short"});f??=new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Tehran",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});const e=new Date,t=u.format(e),[r,n]=f.format(e).split(":").map(Number),o=r*60+n;for(const e of entries){const r=e.dataset.open||"",n=e.dataset.close||"",a=Number(d(r))*60,i=Number(d(n))*60;if(!Number.isFinite(a)||!Number.isFinite(i))continue;const s=t==="Fri",c=!s&&o>=a&&o<i,l=e.querySelector("[data-clinic-open-status-label]"),u=e.querySelector("[data-clinic-open-status-detail]");e.dataset.state=c?"open":"closed";if(l)l.textContent=c?"اکنون باز است":"اکنون بسته است";if(!u)continue
;if(c)u.textContent=`تا ساعت ${n}`;else if(s||t==="Thu"&&o>=i)u.textContent=`بازگشایی شنبه ${r}`;else if(o<a)u.textContent=`امروز از ${r}`;else u.textContent=`فردا از ${r}`}};p();setInterval(p,6e4);const h=s.getElementById("guide-search"),m=s.getElementById("guide-search-input"),g=s.getElementById("guide-search-results"),y=s.getElementById("guide-search-status"),w=s.querySelector("[data-guide-search-open]"),v=s.querySelector("[data-quick-actions-top]"),S=JSON.parse(h?.dataset.contentRouteMap||"{}"),b=e=>e.button===0&&!e.metaKey&&!e.ctrlKey&&!e.altKey&&!e.shiftKey,E=e=>{const t=s.querySelector('link[rel="canonical"]');if(s.documentElement.dataset.routeView==="focused"&&t&&new URL(t.href).pathname===e){const e=s.querySelector("main article.medical-guide h1[id]");if(e)return e}let r;try{r=decodeURI(e)}catch{return null}
const n=new URL(location.href).origin,o=Object.hasOwn(S,r)?r:r.replace(/\/$/,"");let a=S[o]||r;for(let e=0;e<3;e++){let e,t;try{e=new URL(a,n);t=decodeURI(e.pathname)}catch{return null}if(![n,h?.dataset.canonicalOrigin].includes(e.origin)||e.search)return null;if(e.hash){try{return s.getElementById(decodeURIComponent(e.hash.slice(1)))}catch{return null}}if(t==="/")return s.getElementById("main-content");const r=S[t]||S[t.replace(/\/$/,"")];if(r&&r!==a){a=r;continue}if(!/^\/[A-Za-z0-9][A-Za-z0-9._-]*\/?$/.test(t))return null;return s.getElementById(t.replace(/^\/|\/$/g,""))}return null};const A=h?.closest?.("[data-guide-reader]"),L=Boolean(h&&m&&g&&y&&(w||A||c.dataset?.routeView==="focused"));if(L){if(w)w.replaceWith(h);else if(!A)s.querySelector("article.medical-guide")?.before(h);h.dataset.mounted="true"}const k=JSON.parse(h?.dataset.copy||"{}");let q=k
;let x,G,C,P,I,N="idle",R=false,B=false,T=false;const M={fa:{loading:"در حال آماده‌سازی جست‌وجو…",error:"بارگذاری فهرست جست‌وجو انجام نشد؛ برای تلاش دوباره تایپ کنید."},en:{loading:"Preparing search…",error:"Search could not load. Type again to retry."},ar:{loading:"جارٍ تجهيز البحث…",error:"تعذّر تحميل البحث؛ اكتب مجددًا للمحاولة."},ckb:{loading:"گەڕان ئامادە دەکرێت…",error:"بارکردنی گەڕان سەرکەوتوو نەبوو؛ دووبارە بنووسە."}};const O=()=>M[s.documentElement.lang.split("-")[0]]||M.fa;
// Keep the field and its scrollable results clear of the fixed contact controls.
const bar=s.querySelector(".quick-actions__bar"),actions=bar?.closest(".quick-actions");
let band,topBand,frame=0;
// Measure fixed controls on size or Reader changes, never on each scroll.
// Observe the real hit areas, including the back-to-top button's enlarged target.
function watchSearch(){
  if(!bar||!window.IntersectionObserver)return;
  band?.disconnect();
  topBand?.disconnect();
  const {top,right,bottom,left}=bar.getBoundingClientRect();
  function observeBox(x,y,r,b,nodes,element,attribute){
    const margin=[-y,r-innerWidth,b-innerHeight,-x]
      .map(n=>(element===actions?Math.floor(n):Math.ceil(n+1))+"px").join(" ");
    const covered=new Set;
    const observer=new IntersectionObserver((entries,current)=>{
      if(current!==band&&current!==topBand)return;
      for(const e of entries){
        const hit=e.isIntersecting&&e.intersectionRect.width>0&&e.intersectionRect.height>0;
        if(hit)covered.add(e.target);else covered.delete(e.target);
      }
      element.toggleAttribute(attribute,covered.size>0);
    },{rootMargin:margin,threshold:[0,.000001]});
    for(const node of nodes)observer.observe(node);
    return observer;
  }
  // Preserve the reading order of links. On a crowded first screen the
  // non-interactive subtitle can follow search. If even this would not fit,
  // leave the field in normal reading order just beyond the contact bar.
  const hero=h.closest(".entity-hero");
  const subtitle=hero?.querySelector(".hero-subtitle");
  if(subtitle){
    if(innerWidth>960){
      hero.removeAttribute("data-search-first");
      hero.style.removeProperty("--intro-space");
    }else if(scrollY<=1&&g.hidden&&!h.contains(s.activeElement)&&(window.visualViewport?.scale||1)<=1.01){
      const style=getComputedStyle(subtitle),gap=parseFloat(getComputedStyle(hero).rowGap);
      const field=h.getBoundingClientRect();
      const room=parseFloat(style.paddingBottom);
      const block=subtitle.getBoundingClientRect().height-room+
        parseFloat(style.marginTop)+parseFloat(style.marginBottom)+gap;
      const start=field.top+scrollY+(hero.hasAttribute("data-search-first")?block:-room);
      const conflict=start<bottom+4&&start+field.height>top-4;
      const first=conflict&&start+field.height-block<=top-4;
      hero.toggleAttribute("data-search-first",first);
      if(conflict&&!first)hero.style.setProperty("--intro-space",Math.ceil(bottom+4-start)+"px");
      else hero.style.removeProperty("--intro-space");
    }
  }
  // The rounded bar includes non-interactive padding. Only its links compete
  // for taps. Round their box inward so a fractional gap never hides the bar.
  // Keep the separate, enlarged hit area for the return-to-top button.
  const links=Array.from(bar.querySelectorAll("a[href]"),a=>a.getBoundingClientRect());
  if(links.length)band=observeBox(
    Math.min(...links.map(r=>r.left)),Math.min(...links.map(r=>r.top)),
    Math.max(...links.map(r=>r.right)),Math.max(...links.map(r=>r.bottom)),
    [m,g],actions,"data-search-overlap");
  if(!v)return;
  const x=(left+right-v.offsetWidth)/2,y=top+v.offsetTop;
  const pad=Math.abs(parseFloat(getComputedStyle(v,"::before").top)||0);
  topBand=observeBox(x-pad,y-pad,x+v.offsetWidth+pad,y+v.offsetHeight+pad,
    [h,g,...s.querySelectorAll("[data-topic-navigation] a[href],main video[controls]")],v,"data-obstructs");
}
function fitSearch(resizing=false){
  if(frame||g.hidden||!bar)return;
  frame=requestAnimationFrame(()=>{
    frame=0;
    if(g.hidden||!h.contains(s.activeElement))return;
    const view=window.visualViewport;
    if(view&&view.scale>1.01)return;
    const top=view?.offsetTop||0;
    const end=Math.min(top+(view?.height||innerHeight),bar.getBoundingClientRect().top);
    const start=h.getBoundingClientRect().top-top-8;
    const box=g.getBoundingClientRect(),active=s.activeElement;
    // When scrolling leaves the field focused, a viewport change should
    // not bring an entirely off-screen search back into view.
    if(resizing&&box.bottom<=top)return;
    const overlap=box.bottom-end;
    // Reflow can move a focused row beyond the list's clip after rotation.
    if(active!==g&&g.contains(active)){
      const row=active.getBoundingClientRect();
      const upper=box.top+g.clientTop,lower=upper+g.clientHeight;
      if(row.top<upper||row.height>g.clientHeight)g.scrollTop+=Math.floor(row.top-upper);
      else if(row.bottom>lower)g.scrollTop+=Math.ceil(row.bottom-lower);
    }
    if(start<0||overlap>=-2){
      const delta=start<0?start:Math.min(start,overlap+8);
      if(delta)scrollBy({top:Math.ceil(delta),behavior:"instant"});
    }
  });
}
if(L&&bar){
  watchSearch();
  if(window.ResizeObserver){
    const sizes=new ResizeObserver(watchSearch);
    sizes.observe(bar);
    if(v)sizes.observe(v);
  }
  s.addEventListener("guide:primary-changed",watchSearch);
  addEventListener("resize",()=>{watchSearch();fitSearch(true)});
  window.visualViewport?.addEventListener("resize",()=>fitSearch(true));
}
const j=()=>{B=false;g.hidden=true};const U=()=>{if(N==="loading"||R||!hasGuideQuery(m.value))return;N="loading";h.setAttribute("aria-busy","true");Promise.all([loadGuideSearchEngine(),window.ensureGuideSearchManifest()]).then(([e,t])=>{if(!C)({engine:C,intentTargets:P,intentAnswers:I}=e.configureGuideSearch(h,k));x=C.build(e.decodeGuideSearchRecords(t).map(e=>({...e,answer:I[e.id]||e.id})));G=t.identity
;N="ready"}).catch(()=>{N="error"}).finally(()=>{h.removeAttribute("aria-busy");D()})};const D=()=>{g.replaceChildren();if(R||!hasGuideQuery(m.value)){g.hidden=true;y.textContent=T?q.cleared:q.minimumQuery;return}if(N==="idle")U();if(N!=="ready"){g.hidden=true;y.textContent=O()[N==="error"?"error":"loading"];return}const e=C.queryInfo(m.value),t=P[e.intent]||e.intent;const r=guideSearchRuntime.selectGuideSearchResults(C,x,e,G,s.documentElement.lang,t);guideSearchRuntime.renderGuideSearchResults(s,g,r,q);g.hidden=!B;if(B){g.scrollTop=0;fitSearch()}y.textContent=r.length?q.resultCount.replace("{count}",String(r.length)):q.noResultsStatus};if(L){if(/Mac|iPhone|iPad/.test(navigator.userAgent))h.querySelector("kbd").textContent="⌘ K";m.addEventListener("compositionstart",()=>{R=true;B=true;T=false;g.hidden=true});m.addEventListener("compositionend",()=>{R=false;B=true;T=false;if(N==="error")N="idle";D()})
;m.addEventListener("input",()=>{B=true;T=false;if(N==="error")N="idle";D()});m.addEventListener("focus",()=>{if(hasGuideQuery(m.value)){B=true;T=false;D()}});m.addEventListener("keydown",e=>{if(e.isComposing||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return;if(e.key==="Escape"){e.preventDefault();m.value="";T=true;j();y.textContent=q.cleared}else if(["ArrowDown","ArrowUp","Enter"].includes(e.key)){if(g.hidden){B=true;T=false;D()}const t=g.querySelectorAll("a");if(!t.length)return;e.preventDefault();if(e.key==="Enter")t[0].click();else t[e.key==="ArrowUp"?t.length-1:0].focus()}});g.addEventListener("keydown",e=>{if(e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return;const t=[...g.querySelectorAll("a")],r=t.indexOf(s.activeElement);if(r<0)return;let n;if(e.key==="Escape"){e.preventDefault();m.focus();j();return}if(e.key==="ArrowDown")n=t[Math.min(r+1,t.length-1)]
;if(e.key==="ArrowUp")n=r?t[r-1]:m;if(e.key==="Home")n=t[0];if(e.key==="End")n=t.at(-1);if(n){e.preventDefault();n.focus()}});h.addEventListener("focusout",()=>requestAnimationFrame(()=>{if(!h.contains(s.activeElement))j()}));s.addEventListener("pointerdown",e=>{if(!h.contains(e.target))j()})}s.addEventListener("keydown",e=>{if(L&&!e.defaultPrevented&&!e.isComposing&&!e.altKey&&!e.shiftKey&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){e.preventDefault();m.focus();m.select()}});let F=0,_,z;const K=e=>{if(!v||e===z)return;z=e;clearTimeout(_);if(e){v.hidden=false;v.removeAttribute("aria-hidden");v.removeAttribute("tabindex");requestAnimationFrame(()=>{if(z)v.dataset.visible="true"});return}v.dataset.visible="false";v.setAttribute("aria-hidden","true");v.tabIndex=-1;_=setTimeout(()=>{if(!z)v.hidden=true},180)},$=()=>{if(F)return;F=requestAnimationFrame(()=>{F=0
;K(scrollY>Math.max(960,innerHeight*1.2)||s.activeElement===v)})};addEventListener("scroll",$,{passive:true});addEventListener("resize",$,{passive:true});addEventListener("pageshow",$);v?.addEventListener("blur",$);let V,W,J;const H=(e=E(location.pathname))=>{const t=e?.closest(".render-chunk");if(W!==t){W?.classList.remove("is-target-chunk");t?.classList.add("is-target-chunk");W=t}const r=e?.closest(".content-section")||e?.closest(".multilingual-collapsible-section"),n=e&&(V??=[...s.querySelectorAll("#aesthetic-medicine-table-of-contents a[href]")]).find(t=>{const n=t.hash?ie(t.hash):E(t.pathname);return n===e||Boolean(r&&(n===r||n?.closest(".content-section")===r))});if(J!==n){J?.removeAttribute("aria-current");n?.setAttribute("aria-current","location");J=n}};const Q=e=>{if(!e)return;const t=!e.hasAttribute("tabindex");if(t)e.tabIndex=-1;e.focus({preventScroll:true})
;if(t)e.addEventListener("blur",()=>e.removeAttribute("tabindex"),{once:true})};const Y=(e,t=false)=>{H(e);if(e?.tagName==="DETAILS")e.open=true;if(e?.closest("details")){for(let t=e.parentElement;t;t=t.parentElement)if(t.tagName==="DETAILS")t.open=true}if(e){e.scrollIntoView({block:"start"});if(t)Q(e)}else scrollTo({top:0,left:0})};const Z=e=>{if(!e.poster&&e.dataset.poster)e.poster=e.dataset.poster};const X="IntersectionObserver"in window?new IntersectionObserver(e=>{for(const t of e)if(t.isIntersecting){Z(t.target);X.unobserve(t.target)}},{rootMargin:"600px 0px"}):null;const ee=()=>{const e=[...s.querySelectorAll("video[data-poster]")];if(X){X.disconnect();for(const t of e)X.observe(t)}else(window.requestIdleCallback||(e=>setTimeout(e,1)))(()=>e.forEach(Z))};ee();const te=new WeakMap;const re=e=>{const t=te.get(e);if(!t)return
;const r=t.cues.find(t=>e.currentTime>=t.start&&e.currentTime<t.end)?.link;if(t.active===r)return;t.active?.removeAttribute("aria-current");r?.setAttribute("aria-current","true");t.active=r};const ne=()=>{for(const e of s.querySelectorAll("video[id]")){const t=s.querySelector('[data-video-transcript="'+CSS.escape(e.id)+'"]');if(!t)continue;const r=te.get(e);r?.active?.removeAttribute("aria-current");const n=[...t.querySelectorAll("a[data-transcript-end]")].map(e=>({link:e,start:Number(new URL(e.href).searchParams.get("t")),end:Number(e.dataset.transcriptEnd)}));te.set(e,{cues:n});if(!r)for(const t of["timeupdate","seeking","seeked","loadedmetadata"])e.addEventListener(t,()=>re(e));re(e)}};ne();let oe=0;const ae=()=>{oe++;q=JSON.parse(h?.dataset.copy||"{}");V=undefined;W?.classList.remove("is-target-chunk");W=undefined;J?.removeAttribute("aria-current");J=undefined
;if(L)s.querySelector("[data-guide-search-open]")?.remove();p();ee();ne();if(L){if(hasGuideQuery(m.value))D();else y.textContent=q.initialStatus}};s.addEventListener("guide:primary-changed",ae);const ie=e=>{try{return e?s.getElementById(decodeURIComponent(e.slice(1))):null}catch{return null}};const se=e=>{const t=e.searchParams.get("video")||(e.pathname.startsWith("/video-saeed-ghezelbash-")?e.pathname.slice("/video-saeed-ghezelbash-".length):null),r=e.searchParams.get("t");if(!t)return null;
const keys=[...e.searchParams.keys()];
if(keys.some(k=>k!=="t"&&k!=="video")){
  // Only unambiguous, time-stamped watch URLs may carry campaign parameters.
  if(e.pathname==="/"||e.hash||e.searchParams.getAll("t").length!==1||!/^\d+(?:\.\d+)?$/.test(r))return null;
  const allowed=["t","utm_source","utm_medium","utm_campaign","utm_content","utm_term",
    "utm_id","utm_source_platform","utm_creative_format","utm_marketing_tactic",
    "gclid","fbclid","gad_source","gad_campaignid","gbraid","wbraid"];
  if(keys.some(k=>!allowed.includes(k)))return null;
}
const n=s.getElementById("video-saeed-ghezelbash-"+t),o=r===null?null:Number(r);if(!(n instanceof HTMLVideoElement)||e.pathname!=="/"&&e.pathname!=="/"+n.id)return null;if(r!==null&&(!r.trim()||!Number.isFinite(o)||o<0))return null;return{video:n,seconds:o}};
// A timed link can stay focused across rotation. Refit only that view, and
// relinquish it as soon as the user scrolls away or takes over the player.
let stopVideoFit;
function watchTimedPlayer(player,seconds){
  if(!bar||s.activeElement!==player||!bar.getClientRects().length)return;
  const initial=player.getBoundingClientRect();
  if(initial.bottom<=0||initial.top>=innerHeight)return;
  const control=new AbortController(),{signal}=control,href=location.href;
  let width=innerWidth,position=scrollY,pending=0;
  function stop(){
    cancelAnimationFrame(pending);
    control.abort();
    stopVideoFit=undefined;
  }
  stopVideoFit=stop;
  function invalid(){
    return location.href!==href||!player.isConnected||s.activeElement!==player||
      !player.paused||s.fullscreenElement||(window.visualViewport?.scale||1)>1.01;
  }
  function fit(){
    pending=0;
    if(invalid())return stop();
    width=innerWidth;
    const box=player.getBoundingClientRect();
    const floor=Math.min(innerHeight,bar.getBoundingClientRect().top);
    // Never pull an off-screen video back into view or sacrifice its top edge.
    const extra=Math.min(box.top,box.bottom+8-floor);
    if(extra>0&&box.top<innerHeight)scrollBy({top:Math.ceil(extra),behavior:"instant"});
    position=scrollY;
  }
  function resized(){
    if(invalid())return stop();
    if(!pending&&width===innerWidth)return;
    cancelAnimationFrame(pending);
    pending=requestAnimationFrame(()=>{pending=requestAnimationFrame(fit)});
  }
  for(const type of ["pointerdown","touchstart","wheel","keydown","pagehide","popstate","hashchange"])
    addEventListener(type,stop,{signal,passive:true,capture:true});
  for(const type of ["blur","play","enterpictureinpicture"])
    player.addEventListener(type,stop,{signal});
  player.addEventListener("seeking",()=>{
    if(Math.abs(player.currentTime-seconds)>.15)stop();
  },{signal});
  s.addEventListener("guide:primary-changed",stop,{signal});
  addEventListener("scroll",()=>{
    // A browser can anchor the document as part of reflow before firing resize.
    if(!pending&&width===innerWidth&&Math.abs(scrollY-position)>2)stop();
  },{signal,passive:true});
  addEventListener("resize",resized,{signal});
  window.visualViewport?.addEventListener("resize",resized,{signal});
}
let ce,le;const de=(e,{scroll:t=false,focus:r=false}={})=>{
stopVideoFit?.();
const n=le?.()
;const o=ce===e?.video?n:undefined;le=undefined;ce?.closest("figure")?.classList.remove("video-deeplink-target");ce=e?.video;if(!e)return;const{video:a,seconds:i}=e;Z(a);a.closest("figure")?.classList.add("video-deeplink-target");if(t){const e=location.pathname!=="/"&&a.closest("article[data-guide-primary]")?.querySelector("h1");if(e){
  Y(e);
  // Preserve the heading position when the player already clears the contact bar.
  // Correct once during a timed navigation, before focus or delayed media events.
  if(i!==null&&bar?.getClientRects().length){
    const extra=a.getBoundingClientRect().bottom+8-bar.getBoundingClientRect().top;
    if(extra>0)scrollBy({top:Math.ceil(extra),behavior:"instant"});
  }
}else{Y(a);a.scrollIntoView({block:"center"})}}if(r)Q(a);if(i===null)return;
if(t&&r)watchTimedPlayer(a,i);
const s=a.preload,c=location.href;const l=i>0?"auto":a.readyState<1?"metadata":s;const d=new AbortController;let u,f=false,p=false,h=false,m=false,g=!!o?.resume||!a.paused,y=o?.guardedPauses||0,w=!!o?.spaceDown;const v=["loadedmetadata","durationchange","loadeddata","progress","canplay","canplaythrough","suspend","seeked"];const S=()=>{if(f)return{resume:g,guardedPauses:y,spaceDown:w};f=true;d.abort();for(const e of v)a.removeEventListener(e,N);a.removeEventListener("play",E)
;a.removeEventListener("pause",A);a.removeEventListener("seeking",L);a.removeEventListener("keydown",x,true);a.removeEventListener("keypress",q,true);a.removeEventListener("keyup",q,true);a.removeEventListener("blur",k);a.removeEventListener("error",S);window.removeEventListener("blur",k);window.removeEventListener("pagehide",C);window.removeEventListener("pageshow",P);if(a.preload===l)a.preload=s;if(le===S)le=undefined;return{resume:g,guardedPauses:y,spaceDown:w}};const b=()=>{if(!a.paused){y++;a.pause()}};const E=()=>{if(!f){g=true;b()}};const A=()=>{if(y)y--;else g=false};const L=()=>{if(!p)S()};const k=()=>{if(w){w=false;N()}};const q=e=>{if(![" ","Spacebar","MediaPlayPause"].includes(e.key))return;e.preventDefault();if(e.type==="keyup"){if(w)g=!g;w=false;N()}};const x=e=>{if([" ","Spacebar","MediaPlayPause"].includes(e.key)){e.preventDefault();if(!e.repeat)w=true
}else if(["Home","End"].includes(e.key)||a.readyState>0&&["ArrowLeft","ArrowRight"].includes(e.key))S()};const G=()=>!f&&a.isConnected&&location.href===c&&(!u||!a.currentSrc||a.currentSrc===u.href);const C=e=>{if(!e.persisted)S()};const P=e=>{if(!e.persisted)return;if(!G()){S();return}if(a.readyState===0){p=false;a.load()}N()};const I=async()=>{h=true;try{if(u.origin!==location.origin||u.username||u.password)throw new Error("Invalid local video source");const e=await fetch(u.href,{signal:d.signal});if(e.status!==200||e.url!==u.href||!/^video\/(?:mp4|webm)(?:;|$)/i.test(e.headers.get("Content-Type")||""))throw new Error("Invalid complete video response");const t=await e.arrayBuffer(),r=e.headers.get("Content-Length");if(!t.byteLength||r!==null&&Number(r)!==t.byteLength)throw new Error("Incomplete video response");if(!G()){S();return}m=true;a.load()}catch{if(!f)S()}};const N=()=>{if(f)return;if(!G()){S();return}
if(a.readyState<1||!Number.isFinite(a.duration))return;if(!u)u=new URL(a.currentSrc,location.href);const e=Math.min(i,a.duration);if(p){if(a.seeking||a.readyState<2||w)return;const t=Math.abs(a.currentTime-e)<.15;S();if(t&&g)a.play().catch(()=>{});return}let t=e===0;for(let r=0;r<a.seekable.length;r++){if(e>=a.seekable.start(r)&&e<=a.seekable.end(r))t=true}if(!t){if(m)S();else if(!h)I();return}p=true;a.currentTime=e;if(!a.seeking)N()};le=S;for(const e of v)a.addEventListener(e,N);a.addEventListener("play",E);a.addEventListener("pause",A);a.addEventListener("seeking",L);a.addEventListener("keydown",x,true);a.addEventListener("keypress",q,true);a.addEventListener("keyup",q,true);a.addEventListener("blur",k);a.addEventListener("error",S);window.addEventListener("blur",k);window.addEventListener("pagehide",C);window.addEventListener("pageshow",P);a.preload=l;b();N()};let ue=0
;s.addEventListener("guide:mode-intent",()=>{ue++});const fe=e=>e.replace(/\/$/,"")||"/";const pe=e=>Object.hasOwn(S,fe(e));const he=async e=>{if(!e.hash)return e;const t=ie(e.hash);if(t&&!t.closest("[data-guide-context]")&&fe(e.pathname)===fe(location.pathname))return e;let r;try{r=decodeURIComponent(e.hash.slice(1))}catch{return null}const n=await window.ensureGuideSearchManifest();if(!Object.hasOwn(n.anchors,r))return null;const o=new URL(n.anchors[r],location.origin);if(fe(e.pathname)!=="/"&&fe(e.pathname)!==fe(location.pathname)&&fe(e.pathname)!==fe(o.pathname))return null;o.search=e.search;return o};const me=async()=>{let e;await Promise.race([s.fonts?.ready||Promise.resolve(),new Promise(t=>{e=setTimeout(t,350)})]);clearTimeout(e);await waitForReaderLayout()};const ge=async(e,t)=>{if(!t())return;scrollTo({left:e.x,top:e.y,behavior:"instant"})
;const r=e.anchor&&s.getElementById(e.anchor.id);if(!r||!r.closest(".medical-guide")||r.closest("[data-route-context],#guide-search"))return;H(r);for(let e=r;e;e=e.parentElement)if(e.tagName==="DETAILS")e.open=true;await me();if(!t()||s.getElementById(e.anchor.id)!==r)return;
const chunk=r.closest(".render-chunk");
if(chunk&&!chunk.hasAttribute("hidden")&&!chunk.contains(s.activeElement)&&!chunk.contains(s.fullscreenElement)){
  const box=r.getBoundingClientRect();
  if(!box.width&&!box.height&&![...chunk.querySelectorAll("video,audio")].some(media=>!media.paused)){
    chunk.hidden=true;
    try{void chunk.offsetHeight}finally{chunk.hidden=false}
    await waitForReaderLayout();
  }
}
for(let n=0;n<2;n++){if(!t()||s.getElementById(e.anchor.id)!==r)return;const o=r.getBoundingClientRect().top-e.anchor.top;if(!t())return;if(Math.abs(o)>1)scrollTo({left:e.x,top:scrollY+o,behavior:"instant"});if(n===0)await waitForReaderLayout()}};s.addEventListener("click",async e=>{if(!b(e)||e.defaultPrevented)return;const t=e.target.closest?.("a[href]");if(!t||t.hasAttribute("download")||t.target&&t.target!=="_self")return;let r=new URL(t.href);if(![location.origin,h?.dataset.canonicalOrigin].includes(r.origin))return;if(t.hasAttribute("data-guide-expand")||t.hasAttribute("data-guide-return")||!pe(r.pathname))return
;if(r.search&&([...r.searchParams.keys()].some(e=>e!=="t"&&e!=="video")||r.pathname!=="/"&&!r.pathname.startsWith("/video-saeed-ghezelbash-")))return;e.preventDefault();const n=++ue;const o=r;try{r=await he(r)}catch{r=null}if(n!==ue)return;if(!r){location.assign(o.href);return}const a=r.pathname+r.search+r.hash;if(a!==location.pathname+location.search+location.hash)window.saveGuideScrollState?.();const i=window.pauseGuideScrollState?.();if(L)j();const c=await window.prepareGuidePage(r.pathname);if(n!==ue)return;if(!c){location.assign(a);return}if(a!==location.pathname+location.search+location.hash)history.pushState({__completeGuideMode:c.mode},"",a);if(!window.commitGuidePage(c)){location.assign(a);return}if(L)j();const l=r.hash?null:se(r),d=r.hash?ie(r.hash):E(r.pathname);H(l?.video||d);de(l,{scroll:true,focus:true});if(!l){Y(d,true);if(d?.id){
const e=oe,t=["pointerdown","wheel","keydown","touchstart"],r=parseFloat(getComputedStyle(s.documentElement).scrollPaddingBlockStart)||16;let o=false,i=false;const c=()=>{o=true},l=e=>{if(e.persisted)i=true};for(const e of t)addEventListener(e,c,{passive:true});addEventListener("pageshow",l);try{await ge({x:scrollX,y:scrollY,anchor:{id:d.id,top:r}},()=>!o&&!i&&n===ue&&a===location.pathname+location.search+location.hash&&oe===e)}finally{for(const e of t)removeEventListener(e,c);removeEventListener("pageshow",l)}}}window.resumeGuideScrollState?.(i)});addEventListener("popstate",async()=>{const t=++ue,r=new URL(location.href),n=oe,o=e(window.readGuideScrollState?.()||window.history?.state?.__completeGuideScroll),a=["pointerdown","wheel","keydown","touchstart"];const i=window.pauseGuideScrollState?.();let c=false,l=false;const d=()=>{c=true},u=e=>{if(e.persisted)l=true};if(o){
for(const e of a)addEventListener(e,d,{passive:true});addEventListener("pageshow",u)}try{const e=window.syncGuidePageState?await window.syncGuidePageState(r.pathname,{mode:history.state?.__completeGuideMode==="expanded"?"expanded":"focused"}):undefined;if(t!==ue||r.href!==location.href)return;if(e===false){location.assign(r.pathname+r.search+r.hash);return}const a=se(new URL(location.href));const d=a?.video||ie(location.hash)||E(location.pathname);H(d);de(a);if(!c)Q(o?.focus&&s.getElementById(o.focus)||d);if(o&&oe!==n){const e=oe;await me();await ge(o,()=>!c&&!l&&t===ue&&r.href===location.href&&oe===e)}window.resumeGuideScrollState?.(i)}finally{if(o){for(const e of a)removeEventListener(e,d);removeEventListener("pageshow",u)}}});if(!t&&location.hash&&!ie(location.hash)){const e=location.href,t=ue;try{const r=await he(new URL(e));if(r&&t===ue&&e===location.href){
const n=await window.prepareGuidePage(r.pathname,{mode:"focused"});if(t===ue&&e===location.href&&n){history.replaceState(history.state,"",r.pathname+r.search+r.hash);window.commitGuidePage(n)}}}catch{}}if(t&&n?.mode==="expanded"&&!a&&!o)await window.expandCompleteGuide();const ye=se(new URL(location.href)),we=ye?.video||ie(location.hash)||location.pathname!=="/"&&E(location.pathname);let ve=Boolean(window.completeGuideInteraction);if(we&&!t&&!ve){de(ye,{scroll:true,focus:Boolean(ye)});if(!ye)Y(we);for(const e of["pointerdown","wheel","keydown"])addEventListener(e,()=>{ve=true},{once:true,passive:true});if(!ye&&we.id){const e=parseFloat(getComputedStyle(s.documentElement).scrollPaddingBlockStart)||16;await ge({x:scrollX,y:scrollY,anchor:{id:we.id,top:e}},()=>!ve&&!window.completeGuideInteraction&&!o)}}else{H(ye?.video||E(location.pathname));de(ye)}addEventListener("pageshow",e=>{
if(e.persisted||t||!we?.isConnected||ve)return;const r=we.getBoundingClientRect();if(r.bottom<=0||r.top>=innerHeight)Y(we)});if(t&&n&&!ve){await me();if(!o&&!a&&!window.completeGuideInteraction)await ge(n,()=>!o&&!a&&!window.completeGuideInteraction)}window.resumeGuideScrollState?.(i)})();

// The table is the scrollport. Its rows can resize independently when fonts change.
if ("ResizeObserver" in window) {
  const tables = new Set();
  let frame = 0;
  const observer = new ResizeObserver(entries => {
    for (const {target} of entries) tables.add(target.closest("table"));
    if (!frame) frame = requestAnimationFrame(() => {
      frame = 0;
      const fits = [];
      for (const table of tables) {
        if (table?.isConnected && table.clientWidth)
          fits.push([table, table.scrollWidth <= table.clientWidth]);
      }
      tables.clear();
      for (const [table, fit] of fits) table.toggleAttribute("data-columns-fit", fit);
    });
  });
  const watchTables = () => {
    observer.disconnect();
    tables.clear();
    for (const hint of document.querySelectorAll(".table-scroll-hint")) {
      const table = hint.closest("table");
      if (!table) continue;
      observer.observe(table);
      for (const body of table.tBodies) observer.observe(body);
    }
  };
  watchTables();
  document.addEventListener("guide:primary-changed", watchTables);
}
