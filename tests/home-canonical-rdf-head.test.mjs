import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {parse} from 'parse5';
import {serializeHomepageIdentityGraph} from '../src/lib/homepage-identity-jsonld.mjs';
import {serializeInlineJsonLd} from '../src/lib/jsonld.mjs';
import {truthText} from '../src/lib/search-contract.mjs';

const html=readFileSync(new URL('../dist/index.html',import.meta.url),'utf8');
const exported=JSON.parse(readFileSync(new URL('../dist/graph.jsonld',import.meta.url),'utf8'));
const transformed=JSON.parse(serializeHomepageIdentityGraph(exported));
const byteSize=text=>Buffer.byteLength(text,'utf8');
const attr=(node,key)=>node?.attrs?.find(x=>x.name===key)?.value;
const nodes=[];
function collect(node){nodes.push(node);for(const child of node.childNodes??[])collect(child);}
collect(parse(html,{sourceCodeLocationInfo:true}));
const scripts=nodes.filter(n=>n.tagName==='script');
const full=scripts.filter(n=>attr(n,'id')==='canonical-entity-graph');
const contents=node=>(node.childNodes??[]).map(n=>n.value??'').join('');
const ldScripts=scripts.filter(n=>attr(n,'type')==='application/ld+json');
const firstOpen=full[0]?.sourceCodeLocation?.startOffset;
const fullEnd=full[0]?.sourceCodeLocation?.endOffset;

