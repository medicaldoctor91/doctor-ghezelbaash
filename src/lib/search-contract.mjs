import {mediaPixelQuantity} from './jsonld.mjs';
import {appendHomeDatasetDiscovery} from './home-graph-discovery.mjs';
import {clinicalArticleForPage} from './clinical-attribution.mjs';
import {physicianIdentityIds,resolvePhysicianPractice} from './physician-identity.mjs';

const values=v=>Array.isArray(v)?v:v==null?[]:[v];
const blocked=new Set(['Dataset','DataDownload','DataCatalog','StatisticalVariable','Observation','SoftwareSourceCode','FAQPage']);
const OMIT=Symbol('omit');
const identityKeys=['@id','@type','name','alternateName','description','url','sameAs','identifier'];
const personBoundaryKeys=new Set([...identityKeys,'additionalType','givenName','familyName','additionalName','birthDate','honorificPrefix','jobTitle','disambiguatingDescription','mainEntityOfPage','worksFor','medicalSpecialty','knowsLanguage','nationality','areaServed','affiliation','alumniOf','potentialAction','hasOccupation','hasCredential','skills','knowsAbout','address','geo','telephone','email','practicesAt','workLocation','owns','image']);
const clinicBoundaryKeys=new Set([...identityKeys,'telephone','email','address','geo','openingHoursSpecification','openingHours','hasMap','owner','founder','priceRange','areaServed','image','logo','location','containedInPlace','potentialAction','contactPoint','mainEntityOfPage']);
const imageBoundaryKeys=new Set([...identityKeys,'caption','contentUrl','encodingFormat','width','height','thumbnailUrl','about','creator','publisher','copyrightHolder','copyrightNotice','creditText','license','acquireLicensePage','dateCreated','dateModified','version','keywords','representativeOfPage']);
const credentialBoundaryKeys=new Set([...identityKeys,'credentialCategory','educationalLevel','competencyRequired','recognizedBy','validIn','expires']);
const termBoundaryKeys=new Set([...identityKeys,'termCode','inDefinedTermSet']);
const termSetBoundaryKeys=new Set([...identityKeys,'dateModified']);
const identifierBoundaryKeys=new Set([...identityKeys,'propertyID','value','unitCode','unitText']);
const organizationBoundaryKeys=new Set(identityKeys);
const supportingPageTypes=new Set(['WebPage','MedicalWebPage','ContactPage','ProfilePage','AboutPage']);
function focusedAuthorityBoundary(node,id,primaryPageId){
  if(id===primaryPageId)return structuredClone(node);
  const types=values(node?.['@type']);
  // Supporting identities retain their claims, codes and descriptions without
  // traversing a second evidence, membership or content inventory. The complete
  // relationships remain in the canonical graph and the full homepage graph.
  const keys=types.includes('Person')?personBoundaryKeys
    :types.some(type=>['MedicalClinic','PhysiciansOffice','LocalBusiness'].includes(type))?clinicBoundaryKeys
    :types.includes('ImageObject')?imageBoundaryKeys
    :types.includes('EducationalOccupationalCredential')?credentialBoundaryKeys
    :types.includes('DefinedTerm')?termBoundaryKeys
    :types.includes('DefinedTermSet')?termSetBoundaryKeys
    :types.includes('PropertyValue')?identifierBoundaryKeys
    :types.some(type=>['Organization','EducationalOrganization','CollegeOrUniversity'].includes(type))?organizationBoundaryKeys:null;
  if(!keys)return structuredClone(node);
  return Object.fromEntries(Object.entries(node).filter(([key])=>keys.has(key)).map(([key,value])=>[key,structuredClone(value)]));
}
/** Complete Schema.org reference closure without importing machine infrastructure. */
export function closeSearchReferences(document,{origin,graph,project,primaryPageId=document['@graph'][0]['@id'],visibleQuestionIds,visibleMediaIds,authorityIsScoped=false}) {
  const truth=new Map(graph['@graph'].map(n=>[n['@id'],n]));
  const templates=new Map(document['@graph'].map(n=>[n['@id'],n]));
  const questions=visibleQuestionIds?new Set(visibleQuestionIds):null;
  const answers=questions?new Set([...questions].flatMap(id=>values((truth.get(id)??templates.get(id))?.acceptedAnswer).map(ref=>ref['@id']))):null;
  const media=visibleMediaIds?new Set(visibleMediaIds):null;
  const clips=media?new Set([...media].flatMap(id=>values(truth.get(id)?.hasPart).map(ref=>ref['@id']))):null;
  const selected=new Map(),queue=[];
  function resolve(id){
    if(selected.has(id))return true;
    const authored=truth.get(id),template=templates.get(id),node=template??project(id);
    if(!node||!node['@type']||values(node['@type']).some(t=>blocked.has(t)))return false;
    const types=values(node['@type']);
    if(questions&&types.includes('Question')&&!questions.has(id))return false;
    if(answers&&types.includes('Answer')&&!answers.has(id))return false;
    if(media&&types.includes('VideoObject')&&!media.has(id))return false;
    if(clips&&types.includes('Clip')&&!clips.has(id))return false;
    // The renderer first selects topic-specific credentials and expertise; the
    // support boundary retains those claims while closing their identities.
    let output=authorityIsScoped?structuredClone(node):focusedAuthorityBoundary(node,id,primaryPageId);
    // Apply to preselected pages as well as newly resolved pages. A cited
    // document is a link to its identity, never a copy of its clinical corpus.
    // ProfilePage still requires its subject; keep that edge to the physician.
    if(id!==primaryPageId&&(types.some(type=>supportingPageTypes.has(type))||id.endsWith('#webpage')||id===origin+'/webpage')) {
      const keys=['@id','@type','url','name','inLanguage','author','publisher','identifier','dateModified'];
      if(types.includes('ProfilePage'))keys.push('mainEntity');
      output=Object.fromEntries(keys.filter(k=>k in output).map(k=>[k,output[k]]));
    }
    selected.set(id,output);queue.push(output);return true;
  }
  function clean(value){
    if(Array.isArray(value)){const out=value.map(clean).filter(v=>v!==OMIT);return out.length?out:OMIT;}
    if(!value||typeof value!=='object')return value;
    if(Object.keys(value).length===1&&value['@id']?.startsWith(origin+'/')&&!resolve(value['@id']))return OMIT;
    const out={};for(const [key,entry] of Object.entries(value)){const v=key==='@id'?entry:clean(entry);if(v!==OMIT)out[key]=v;}return out;
  }
  resolve(primaryPageId);
  // Visible questions and media are route content roots, even when no
  // supporting physician inventory happens to link back to them.
  for(const id of questions??[])resolve(id);
  for(const id of media??[])resolve(id);
  const practice=resolvePhysicianPractice(graph,{origin});
  resolve(physicianIdentityIds(origin).personId);
  if(practice)resolve(practice['@id']);
  for(let i=0;i<queue.length;i++) {
    const node=queue[i],cleaned=clean(node);
    for(const key of Object.keys(node))delete node[key];Object.assign(node,cleaned);
  }
  // A focused clinical topic needs one direction of its content relationship.
  // Keep every page/question's explicit about edge; do not also re-expand that
  // same content through the procedure's reciprocal subjectOf index.
  if(!authorityIsScoped)for(const node of selected.values()) {
    if(!values(node['@type']).some(type=>['MedicalProcedure','Service'].includes(type))||!node.subjectOf)continue;
    const kept=values(node.subjectOf).filter(ref=>{
      const target=selected.get(typeof ref==='string'?ref:ref?.['@id']);
      return !values(target?.about).some(about=>(typeof about==='string'?about:about?.['@id'])===node['@id']);
    });
    if(kept.length)node.subjectOf=Array.isArray(node.subjectOf)?kept:kept[0];else delete node.subjectOf;
  }
  document['@graph']=[...selected.values()];return document;
}

