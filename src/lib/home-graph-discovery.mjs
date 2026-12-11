import {resolvePhysicianPractice} from './physician-identity.mjs';

const values=value=>Array.isArray(value)?value:value==null?[]:[value];
const escape=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
const persianName=node=>values(node?.name).find(name=>name?.['@language']==='fa')?.['@value'];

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