test('homepage publishes one active physician profile and preserves the complete canonical graph in HEAD',()=>{
  assert.equal(full.length,1,'exactly one complete canonical graph script');
  assert.equal(attr(full[0],'type'),'application/json');
  assert.equal(full[0].parentNode?.tagName,'head');
  assert.equal(ldScripts.length,1,'homepage publishes one active JSON-LD script');
  const search=ldScripts[0];
  assert.equal(attr(search,'id'),'homepage-profile-jsonld');
  assert.equal(search.parentNode?.tagName,'head');
  assert.ok(search.sourceCodeLocation.endOffset<=firstOpen,
    'the complete Search profile precedes the canonical data script');
  const origin='https://www.ghezelbaash.ir';
  const canonical=new Map(exported['@graph'].map(node=>[node['@id'],node]));
  const home=canonical.get(origin+'/webpage');
  const physician=canonical.get(home.mainEntity['@id']);
  const website=canonical.get(home.isPartOf['@id']);
  const clinic=canonical.get(physician.practicesAt['@id']);
  const address=canonical.get(clinic.address['@id']);
  const dataset=canonical.get(origin+'/graph.jsonld/dataset');
  const download=canonical.get(origin+'/graph.jsonld/download');
  const portrait=canonical.get(physician.image[0]['@id']);
  assert.ok(physician.workLocation.some(ref=>ref['@id']===clinic['@id']));
  assert.ok(physician.subjectOf.some(ref=>ref['@id']===dataset['@id']));
  assert.ok(dataset.distribution.some(ref=>ref['@id']===download['@id']));
  const searchDocument=JSON.parse(contents(search));
  const {name,description,inLanguage,dateModified,mentions,mainEntity:publishedPerson,isPartOf:publishedSite,...searchPage}=searchDocument;
  const {inLanguage:siteLanguage,...searchSite}=publishedSite;
  const {alternateName,sameAs,givenName,familyName,honorificPrefix,jobTitle,knowsLanguage,identifier,hasCredential,
    description:personDescription,workLocation:publishedClinic,subjectOf:publishedDataset,...searchPerson}=publishedPerson;
  const {geo,email,openingHours,openingHoursSpecification,hasMap,identifier:clinicIdentifiers,...searchClinic}=publishedClinic;
  const {version,isAccessibleForFree,alternateName:datasetNames,inLanguage:datasetLanguage,distribution,...searchDataset}=publishedDataset;
  const expectedNames=['Mohammad Saeed Ghezelbash','Saeed Ghezelbash'];
  assert.deepEqual(new Set(alternateName),new Set(physician.alternateName));
  assert.equal(alternateName.length,new Set(alternateName).size);
  assert.ok(expectedNames.every(value=>alternateName.includes(value)));
  const identityLinks=[
    'https://membersearch.irimc.org/member/profile?id=9efaaf28-52ff-49ad-8d45-be6e48c4fa3e',
    'https://orcid.org/0009-0001-9346-8475',
    'https://www.wikidata.org/entity/Q140287622',
  ];
  assert.deepEqual(new Set(sameAs),new Set(physician.sameAs));
  assert.equal(sameAs.length,new Set(sameAs).size);
  assert.ok(identityLinks.every(link=>sameAs.includes(link)));
  assert.deepEqual({...searchPage,isPartOf:searchSite,mainEntity:{
    ...searchPerson,workLocation:searchClinic,subjectOf:{...searchDataset,distribution:distribution[0]},
  }},{
    '@context':'https://schema.org',
    '@type':'ProfilePage',
    '@id':home['@id'],
    url:home.url,
    isPartOf:{
      '@type':'WebSite',
      '@id':website['@id'],
      name:website.name,
      url:website.url,
      publisher:website.publisher,
      alternateName:website.alternateName,
    },
    mainEntity:{
      '@type':'Person',
      '@id':physician['@id'],
      name:truthText(physician.name,'fa-IR'),
      url:physician.url,
      image:portrait.contentUrl,
      owns:physician.owns.find(ref=>ref['@id']===clinic['@id']),
      workLocation:{
        '@type':clinic['@type'],
        '@id':clinic['@id'],
        name:truthText(clinic.name,'fa-IR'),
        url:clinic.url,
        telephone:clinic.telephone,
        owner:clinic.owner,
        address,
      },
      subjectOf:{
        '@type':'Dataset',
        '@id':dataset['@id'],
        name:dataset.name,
        description:dataset.description,
        license:dataset.license,
        creator:dataset.creator,
        url:dataset.url,
        distribution:{
          '@type':'DataDownload',
          '@id':download['@id'],
          contentUrl:download.contentUrl,
          encodingFormat:download.encodingFormat,
        },
      },
    },
  });

  const select=(node,keys)=>Object.fromEntries(keys.filter(key=>Object.hasOwn(node,key)).map(key=>[key,node[key]]));
  const propertyValues=refs=>refs.map(ref=>canonical.get(ref['@id'])).filter(node=>node?.['@type']==='PropertyValue')
    .map(node=>select(node,['@id','@type','name','propertyID','value','url']));
  const linkedUrls=new Set(nodes.filter(node=>node.tagName==='a'&&attr(node,'href'))
    .map(node=>new URL(attr(node,'href'),home.url).href));
  assert.deepEqual({name,description,inLanguage,dateModified},{
    name:home.name,description:home.description,inLanguage:home.inLanguage,dateModified:home.dateModified['@value'],
  });
  assert.deepEqual(siteLanguage,website.inLanguage);
  for(const [key,value] of Object.entries({givenName,familyName,honorificPrefix,jobTitle}))
    assert.equal(value,truthText(physician[key],'fa-IR'),key);
  assert.equal(personDescription,home.description);
  assert.deepEqual(knowsLanguage,physician.knowsLanguage);
  assert.deepEqual(identifier,propertyValues(physician.identifier));
  assert.ok(identifier.some(item=>item.propertyID==='Iran Medical Council code'&&item.value==='167430'));
  assert.ok(identifier.some(item=>item.propertyID==='ORCID'&&item.value==='0009-0001-9346-8475'));
  const md=canonical.get(origin+'/credential-doctor-of-medicine');
  assert.deepEqual(hasCredential,{...select(md,['@id','@type']),name:truthText(md.name,'fa-IR')});

  const coordinates=canonical.get(clinic.geo['@id']);
  assert.deepEqual(geo,{
    ...select(coordinates,['@id','@type']),
    latitude:Number(coordinates.latitude['@value']),longitude:Number(coordinates.longitude['@value']),
  });
  assert.equal(email,clinic.email);
  assert.equal(openingHours,clinic.openingHours);
  assert.deepEqual(openingHoursSpecification,clinic.openingHoursSpecification.map(ref=>
    select(canonical.get(ref['@id']),['@id','@type','dayOfWeek','opens','closes'])));
  assert.deepEqual(hasMap,clinic.hasMap.filter(url=>linkedUrls.has(url)));
  assert.deepEqual(clinicIdentifiers,propertyValues(clinic.identifier));

  assert.deepEqual({version,isAccessibleForFree,alternateName:datasetNames,inLanguage:datasetLanguage},
    select(dataset,['version','isAccessibleForFree','alternateName','inLanguage']));
  const additionalDownloads=dataset.distribution.map(ref=>canonical.get(ref['@id'])).filter(node=>
    node['@id']!==download['@id']&&[node['@type']].flat().includes('DataDownload')&&
    node.contentUrl?.startsWith(origin+'/')&&typeof node.encodingFormat==='string'&&linkedUrls.has(node.contentUrl));
  assert.deepEqual(distribution.slice(1),additionalDownloads.map(node=>({
    ...select(node,['@id','name','contentUrl','encodingFormat']),'@type':'DataDownload',
  })));
  for(const path of ['/graph.jsonld','/graph.ttl','/entity-facts.csv']){
    assert.ok(distribution.some(node=>node.contentUrl===origin+path),path);
    assert.ok(linkedUrls.has(origin+path),path+' remains linked on Home');
  }

  const paperIds=['/article-omega-3-bipolar-i-2016','/article-mdd-attachment-dissociation-trauma-2021']
    .map(path=>origin+path);
  assert.deepEqual(new Set(mentions.map(paper=>paper['@id'])),new Set(paperIds));
  assert.equal(mentions.length,paperIds.length);
  for(const paper of mentions){
    const authored=canonical.get(paper['@id']);
    assert.ok([authored.author].flat().some(ref=>ref['@id']===physician['@id']));
    assert.ok(paper.sameAs.some(url=>url.startsWith('https://pubmed.ncbi.nlm.nih.gov/')&&linkedUrls.has(url)));
    assert.deepEqual(paper,{
      ...select(authored,['@id','@type','name','headline','url','sameAs','author']),
      datePublished:authored.datePublished?.['@value']??authored.datePublished,
      identifier:propertyValues(authored.identifier),
    });
  }

  const profile=nodes.find(node=>attr(node,'itemtype')==='https://schema.org/ProfilePage');
  const mainEntity=nodes.find(node=>attr(node,'itemprop')==='mainEntity');
  assert.equal(attr(profile,'itemid'),'https://www.ghezelbaash.ir/webpage');
  assert.equal(mainEntity.parentNode,profile);
  assert.equal(attr(mainEntity,'itemtype'),'https://schema.org/Person');
  assert.equal(attr(mainEntity,'itemid'),'https://www.ghezelbaash.ir/#saeed-ghezelbash');
  assert.ok(mainEntity.childNodes.some(node=>attr(node,'itemprop')==='name' &&
    attr(node,'content')==='دکتر سعید قزلباش'));
  const graph=JSON.parse(contents(full[0]));
  assert.ok(graph['@context']&&Array.isArray(graph['@graph']));
  assert.equal(graph['@context']['@base'],'https://www.ghezelbaash.ir/');
  assert.equal(graph['@context']['@vocab'],'https://schema.org/');
  assert.equal(Object.keys(graph['@context']).length,13);
  for (const key of ['@version','schema','site','kg','at','d','l','ip','p','dm','pid','ab','pub','ac','bf']) {
    assert.ok(!Object.hasOwn(graph['@context'],key),'No legacy mapping: '+key);
  }
  assert.ok(Object.values(graph['@context']).every(value=>typeof value==='string'));
  assert.deepEqual(new Set(graph['@graph'].map(node=>node['@id'])),new Set(exported['@graph'].map(node=>node['@id'])));
  assert.ok(graph['@graph'].length>=1900,'no missing canonical nodes');
  assert.deepEqual(graph,transformed,'every canonical entity must appear in the deterministic, semantics-preserving full JSON-LD serialization');
  assert.equal(graph['@graph'].length,exported['@graph'].length);
  for(const prop of ['image','url','sameAs','contentUrl','serviceUrl','dayOfWeek','additionalType','codeRepository','target','hasMap','license','measuredProperty','procedureType','thumbnailUrl','acquireLicensePage','eventAttendanceMode','isBasedOn','inDefinedTermSet'])assert.ok(!(prop in graph['@context']),'No problematic term-level @id coercions: '+prop);
  assert.ok(fullEnd>firstOpen);
  assert.ok(html.toLowerCase().indexOf('<meta charset=')>=0);
  assert.ok(html.toLowerCase().indexOf('<meta charset=')<firstOpen,'first UTF-8 declaration before the large graph');
  assert.ok(html.indexOf('rel="stylesheet"')<firstOpen,'critical stylesheet can load before the large graph');
  for(const selector of ['<title>','<meta name="description"','<link rel="canonical"']){
    const start=html.indexOf(selector);
    assert.ok(start>0 && start<firstOpen,'essential metadata precedes the full graph: '+selector);
  }
  assert.ok(fullEnd<html.indexOf('</head>'),'complete graph ends within HEAD');
  assert.ok(fullEnd<html.indexOf('<body'),'full graph precedes all visible text');
  for(const name of ['schema-core-mainentity','schema-physician-clinical-authority'])
    assert.equal(scripts.filter(node=>attr(node,'id')===name).length,0,
      'homepage must not publish a second Search projection');
});
test('the profile, complete canonical data and visible physician evidence fit in the crawl prefix',()=>{
  const budget=2_000_000-8_192-32*1024;
  const criticalContent=parse(Buffer.from(html).subarray(0,budget).toString('utf8'));
  const elements=[];
  function collectPrefix(node){elements.push(node);for(const child of node.childNodes??[])collectPrefix(child);}
  collectPrefix(criticalContent);
  const completeGraph=elements.find(node=>node.tagName==='script'&&attr(node,'id')==='canonical-entity-graph');
  assert.deepEqual(JSON.parse(contents(completeGraph)),transformed);
  const discovery=elements.find(node=>node.tagName==='link'&&attr(node,'rel')==='describedby'&&
    attr(node,'href')==='/graph.jsonld'&&attr(node,'type')==='application/ld+json');
  assert.ok(discovery,'The full graph download remains discoverable in the crawl prefix');
  function fitsWithClosingTag(node) {
    const end=node?.sourceCodeLocation?.endTag?.endOffset;
    return Number.isInteger(end)&&byteSize(html.slice(0,end))<budget;
  }
  assert.ok(fitsWithClosingTag(ldScripts[0]),'Search profile including raw closing tag fits');
  assert.ok(fitsWithClosingTag(full[0]),'Complete canonical script including raw closing tag fits');
  assert.ok(fitsWithClosingTag(nodes.find(node=>node.tagName==='h1'&&attr(node,'id')==='saeed-ghezelbash')),
    'Visible heading and raw closing tag fit');
  const links=nodes.filter(node=>node.tagName==='a'&&fitsWithClosingTag(node)).map(node=>attr(node,'href'));
  for(const href of [
    'https://membersearch.irimc.org/member/profile?id=9efaaf28-52ff-49ad-8d45-be6e48c4fa3e',
    'https://orcid.org/0009-0001-9346-8475',
    'https://pubmed.ncbi.nlm.nih.gov/27280013/',
    'https://pubmed.ncbi.nlm.nih.gov/34574943/',
  ]) assert.ok(links.includes(href),'visible evidence within the byte budget: '+href);
  assert.ok(byteSize(contents(full[0]))>1_000_000,'complete graph, not a tiny projection');
});
test('progressive reader can restore the same active profile and full canonical data in HEAD',()=>{
  const readerMarker=html.match(/<meta name="guide-reader-resource" content="([^"]+)"/);
  assert.ok(readerMarker,'existing progressive reader pointer remains');
  const reader=JSON.parse(readFileSync(new URL('../dist'+readerMarker[1],import.meta.url),'utf8'));
  assert.ok(reader.metadataPath);
  const metadataText=readFileSync(new URL('../dist'+reader.metadataPath,import.meta.url),'utf8');
  const metadata=JSON.parse(metadataText);
  assert.ok(byteSize(metadataText)<2_000_000-8_192-32*1024);
  assert.equal(metadata.schemaVersion,2);
  assert.deepEqual(metadata.canonicalGraph,{
    id:'canonical-entity-graph',document:transformed,
  });
  assert.equal(serializeInlineJsonLd(metadata.canonicalGraph.document),contents(full[0]),
    'Reader restores the full canonical graph byte for byte');
  assert.deepEqual(metadata.scripts,[{id:'homepage-profile-jsonld',text:contents(ldScripts[0])}],
    'Reader restores exactly the same Search script');
  const jsRef=html.match(/<script id="site-runtime" defer src="([^"]+)"/);
  assert.ok(jsRef);
  const js=readFileSync(new URL('../dist'+jsRef[1],import.meta.url),'utf8');
  assert.match(js,/if \(state\.canonicalGraphScript\) d\.head\.append/);
  assert.doesNotMatch(js,/if \(state\.canonicalGraphScript\) d\.body\.append/);
});