const searchIdentity=['@id','@type','name','alternateName','description','url','sameAs','identifier'];
const searchPage=[...searchIdentity,'inLanguage','dateCreated','dateModified','lastReviewed','author','publisher','reviewedBy','mainEntity','about','isPartOf','breadcrumb','primaryImageOfPage'];
// The complete canonical graph preserves Person.affiliation and reciprocal Organization.member.
// The bounded, non-canonical Search view omits this redundant high-cardinality array.
const searchPerson=[...searchIdentity,'additionalType','givenName','familyName','additionalName','birthDate','honorificPrefix','jobTitle','disambiguatingDescription','knowsLanguage','nationality','areaServed','alumniOf','hasOccupation','hasCredential','medicalSpecialty','address','geo','telephone','email','practicesAt','owns','image'];
const profileTopics=['skill-botulinum-toxin-injection','skill-dermal-filler-injection','skill-subcision','skill-thread-lifting','skill-hyaluronidase-filler-revision-complication-management'];
const searchClinic=[...searchIdentity,'telephone','email','address','geo','openingHoursSpecification','openingHours','hasMap','areaServed','image','logo','location','containedInPlace','contactPoint'];
const searchImage=[...searchIdentity.filter(key=>key!=='description'),'caption','contentUrl','encodingFormat','width','height','thumbnailUrl','creator','copyrightNotice','creditText','license','acquireLicensePage','dateCreated','dateModified','representativeOfPage'];
const searchVideo=[...searchImage,'description','publisher','copyrightHolder','about','uploadDate','duration','embedUrl','inLanguage','hasPart'];
const searchArticle=['@id','@type','url','headline','description','inLanguage','datePublished','dateModified','author','publisher','image','about','hasPart','mainEntityOfPage','citation'];
const searchQuestion=[...searchIdentity,'acceptedAnswer','answerCount','about','inLanguage'];
const searchAnswer=[...searchIdentity,'text','author','about','inLanguage'];
const searchLeaf=[...searchIdentity,'propertyID','value','unitCode','unitText','termCode','inDefinedTermSet','credentialCategory','educationalLevel','competencyRequired','recognizedBy','validIn','expires','roleName','hasOccupation','streetAddress','addressLocality','addressRegion','addressCountry','postalCode','latitude','longitude','dayOfWeek','opens','closes','validFrom','validThrough','contactType','availableLanguage','telephone','email','containedInPlace'];
const searchTopic=[...searchIdentity,'about','mainEntity','medicalSpecialty','procedureType','bodyLocation','howPerformed','preparation','followup','status','medicineSystem'];
const searchService=[...searchTopic,'serviceType','provider','availableChannel','areaServed'];
const searchChannel=[...searchIdentity,'serviceLocation','serviceUrl','servicePhone','availableLanguage'];

