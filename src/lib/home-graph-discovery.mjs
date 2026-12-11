import {resolvePhysicianPractice} from './physician-identity.mjs';

const values=value=>Array.isArray(value)?value:value==null?[]:[value];
const escape=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
const persianName=node=>values(node?.name).find(name=>name?.['@language']==='fa')?.['@value'];
const select=(node,keys)=>Object.fromEntries(keys.filter(key=>Object.hasOwn(node,key)).map(key=>[key,node[key]]));
const literal=value=>value?.['@value']??value;

function canonicalDataset(canonical,origin) {
  const dataset=canonical.get(origin+'/graph.jsonld/dataset');
  const download=canonical.get(origin+'/graph.jsonld/download');
  if(!values(dataset?.['@type']).includes('Dataset')||!values(download?.['@type']).includes('DataDownload'))
    throw new Error('Homepage graph discovery requires the canonical Dataset and DataDownload');
  if(typeof dataset.name!=='string'||!dataset.name.trim()||typeof dataset.description!=='string')
    throw new Error('Homepage Dataset discovery requires its authored name and description');
  if(download.contentUrl!==origin+'/graph.jsonld'||download.encodingFormat!=='application/ld+json')
    throw new Error('Homepage Dataset discovery must link the canonical JSON-LD download');
  if(typeof dataset.license!=='string'||!dataset.license.startsWith('https://'))
    throw new Error('Homepage Dataset discovery requires its authored license URL');
  return {dataset,download};
}

/** Preserve the bounded Dataset projection used by the previous winner and archived checks. */
export function appendHomeDatasetDiscovery(document,graph,origin) {
  const canonical=new Map(graph['@graph'].map(node=>[node['@id'],node]));
  const {dataset,download}=canonicalDataset(canonical,origin);
  const description=dataset.description.match(/^.{50,}?[.!?](?:\s|$)/su)?.[0].trim();
  if(!description||description.length>5000)
    throw new Error('Homepage Dataset discovery requires a complete authored description sentence');
  if(dataset.creator?.['@id']!==origin+'/#saeed-ghezelbash'||
      !document['@graph'].some(node=>node['@id']===dataset.creator['@id']))
    throw new Error('Homepage Dataset discovery requires the existing physician creator');
  if(document['@graph'].some(node=>node['@id']===dataset['@id']))
    throw new Error('Duplicate homepage Dataset discovery identity');
  return {...document,'@graph':[...document['@graph'],{
    '@id':dataset['@id'],'@type':'Dataset',name:dataset.name,description,
    creator:structuredClone(dataset.creator),license:dataset.license,
    distribution:{'@type':'DataDownload',contentUrl:download.contentUrl,encodingFormat:download.encodingFormat},
  }]};
}

/** Point the active profile to the exact full-graph dataset and download. */
function projectHomeDataset(canonical,origin,physician) {
  const {dataset,download}=canonicalDataset(canonical,origin);
  if(dataset.description.length<50||dataset.description.length>5000||dataset.url!==origin+'/')
    throw new Error('Homepage Dataset discovery requires its complete description and local landing URL');
  if(!values(dataset.distribution).some(ref=>ref['@id']===download['@id']))
    throw new Error('Homepage Dataset discovery requires the canonical distribution relationship');
  if(dataset.creator?.['@id']!==physician['@id']||
      !values(physician.subjectOf).some(ref=>ref['@id']===dataset['@id']))
    throw new Error('Homepage Dataset discovery requires the existing physician and dataset relationship');
  return {
    '@id':dataset['@id'],'@type':'Dataset',name:dataset.name,description:dataset.description,
    url:dataset.url,creator:dataset.creator,license:dataset.license,
    distribution:{
      '@id':download['@id'],'@type':'DataDownload',
      contentUrl:download.contentUrl,encodingFormat:download.encodingFormat,
    },
  };
}