test('homepage AVIF LCP preload exactly matches its authored responsive portrait and never leaks to focused pages',()=>{
  const preloads=nodes.filter(n=>n.tagName==='link'&&attr(n,'rel')==='preload'&&attr(n,'as')==='image');
  assert.equal(preloads.length,1,'only the first-screen physician portrait should be preloaded');
  const preload=preloads[0];
  assert.equal(preload.parentNode?.tagName,'head');
  assert.equal(attr(preload,'type'),'image/avif');
  assert.equal(attr(preload,'fetchpriority'),'high');
  assert.equal(attr(preload,'href'),'/media/images/physician/saeed-ghezelbash-portrait-768.avif',
    'preserve the already authored AVIF preload href unchanged');
  const portrait=nodes.find(n=>n.tagName==='picture'&&attr(n,'id')==='image-saeed-ghezelbash-portrait-master-webp');
  assert.ok(portrait,'original authored portrait preserved');
  const source=portrait.childNodes.find(n=>n.tagName==='source'&&attr(n,'type')==='image/avif');
  const img=portrait.childNodes.find(n=>n.tagName==='img');
  assert.ok(source&&img,'original AVIF picture and fallback must remain');
  assert.equal(attr(preload,'imagesrcset'),attr(source,'srcset'),'no duplicated or divergent image inventory');
  assert.equal(attr(preload,'imagesizes'),attr(source,'sizes'),'responsive variant choice must agree');
  assert.equal(attr(img,'loading'),'eager');
  assert.equal(attr(img,'fetchpriority'),'high');
  const hrefs=String(attr(preload,'imagesrcset')).split(',').map(s=>s.trim().split(/\s+/u)[0]);
  for(const href of hrefs)assert.match(href,/^\/media\/images\/physician\/saeed-ghezelbash-portrait-\d+\.avif$/);
  const rawPreload=[...html.matchAll(/<link\b[^>]*>/gu)].find(match=>{
    const node=parse(match[0]).childNodes?.find(n=>n.tagName==='html')?.childNodes?.find(n=>n.tagName==='head')?.childNodes?.find(n=>n.tagName==='link');
    return node&&attr(node,'rel')==='preload'&&attr(node,'as')==='image';
  });
  assert.ok(rawPreload,'rendered HTML must retain the original image preload');
  const linkStart=rawPreload.index;
  assert.ok(linkStart>0 && linkStart<firstOpen,'browser must discover LCP image ahead of large RDF script');
  assert.ok(linkStart>html.indexOf('rel="stylesheet"'),'retain critical CSS before the image hint');
  const focused=readFileSync(new URL('../dist/filler.html',import.meta.url),'utf8');
  assert.doesNotMatch(focused,/<link\b[^>]*rel="preload"[^>]*as="image"/u,
    'focused pages must not fetch a homepage portrait they do not render');
  assert.doesNotMatch(focused,/<script\b[^>]*id="(?:homepage-profile-jsonld|canonical-entity-graph)"/u,
    'focused pages keep their own Search schema and do not inherit homepage-only data scripts');
});

test('viewport and complete social preview metadata precede the large graph, with no duplicates',()=>{
  const keys=['viewport','og:title','og:description','og:url','og:image','og:image:secure_url','og:image:type','og:image:width','og:image:height','og:image:alt','twitter:card','twitter:title','twitter:description','twitter:image'];
  for(const key of keys){
    const tags=[...html.matchAll(/<meta\b[^>]*>/gi)].filter(m=>{
      const n=parse(m[0]).childNodes.find(n=>n.tagName==='html')?.childNodes.find(n=>n.tagName==='head')?.childNodes.find(n=>n.tagName==='meta');
      return n&&(attr(n,'name')===key||attr(n,'property')===key);
    });
    assert.equal(tags.length,1,'exactly one '+key);
    assert.ok(tags[0].index<firstOpen,'early '+key);
    assert.ok(byteSize(html.slice(0,tags[0].index+tags[0][0].length))<16_384,'bounded prefix '+key);
  }
  const viewport=nodes.find(n=>n.tagName==='meta'&&attr(n,'name')==='viewport');
  assert.equal(attr(viewport,'content'),'width=device-width,initial-scale=1,viewport-fit=cover');
  assert.equal(viewport.parentNode.tagName,'head');
});