/**
 * Publish a page's Search surface without recursively importing the knowledge
 * graph. Canonical claims remain in graph.jsonld and the preserved home data.
 * Inverse inventories are deliberately absent here. Media attribution points
 * to the physician, while the physician's image uses the actual file URL;
 * these are both Schema.org forms and do not create image/creator cycles.
 */
function validRecordedDate(value) {
  return typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)&&
    Number.isFinite(Date.parse(value+'T00:00:00Z'))&&
    new Date(value+'T00:00:00Z').toISOString().slice(0,10)===value;
}

function recordedMarkupTimestamp(value) {
  if(typeof value!=='string'||
      !/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d{2}:[0-5]\d)$/.test(value)||
      !validRecordedDate(value.slice(0,10))||
      !Number.isFinite(Date.parse(value)))throw new Error('Markup modification requires a recorded timestamp with timezone');
  return value;
}

/**
 * A document's later content edit must survive an earlier shared markup edit.
 * Keep the recorded lexical precision and timezone: calendar dates never gain
 * an invented hour. Markup timestamps do not relabel review or publication.
 */
export function latestRecordedModification(documentValue,markupModifiedAt) {
  const markup=recordedMarkupTimestamp(markupModifiedAt);
  const document=documentValue&&typeof documentValue==='object'?documentValue['@value']:documentValue;
  if(document==null)return markup;
  if(validRecordedDate(document))return document>markup.slice(0,10)?document:markup;
  const timestamp=recordedMarkupTimestamp(document);
  return Date.parse(timestamp)>Date.parse(markup)?timestamp:markup;
}