/** Publish the established physician, practice, and website identities in one Search document. */
export function projectHomeProfileJsonld(graph,origin) {
  const canonical=new Map(graph['@graph'].map(node=>[node['@id'],node]));
  const home=canonical.get(origin+'/webpage');
  const physician=canonical.get(home?.mainEntity?.['@id']);
  const website=canonical.get(home?.isPartOf?.['@id']);
  const clinic=resolvePhysicianPractice(graph,{origin});
  const address=canonical.get(clinic?.address?.['@id']);
  const portrait=canonical.get(origin+'/image-saeed-ghezelbash-portrait-master');
  const physicianName=persianName(physician), clinicName=persianName(clinic);
  if(!physicianName||!clinicName||!address||!portrait?.contentUrl||
      !values(physician.image).some(ref=>ref['@id']===portrait['@id'])||
      clinic.owner?.['@id']!==physician['@id']||
      !values(physician.owns).some(ref=>ref['@id']===clinic['@id'])||
      !values(physician.workLocation).some(ref=>ref['@id']===clinic['@id']))
    throw new Error('Homepage JSON-LD requires the canonical physician, portrait, and owned practice');
  if(website?.['@type']!=='WebSite'||!website.name||website.url!==home.url||
      website.publisher?.['@id']!==physician['@id'])
    throw new Error('Homepage JSON-LD requires the canonical site published by the physician');
  const alternateName=['Mohammad Saeed Ghezelbash','Saeed Ghezelbash']
    .filter(name=>values(physician.alternateName).includes(name));
  const sameAs=['membersearch.irimc.org','orcid.org','www.wikidata.org'].map(host=>
    values(physician.sameAs).find(url=>new URL(url).hostname===host));
  if(alternateName.length!==2||!sameAs.every(Boolean))
    throw new Error('Homepage JSON-LD requires the authored names and registry, ORCID, and Wikidata identities');
  return {
    '@context':'https://schema.org',
    '@type':'ProfilePage','@id':home['@id'],url:home.url,
    isPartOf:{
      '@id':website['@id'],'@type':'WebSite',name:website.name,url:website.url,
      alternateName:website.alternateName,publisher:website.publisher,
    },
    mainEntity:{
      '@type':'Person','@id':physician['@id'],name:physicianName,url:physician.url,
      alternateName,image:portrait.contentUrl,sameAs,owns:{'@id':clinic['@id']},
      workLocation:{
        '@id':clinic['@id'],'@type':clinic['@type'],name:clinicName,url:clinic.url,
        telephone:clinic.telephone,owner:clinic.owner,
        address:{
          '@id':address['@id'],'@type':'PostalAddress',streetAddress:address.streetAddress,
          addressLocality:address.addressLocality,addressRegion:address.addressRegion,
          postalCode:address.postalCode,addressCountry:address.addressCountry,
        },
      },
      subjectOf:projectHomeDataset(canonical,origin,physician),
    },
  };
}

/**
 * Include canonical descriptions, identifiers and public downloads that
 * describe this profile. Clinical and off-page inventories stay with their own
 * focused pages and the complete RDF distribution.
 */
