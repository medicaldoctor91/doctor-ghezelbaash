/**
 * Evidence-bounded enrichment of EXISTING clinical Service and linked Offer nodes.
 * This does not create a service, offer, clinical claim, professional credential,
 * patient outcome, procedure availability or public page.
 * Published titles, source URLs, existing specialist types and 9 offer groups
 * are the only inputs used for derived descriptions and taxonomy.
 */
const values = value => value == null ? [] : Array.isArray(value) ? value : [value];
const id = value => typeof value === 'string' ? value : value?.['@id'];
const ref = value => ({'@id': value});
const text = (literal,language) => {
  if (typeof literal === 'string') return literal;
  const localized=values(literal).filter(x=>x&&typeof x==='object'&&x['@language']?.startsWith(language));
  return (localized.at(-1)??values(literal).find(x=>x&&typeof x==='object'&&x['@value']))?.['@value'];
};
const labels = (fa,en) => [{'@value':fa,'@language':'fa'},{'@value':en,'@language':'en'}];
const categories = {
  neuromodulators: {
    description: 'Dr. Saeed Ghezelbash assesses botulinum toxin treatment for facial lines, the masseter muscles and focal hyperhidrosis.',
    describe: (fa,en) => labels(
      `دکتر قزلباش برای «${fa}» ناحیهٔ هدف و خواستهٔ بیمار را بررسی می‌کند تا دربارهٔ مناسب‌بودن درمان با بوتولینوم توکسین تصمیم بگیرد.`,
      `${en}. Dr. Ghezelbash assesses the target area and the patient's goals before deciding whether botulinum toxin is appropriate.`),
    serviceType:'Botulinum toxin clinical service'
  },
  hair: {
    description: 'Dr. Saeed Ghezelbash evaluates pattern hair loss and diffuse shedding, discusses scalp treatment options and assesses candidacy for hair transplantation.',
    describe: (fa,en) => labels(
      `دکتر قزلباش در مشاورهٔ «${fa}» الگوی ریزش مو و وضعیت پوست سر را بررسی می‌کند و گزینه‌های مناسب را با بیمار در میان می‌گذارد.`,
      `${en}. Dr. Ghezelbash examines the hair and scalp, reviews the pattern of hair loss and discusses the next steps with the patient.`),
    serviceType:'Hair and scalp clinical service'
  },
  threads: {
    description: 'Dr. Saeed Ghezelbash evaluates thread lifting by anatomical area and reviews the results of previous thread treatments.',
    describe: (fa,en) => labels(
      `دکتر قزلباش برای «${fa}» ناحیهٔ مورد نظر و میزان افتادگی بافت را بررسی می‌کند و دربارهٔ تناسب روش با هدف بیمار توضیح می‌دهد.`,
      `${en} consultations with Dr. Ghezelbash cover the treatment area, the degree of tissue laxity and whether the approach fits the patient's goals.`),
    serviceType:'Thread-based clinical procedure'
  },
  fillers: {
    description: 'Dr. Saeed Ghezelbash assesses facial and body contour, discusses fillers and fat grafting, and evaluates previous filler results for correction.',
    describe: (fa,en) => labels(
      `دکتر قزلباش در مشاورهٔ «${fa}» فرم و حجم ناحیه و تغییر مورد نظر بیمار را بررسی می‌کند. این ارزیابی مبنای انتخاب روش است.`,
      `${en} consultations with Dr. Ghezelbash address the contours and volume of the treatment area and the change the patient is seeking.`),
    serviceType:'Filler and volume-restoration clinical service'
  },
  'acne-scars': {
    description: 'Dr. Saeed Ghezelbash assesses active acne, acne scars, melasma and post-inflammatory pigmentation to select an approach for the presenting concern.',
    describe: (fa,en) => labels(
      `دکتر قزلباش در مشاورهٔ «${fa}» نوع ضایعه و یافته‌های معاینهٔ پوست را مبنای انتخاب درمان قرار می‌دهد.`,
      `${en}. Dr. Ghezelbash examines the skin and identifies the type of lesion before discussing treatment options.`),
    serviceType:'Acne, scarring and pigmentation clinical service'
  },
  'skin-rejuvenation': {
    description: 'Dr. Saeed Ghezelbash assesses skin quality and discusses options that include microneedling, chemical peels, fractional radiofrequency and injectable skin treatments.',
    describe: (fa,en) => labels(
      `دکتر قزلباش برای «${fa}» وضعیت پوست و هدف بیمار از درمان را بررسی می‌کند و بر همین اساس دربارهٔ انتخاب روش توضیح می‌دهد.`,
      `${en} consultations with Dr. Ghezelbash focus on the patient's skin findings and goals to determine whether the treatment is appropriate.`),
    serviceType:'Skin rejuvenation clinical service'
  },
  'surgical-assessment': {
    description: 'Dr. Saeed Ghezelbash assesses candidacy for aesthetic surgery, including blepharoplasty, rhinoplasty and face or neck lifting, and discusses alternatives with the patient.',
    describe: (fa,en) => labels(
      `دکتر قزلباش در مشاورهٔ «${fa}» مناسب‌بودن جراحی برای بیمار را ارزیابی می‌کند و گزینه‌های جایگزین را با او در میان می‌گذارد.`,
      `${en} consultations with Dr. Ghezelbash address the patient's suitability for surgery and the alternatives to consider.`),
    serviceType:'Aesthetic surgery evaluation and related clinical service'
  },
  'consultation-and-correction': {
    description: 'Dr. Saeed Ghezelbash provides aesthetic consultations, second opinions and assessments of previous treatment results.',
    describe: (fa,en) => labels(
      `در «${fa}»، دکتر قزلباش درخواست بیمار، سابقهٔ درمان و گزینه‌های پیش رو را با او مرور می‌کند.`,
      `${en}. Dr. Ghezelbash reviews the patient's concern and treatment history, then discusses options for further care.`),
    serviceType:'Aesthetic medical consultation, evaluation or revision'
  },
  'other-clinical-services': {
    description: 'Dr. Saeed Ghezelbash assesses subcision, treatment for enlarged pores and uneven texture, and injectable lipolysis for selected patients with submental fullness.',
    describe: (fa,en) => labels(
      `دکتر قزلباش در مشاورهٔ «${fa}» ناحیهٔ مورد نظر را معاینه می‌کند و تناسب روش با یافته‌های معاینه و هدف بیمار را می‌سنجد.`,
      `${en} consultations with Dr. Ghezelbash include examination of the area and assessment of whether the approach suits the patient's goals.`),
    serviceType:'Other aesthetic medical service'
  }
};
export function enrichExistingClinicalServices(graph,physician,origin) {
  const all=new Map(graph.map(n=>[n['@id'],n]));
  const physicianId=physician['@id'];
  const services=graph.filter(n=>values(n['@type']).includes('Service') &&
    values(n.provider).length===1 && id(values(n.provider)[0])===physicianId);
  if(services.length!==124)throw new Error('Canonical service inventory unexpectedly changed');
  const sourceServices=new Map(services.map(s=>[s['@id'],s]));
  const catalog=all.get(origin+'/physician-clinical-offer-catalog');
  if(catalog?.['@type']!=='OfferCatalog')throw new Error('Physician OfferCatalog missing');
  const catalogGroups=values(catalog.itemListElement).map(item=>all.get(id(item)));
  if(catalogGroups.length!==9 || catalogGroups.some(x=>x?.['@type']!=='OfferCatalog'))
    throw new Error('Expected nine existing offer groups');
  const setId=origin+'/clinical-service-category-vocabulary';
  if(all.has(setId))throw new Error('Taxonomy @id already used');
  graph.push({'@id':setId,'@type':'DefinedTermSet',
    name:labels('دسته‌بندی خدمات بالینی دکتر سعید قزلباش','Dr. Saeed Ghezelbash’s clinical service categories'),
    description:'Dr. Saeed Ghezelbash’s services cover aesthetic consultations and revision, surgical candidacy assessment, botulinum toxin, fillers, thread treatments, skin rejuvenation, hair and scalp care, acne and scar care, and other aesthetic procedures.'});
  const mapped=new Map();
  for(const group of catalogGroups){
    const key=group['@id'].split('#').at(-1),config=categories[key];
    if(!config)throw new Error('Unknown catalog group: '+key);
    const categoryId=origin+'/clinical-service-category-'+key;
    if(all.has(categoryId))throw new Error('Category @id already used: '+categoryId);
    graph.push({'@id':categoryId,'@type':'DefinedTerm',name:structuredClone(group.name),
      termCode:'CSVCAT-'+key.toUpperCase().replace(/-/g,'_'),inDefinedTermSet:ref(setId),
      description:config.description});
    for(const element of values(group.itemListElement)){
      const offer=all.get(id(element.item)),service=sourceServices.get(id(offer?.itemOffered));
      if(!offer || !service || offer.offeredBy?.['@id']!==physicianId ||
          id(service.offers)!==offer['@id'])throw new Error('Broken catalog Offer/Service attribution');
      if(mapped.has(service['@id']))throw new Error('Service assigned to multiple primary categories: '+service['@id']);
      mapped.set(service['@id'],{key,categoryId,offer,config});
    }
  }
  if(mapped.size!==124)throw new Error('Existing catalog does not cover all services');

  // A direct offer URL is added only when the canonical medical page has this
  // very service as its main entity. Merely mentioning surgery or treatment
  // in a comparative/educational page never creates an offer landing URL.
  const directPages=new Map();
  for(const page of graph){
    if(!values(page['@type']).some(t=>['WebPage','MedicalWebPage','ProfilePage'].includes(t)) ||
        typeof page.url!=='string')continue;
    const main=values(page.mainEntity);
    if(main.length!==1)continue;
    const service=sourceServices.get(id(main[0]));
    if(service && service.url===page.url){
      if(directPages.has(service['@id']))throw new Error('Duplicate primary service page');
      directPages.set(service['@id'],page.url);
    }
  }
  let descriptionsAdded=0,serviceTypesAdded=0,categoriesAdded=0,offerUrlsAdded=0;
  for(const service of services){
    const group=mapped.get(service['@id']);
    const en=text(service.name,'en'),fa=text(service.name,'fa');
    if(!en||!fa)throw new Error('Missing bilingual canonical service title: '+service['@id']);
    const family=values(service['@type']);
    if(service.description==null) {
      service.description = service['@id'] === origin+'/free-online-aesthetic-initial-consultation'
        ? labels('دکتر قزلباش در مشاورهٔ آنلاین اولیه و رایگان پزشکی زیبایی، درخواست بیمار را بررسی می‌کند و دربارهٔ گام بعد، از جمله نیاز به معاینهٔ حضوری، راهنمایی می‌دهد.',
            'Dr. Ghezelbash offers a free initial online aesthetic consultation to review the patient’s concern and advise whether an in-person examination is appropriate.')
        : group.config.describe(fa, en);
      descriptionsAdded++;
    }
    if(service.serviceType==null) {
      // Keep the currently authored clinical node type unchanged. The
      // serviceType is a descriptive label, not a new MedicalSpecialty.
      const typePrefix=family.includes('DiagnosticProcedure')?'Clinical assessment':
        family.includes('MedicalTherapy')?'Medical therapy':
        family.includes('MedicalProcedure')?'Medical procedure':'Clinical consultation/service';
      service.serviceType=typePrefix+' — '+group.config.serviceType;
      serviceTypesAdded++;
    }
    const current=values(service.category),ids=new Set(current.map(id));
    // A pre-existing chronic-migraine service has an authored, narrowly
    // scoped SHACL contract that permits only two fixed DCTERMS subjects.
    // Keep its verified authored category, never broaden its subject list.
    const lockedMigraine=service['@id']===origin+'/service-botulinum-toxin-chronic-migraine';
    if(!lockedMigraine && !ids.has(group.categoryId)){
      service.category=[...current,ref(group.categoryId)];
      categoriesAdded++;
    }
    if(!lockedMigraine){
      // The canonical ServiceCategory SHACL shape requires the authored
      // category to also be an explicit DCTERMS subject of the same Service.
      const subjects=values(service['dcterms:subject']);
      if(!subjects.some(x=>id(x)===group.categoryId))
        service['dcterms:subject']=[...subjects,ref(group.categoryId)];
    }
    if(group.offer.url==null && directPages.has(service['@id'])) {
      group.offer.url=directPages.get(service['@id']);
      offerUrlsAdded++;
    }
  }
  if(descriptionsAdded!==118||serviceTypesAdded!==121||categoriesAdded<87||offerUrlsAdded!==8)
    throw new Error('Canonical baseline unexpectedly changed: '+JSON.stringify({descriptionsAdded,serviceTypesAdded,categoriesAdded,offerUrlsAdded}));
  return {descriptionsAdded,serviceTypesAdded,categoriesAdded,offerUrlsAdded,classified:services.length};
}