export function projectBoundedSearchDocument(document,{graph,primaryPageId,language='fa-IR',visibleQuestionIds=[],visibleMediaIds=[],pagePurpose,visibleImageUrls=[]}={}) {
  const truth=new Map(graph['@graph'].map(node=>[node['@id'],node]));
  const source=new Map([...truth,...document['@graph'].map(node=>[node['@id'],node])]);
  function indexInline(value){
    if(Array.isArray(value)){for(const item of value)indexInline(item);return;}
    if(!value||typeof value!=='object')return;
    if(value['@id']&&value['@type']&&!source.has(value['@id']))source.set(value['@id'],value);
    for(const child of Object.values(value))indexInline(child);
  }
  indexInline(graph['@graph']);indexInline(document['@graph']);
  let primary=source.get(primaryPageId);
  if(!primary)throw new Error('Search projection requires its primary page');
  const authoredPrimary=truth.get(primaryPageId);
  if(authoredPrimary?.mainEntity) {
    primary={...primary,mainEntity:authoredPrimary.mainEntity};
    if(pagePurpose==='professional-biography')primary['@type']=authoredPrimary['@type'];
    source.set(primaryPageId,primary);
  }
  const origin=new URL(primary['@id']).origin;
  const physicianId=origin+'/#saeed-ghezelbash';
  const physician=source.get(physicianId);
  const practice=resolvePhysicianPractice(graph,{origin});
  const clinic=practice&&source.get(practice['@id']);
  // Only the dedicated practice page publishes both directions of this relationship.
  // Source these additional facts from the canonical graph, not page overrides.
  const clinicPage=Boolean(clinic&&primaryPageId===practice['@id']+'#webpage'&&primary.mainEntity?.['@id']===practice['@id']);
  const home=values(primary['@type']).includes('ProfilePage')&&primary.url===origin+'/';
  const physicianProfile=values(primary['@type']).includes('ProfilePage')&&primary.mainEntity?.['@id']===physicianId;
  const topicIds=new Set([...values(primary.mainEntity),...values(primary.about)].map(ref=>ref?.['@id']).filter(Boolean));
  const serviceIds=new Set([...values((authoredPrimary??primary).mainEntity),...values((authoredPrimary??primary).about)]
    .map(ref=>ref?.['@id']).filter(id=>values(source.get(id)?.['@type']).includes('Service')));
  // MedicalWebPage describes the document; Article describes its authored
  // clinical guide. Only the reviewed route purpose enables this publication
  // wrapper. A clinic, a video or an access/contact page must not be retyped as
  // an article merely because it is the existing page's mainEntity.
  let secondaryArticleId;
  if(pagePurpose==='clinical-guide') {
    const profileSubject=values(primary.mainEntity).some(ref=>values(source.get(ref?.['@id'])?.['@type'])
      .some(type=>['Person','LocalBusiness','MedicalClinic','PhysiciansOffice','VideoObject'].includes(type)));
    if(home||profileSubject||!values(primary['@type']).includes('MedicalWebPage')||typeof primary.url!=='string')
      throw new Error('Clinical Article requires its reviewed MedicalWebPage');
    const articleId=primary.url+'#article';
    const authoredArticle=truth.get(articleId);
    const content=values(primary.mainEntity).filter(ref=>values(source.get(ref?.['@id'])?.['@type'])
      .some(type=>['WebPageElement','Question','Answer'].includes(type)));
    const article=authoredArticle?structuredClone(authoredArticle):clinicalArticleForPage(primary,content);
    // A terminal URL in the bounded projection avoids recursively framing the
    // page through its primary Article. The full graph retains the named edge.
    if (article.mainEntityOfPage) article.mainEntityOfPage = primary.url;
    article.inLanguage??=language;
    // Keep the Article's content date from the canonical graph. A renderer
    // or markup release does not establish a newer edit to that Article.
    // These URLs come from images actually present in this route's article.
    // The physician's portrait/logo is not an editorial-image fallback, and
    // publication dates are never inferred from review or build timestamps.
    const images=[...new Set(visibleImageUrls)];
    if(images.length)article.image=images;
    source.set(articleId,article);
    if(authoredArticle&&values(source.get(primary.mainEntity?.['@id'])?.['@type']).includes('Service')) {
      secondaryArticleId=articleId;
      const articleTopics=new Set(values(article.about).map(ref=>ref?.['@id']));
      const pageTopics=values(primary.about).filter(ref=>!articleTopics.has(ref?.['@id']));
      primary={...primary,about:pageTopics,hasPart:{'@id':articleId}};
    } else {
      primary={...primary,mainEntity:{'@id':articleId}};
    }
    source.set(primaryPageId,primary);
  }
  const selected=new Map(),queue=[];
  const leafTypes=new Set(['PostalAddress','GeoCoordinates','OpeningHoursSpecification','ContactPoint','Country','City','State','AdministrativeArea','Place','EducationalOccupationalCredential','Certification','DefinedTerm','DefinedTermSet','PropertyValue','QuantitativeValue','Occupation','Role','Organization','EducationalOrganization','CollegeOrUniversity']);
  const namedText=new Set(['name','headline','description','caption','givenName','familyName','additionalName','honorificPrefix','jobTitle','roleName','disambiguatingDescription']);
  function normalized(value,key){
    if(Array.isArray(value)) {
      if(namedText.has(key)&&value.some(item=>item&&typeof item==='object'&&'@language' in item))return truthText(value,language);
      const result=value.map(item=>normalized(item,key)).filter(item=>item!==OMIT);
      return result.length?result:OMIT;
    }
    if(!value||typeof value!=='object')return value;
    if('@value' in value)return value['@value'];
    if(value['@id']) {
      if(key==='item')return {'@id':value['@id']};
      // Keep external citations as links, including external pages described
      // elsewhere in the canonical graph as evidence sources.
      if(key==='citation'&&!value['@id'].startsWith(origin+'/'))return {'@id':value['@id']};
      const target=source.get(value['@id']);
      if(!target) {
        if(value['@id'].startsWith(origin+'/'))throw new Error('Unresolved local Search entity: '+value['@id']);
        return structuredClone(value);
      }
      // A cited page remains a URL in the canonical graph. Importing a second
      // ProfilePage into a clinical page misstates that document's focus.
      if(value['@id']!==primaryPageId&&values(target['@type']).some(type=>supportingPageTypes.has(type)))return OMIT;
      if(!resolve(value['@id']))return OMIT;
      return {'@id':value['@id']};
    }
    const result={};
    for(const [child,entry]of Object.entries(value)){const item=normalized(entry,child);if(item!==OMIT)result[child]=item;}
    return result;
  }
  function imageUrls(value){
    const urls=values(value).map(ref=>typeof ref==='string'?ref:source.get(ref?.['@id'])?.contentUrl).filter(url=>typeof url==='string');
    for(const ref of values(value))if(ref?.['@id'])resolve(ref['@id']);
    return Array.isArray(value)?urls:urls[0]??OMIT;
  }
  function resolve(id){
    if(selected.has(id))return true;
    const authored=truth.get(id);
    const node=values(authored?.['@type']).some(type=>['Service','ServiceChannel'].includes(type))?authored:source.get(id);
    let types=values(node?.['@type']);
    if(!node||!types.length||types.some(type=>blocked.has(type)))return false;
    // A treatment mentioned only as a topic in an FAQ, video or comparison
    // does not turn the route into an offer for that treatment. Keep its
    // medical type without importing a second service and provider inventory.
    const isTopicOnly=types.includes('Service')&&types.length>1&&!serviceIds.has(id);
    if(isTopicOnly)types=types.filter(type=>type!=='Service');
    let keys;
    if(id===primaryPageId)keys=secondaryArticleId?[...searchPage,'hasPart']:searchPage;
    else if(id===physicianId)keys=clinicPage?[...searchPerson,'workLocation']:searchPerson;
    else if(node===clinic)keys=clinicPage?[...searchClinic,'founder','owner','mainEntityOfPage']:searchClinic;
    else if(types.includes('Article'))keys=searchArticle;
    else if(types.includes('Service'))keys=id===primary.mainEntity?.['@id']?[...searchService,'offers']:searchService;
    // The exact offer resolves here without cycling back to its service or physician.
    else if(types.includes('Offer'))keys=['@id','@type','businessFunction'];
    else if(types.includes('ServiceChannel'))keys=searchChannel;
    else if(types.includes('ImageObject'))keys=searchImage;
    else if(types.includes('VideoObject'))keys=searchVideo;
    else if(types.includes('MediaObject'))keys=[...searchIdentity,'contentUrl','encodingFormat','inLanguage'];
    else if(types.includes('Clip'))keys=[...searchIdentity,'startOffset','endOffset'];
    else if(types.includes('Question'))keys=searchQuestion;
    else if(types.includes('Answer'))keys=searchAnswer;
    else if(types.includes('BreadcrumbList'))keys=['@id','@type','itemListElement'];
    else if(types.includes('WebSite'))keys=[...searchIdentity,'inLanguage','publisher'];
    else if(types.some(type=>leafTypes.has(type)))keys=searchLeaf;
    else keys=topicIds.has(id)?searchTopic:searchIdentity;
    const output={};selected.set(id,output);
    queue.push({node:isTopicOnly?{...node,'@type':types.length===1?types[0]:types}:node,output,keys});
    return true;
  }
  resolve(primaryPageId);
  if(physician)resolve(physicianId);
  if(clinic)resolve(clinic['@id']);
  // Homepage is the physician profile; detailed questions and watch markup
  // belong to their focused public pages. Its complete data stays inline.
  if(!home)for(const id of [...visibleQuestionIds,...visibleMediaIds])resolve(id);
  for(let i=0;i<queue.length;i++) {
    const {node,output,keys}=queue[i];
    for(const key of keys) {
      const canonicalRelationship=clinicPage&&((node['@id']===physicianId&&key==='workLocation')||
        (node['@id']===practice['@id']&&['founder','owner','mainEntityOfPage'].includes(key)));
      const value=canonicalRelationship?truth.get(node['@id'])?.[key]:node[key];
      if(value===undefined)continue;
      // Google's ProfilePage dates require DateTime. A recorded calendar date
      // remains authoritative in the canonical graph; never invent its hour.
      if(home&&node['@id']===primaryPageId&&['dateCreated','dateModified'].includes(key)&&
          /^\d{4}-\d{2}-\d{2}$/.test(node[key]?.['@value']??node[key]))continue;
      let item;
      if(key==='@id'||key==='@type')item=structuredClone(node[key]);
      // Keep the clinical ownership claim without importing the separately
      // described software/data project into the physician profile surface.
      else if(key==='owns'&&node['@id']===physicianId)item=values(node[key]).filter(ref=>ref?.['@id']===clinic?.['@id']).map(ref=>normalized(ref,key));
      // The focused document uses the plain Schema.org context. Preserve the
      // physician's identity links as RDF resources in that representation.
      else if(key==='sameAs'&&!home&&node['@id']===physicianId)
        item=values(value).map(reference=>typeof reference==='string'?{'@id':reference}:structuredClone(reference));
      // This service is already a direct route subject. Repeating it from each
      // question and answer expands the same provider and practice many times.
      else if(key==='about'&&values(node['@type']).some(type=>['Question','Answer'].includes(type))) {
        const original=values(node[key]);
        const contextual=original.filter(ref=>!serviceIds.has(ref?.['@id']));
        item=contextual.length===original.length?normalized(node[key],key)
          :normalized(Array.isArray(node[key])?contextual:contextual[0]??[],key);
      }
      else if((key==='image'||key==='logo')&&(node['@id']===physicianId||node===clinic))item=imageUrls(node[key]);
      else if(!home&&(key==='width'||key==='height'))item=mediaPixelQuantity(value,source)??normalized(value,key);
      else if((key==='width'||key==='height')&&node[key]?.['@id'])item=node[key].value??source.get(node[key]['@id'])?.value??OMIT;
      else item=normalized(value,key);
      // Google's LocalBusiness projection expects numeric coordinates. Preserve
      // the canonical RDF decimal literals and change only this Search surface.
      if(node['@id']===practice?.geo?.['@id']&&['latitude','longitude'].includes(key)&&item!==OMIT) {
        const number=typeof item==='number'?item:typeof item==='string'&&item.trim()!==''?Number(item):NaN;
        if(!Number.isFinite(number)||Math.abs(number)>(key==='latitude'?90:180))
          throw new Error('Invalid canonical practice coordinate: '+key);
        item=number;
      }
      if(item!==OMIT)output[key]=item;
    }
    // The last chapter may end implicitly at the video's recorded duration.
    // Expose that existing boundary for Google's recommended Clip.endOffset;
    // preserve explicit chapter ends and the canonical scientific data.
    if(values(node['@type']).includes('Clip')&&node.endOffset==null) {
      const parent=source.get(node.isPartOf?.['@id']);
      const duration=typeof parent?.duration==='string'&&
        /^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$/.exec(parent.duration);
      const seconds=duration&&duration.slice(1).some(Boolean)
        ?Number(duration[1]??0)*3600+Number(duration[2]??0)*60+Number(duration[3]??0):NaN;
      if(values(parent?.['@type']).includes('VideoObject')&&
          values(parent.hasPart).at(-1)?.['@id']===node['@id']&&
          Number.isFinite(node.startOffset)&&Number.isFinite(seconds)&&seconds>node.startOffset)
        output.endOffset=seconds;
    }
    if(physicianProfile&&node['@id']===physicianId) {
      // Publish a concise set of labels from the canonical topics without
      // importing the full clinical graph into either profile page.
      const known=new Set(values(truth.get(physicianId)?.knowsAbout).map(topic=>topic?.['@id']??topic));
      const topics=profileTopics.map(slug=>origin+'/'+slug).filter(id=>known.has(id))
        .map(id=>truthText(truth.get(id)?.name,language)).filter(Boolean);
      if(topics.length)output.knowsAbout=topics;
    }
  }
  const result={'@context':'https://schema.org','@graph':[...selected.values()]};
  assertBoundedSearchDocument(result);
  if(home&&new TextEncoder().encode(JSON.stringify(result)).length>38000)throw new Error('Homepage Search markup exceeds the crawler-prefix budget');
  return result;
}