export function projectExpandedHomeProfileJsonld(graph,origin,links) {
  const profile=projectHomeProfileJsonld(graph,origin);
  const byId=new Map(graph['@graph'].map(node=>[node['@id'],node]));
  const {mainEntity:person,isPartOf:site}=profile;
  const {workLocation:practice,subjectOf:dataset}=person;
  const home=byId.get(profile['@id']);
  const physician=byId.get(person['@id']);
  const clinic=byId.get(practice['@id']);
  const canonicalSite=byId.get(site['@id']);
  const canonicalDataset=byId.get(dataset['@id']);
  const resolve=refs=>values(refs).map(ref=>byId.get(ref['@id'])).filter(Boolean);
  const propertyValues=refs=>resolve(refs).filter(node=>node['@type']==='PropertyValue')
    .map(node=>select(node,['@id','@type','name','propertyID','value','url']));
  const isLinked=url=>typeof url==='string'&&links.has(new URL(url,origin).href);

  Object.assign(profile,select(home,['name','description','inLanguage']));
  if(['xsd:dateTime','http://www.w3.org/2001/XMLSchema#dateTime'].includes(home.dateModified?.['@type']))
    profile.dateModified=literal(home.dateModified);
  Object.assign(site,select(canonicalSite,['inLanguage']));
  for(const key of ['givenName','familyName','honorificPrefix','jobTitle']){
    const value=values(physician[key]).find(entry=>entry?.['@language']==='fa');
    if(value)person[key]=value['@value'];
  }
  Object.assign(person,{
    alternateName:[...new Set([...person.alternateName,...physician.alternateName])],
    sameAs:[...new Set([...person.sameAs,...physician.sameAs])],
    description:home.description,
    knowsLanguage:physician.knowsLanguage,
    identifier:propertyValues(physician.identifier),
  });
  const md=resolve(physician.hasCredential).find(node=>node['@id']===origin+'/credential-doctor-of-medicine');
  if(md)person.hasCredential={'@id':md['@id'],'@type':md['@type'],name:persianName(md)};

  const geo=byId.get(clinic.geo?.['@id']);
  const latitude=Number(literal(geo?.latitude)), longitude=Number(literal(geo?.longitude));
  if(!Number.isFinite(latitude)||Math.abs(latitude)>90||!Number.isFinite(longitude)||Math.abs(longitude)>180)
    throw new Error('Invalid canonical practice coordinates');
  Object.assign(practice,select(clinic,['email','openingHours']),{
    geo:{'@id':geo['@id'],'@type':geo['@type'],latitude,longitude},
    openingHoursSpecification:resolve(clinic.openingHoursSpecification)
      .map(node=>select(node,['@id','@type','dayOfWeek','opens','closes'])),
    hasMap:values(clinic.hasMap).filter(isLinked),
    identifier:propertyValues(clinic.identifier),
  });

  const graphDownload=dataset.distribution;
  Object.assign(dataset,select(canonicalDataset,['version','isAccessibleForFree','alternateName','inLanguage']));
  dataset.distribution=[graphDownload,...resolve(canonicalDataset.distribution)
    .filter(node=>node['@id']!==graphDownload['@id']&&values(node['@type']).includes('DataDownload')&&
      typeof node.contentUrl==='string'&&node.contentUrl.startsWith(origin+'/')&&
      typeof node.encodingFormat==='string'&&isLinked(node.contentUrl))
    .map(node=>({...select(node,['@id','name','contentUrl','encodingFormat']),'@type':'DataDownload'}))];

  profile.mentions=graph['@graph'].filter(node=>
    values(node['@type']).includes('ScholarlyArticle')&&values(node.author).some(author=>author['@id']===person['@id'])&&
    values(node.sameAs).some(url=>typeof url==='string'&&url.startsWith('https://pubmed.ncbi.nlm.nih.gov/')&&isLinked(url)))
    .map(node=>({...select(node,['@id','@type','name','headline','url','sameAs','author']),
      datePublished:literal(node.datePublished),identifier:propertyValues(node.identifier)}));
  return profile;
}

/**
 * A compact HTML discovery hint keeps the resolved URL, relation and media
 * type. Complete titles, parameters and profiles remain in the resource
 * registry, representation HTTP headers and machine-readable descriptors.
 */
export function renderCompactMachineDiscoveryLinks(resources) {
  return resources.filter(resource=>resource.discoverable).map(resource=>{
    if(!resource.path?.startsWith('/')||resource.path.startsWith('//')||
        !/^[a-z][a-z0-9!#$&^_.+-]*\/[a-z0-9!#$&^_.+-]+$/i.test(resource.mediaType)||
        !['describedby','alternate','related','linkset'].includes(resource.rel))
      throw new Error('Invalid compact machine discovery resource');
    return `<link rel="${escape(resource.rel)}" href="${escape(resource.path)}" type="${escape(resource.mediaType)}">`;
  }).join('');
}