/** Deterministic homepage entry point also used by the release verifier. */
export function projectHomeSearchGraph(graph,origin='https://www.ghezelbaash.ir',{profileModifiedAt}={}) {
  const projected=projectBoundedSearchDocument(graph,{graph,primaryPageId:origin+'/webpage'});
  if(profileModifiedAt!==undefined) {
    const primaryPageId=origin+'/webpage';
    const authored=graph['@graph'].find(node=>node['@id']===primaryPageId);
    const page=projected['@graph'].find(node=>node['@id']===primaryPageId);
    const latest=latestRecordedModification(authored?.dateModified,profileModifiedAt);
    // Google ProfilePage's optional dates require DateTime. If the latest
    // authored edit has calendar precision, omit it rather than invent a time
    // or present an older markup correction as the latest document change.
    if(validRecordedDate(latest))delete page.dateModified;else page.dateModified=latest;
  }
  const result=appendHomeDatasetDiscovery(projected,graph,origin);
  assertBoundedSearchDocument(result);
  if(new TextEncoder().encode(JSON.stringify(result)).length>38000)
    throw new Error('Homepage Search markup exceeds the crawler-prefix budget');
  return result;
}

/** Reject unexpected identifier cycles and excessive per-path tree expansion.
 * The dedicated practice page may retain its canonical owner/founder and mainEntityOfPage backlinks.
 * These exact bare references count as terminal references for expansion only;
 * the published JSON-LD still contains the complete named edges.
 */
export function assertBoundedSearchDocument(document,{maxNodes=256,maxExpandedObjects=4096,maxDepth=12}={}) {
  const nodes=document['@graph'];
  if(!Array.isArray(nodes)||!nodes.length||nodes.length>maxNodes)throw new Error('Search graph node budget exceeded');
  const byId=new Map(nodes.map(node=>[node['@id'],node]));
  if(byId.size!==nodes.length)throw new Error('Duplicate Search entity identifier');
  const rootId=nodes[0]['@id'];
  const origin=new URL(rootId).origin;
  const {personId,practiceId}=physicianIdentityIds(origin);
  const practicePage=rootId===practiceId+'#webpage'&&
    nodes[0].mainEntity?.['@id']===practiceId&&
    Boolean(resolvePhysicianPractice(document,{origin}));
  // Each answer can repeat the already present physician identity. Keep the
  // original budget for the rest of the graph and bound the full expansion.
  const maxWithAnswerAuthors=2*maxExpandedObjects;
  const edges=new Map();
  function refs(value,out,answerAuthor){
    if(Array.isArray(value)){for(const item of value)refs(item,out,answerAuthor);return;}
    if(!value||typeof value!=='object')return;
    if(value['@id']) {
      if(byId.has(value['@id']))out.push({target:value['@id'],answerAuthor:answerAuthor&&value['@id']===personId});
      else if(value['@id'].startsWith(origin+'/'))throw new Error('Unresolved local Search entity: '+value['@id']);
    }
    for(const [key,item]of Object.entries(value)){
      if(key==='@id'||key==='@type')continue;
      if(key==='item'&&value['@type']==='ListItem'&&item?.['@id']&&Object.keys(item).length===1)continue;
      refs(item,out,false);
    }
  }
  for(const node of nodes){
    const out=[],answer=values(node['@type']).includes('Answer');
    for(const [key,item]of Object.entries(node))if(key!=='@id'&&key!=='@type') {
      const reciprocalTarget=practicePage&&node['@id']===practiceId
        ? ['founder','owner'].includes(key)?personId:key==='mainEntityOfPage'?rootId:null
        : null;
      const reciprocal=reciprocalTarget&&values(item).length>0&&values(item).every(ref=>ref&&typeof ref==='object'&&
          Object.keys(ref).length===1&&ref['@id']===reciprocalTarget&&byId.has(reciprocalTarget));
      if(reciprocal)for(const ref of values(item))out.push({target:ref['@id'],terminal:true});
      else refs(item,out,answer&&key==='author');
    }
    edges.set(node['@id'],out);
  }
  const memo=new Map(),active=new Set();
  function expanded(id){
    if(active.has(id))throw new Error('Cyclic Search entity reference: '+[...active,id].join(' -> '));
    if(memo.has(id))return memo.get(id);
    active.add(id);let count=1,baseCount=1,height=0;
    for(const {target,answerAuthor,terminal} of edges.get(id)){
      const child=terminal?{count:1,baseCount:1,height:0}:expanded(target);
      count+=child.count;
      if(!answerAuthor)baseCount+=child.baseCount;
      height=Math.max(height,child.height+1);
      if(baseCount>maxExpandedObjects||count>maxWithAnswerAuthors)throw new Error('Search graph expansion budget exceeded: '+rootId);
    }
    if(height>maxDepth)throw new Error('Search graph depth budget exceeded');
    const result={count,baseCount,height};active.delete(id);memo.set(id,result);return result;
  }
  let total=0,baseTotal=0,height=0;
  for(const id of byId.keys()){
    const result=expanded(id);
    total+=result.count;baseTotal+=result.baseCount;
    height=Math.max(height,result.height);
    if(baseTotal>maxExpandedObjects||total>maxWithAnswerAuthors)throw new Error('Search graph expansion budget exceeded: '+rootId);
  }
  return {nodes:nodes.length,expandedObjects:total,maxDepth:height};
}

const escape=v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
export function truthText(value,language='fa-IR'){
  if(typeof value==='string')return value;
  const vs=values(value),base=language.split('-')[0];
  const item=vs.find(v=>v?.['@language']===language)||vs.find(v=>v?.['@language']===base)||vs[0];
  return item?.['@value']??item??'';
}
export function renderMedicalTrust(page,graph,language='fa-IR') {
  if(!values(page['@type']).includes('MedicalWebPage'))return '';
  const byId=new Map(graph['@graph'].map(n=>[n['@id'],n]));
  const labels=language.startsWith('en')?['Author','Medical reviewer','Last reviewed','Last meaningful update']:language.startsWith('ar')?['المؤلف','المراجع الطبي','آخر مراجعة','آخر تحديث للمحتوى']:language.startsWith('ckb')?['نووسەر','پێداچوونەوەی پزیشکی','دوا پێداچوونەوە','دوا نوێکردنەوەی ناوەڕۆک']:['نویسنده','بازبین پزشکی','آخرین بازبینی پزشکی','آخرین به‌روزرسانی محتوایی'];
  const parts=[];
  for(const [i,key] of ['author','reviewedBy','lastReviewed','dateModified'].entries()){
    const value=page[key];if(!value)continue;
    const id=values(value)[0]?.['@id'];
    const display=id?truthText(byId.get(id)?.name,language):truthText(value,language);
    if(!display)continue;
    const content=id?`<a href="${escape(byId.get(id)?.url??id)}"${key==='author'?' rel="author"':''}>${escape(display)}</a>`:`<time datetime="${escape(display)}">${escape(display)}</time>`;
    parts.push(`<span data-trust-property="${key}"${id?` data-entity-id="${escape(id)}"`:''}>${labels[i]}: ${content}</span>`);
  }
  return parts.length?`<div class="medical-trust" data-medical-trust="${escape(page['@id'])}">${parts.join(' · ')}</div>`:'';
}
