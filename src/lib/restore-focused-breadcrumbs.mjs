import {isDeepStrictEqual} from 'node:util';
const fail = msg => { throw new Error('Focused breadcrumb contract: '+msg); };
const requireThat = (ok,msg) => {if (!ok) fail(msg);};
const type = (node,t) => [node?.['@type']].flat().includes(t);
const without = (o,k) => Object.fromEntries(Object.entries(o).filter(([key])=>key!==k));
const equal = (a,b) => isDeepStrictEqual(a,b);
const own=(o,k)=>Object.hasOwn(o,k);
const isRef = x => x!==null && typeof x==='object' && !Array.isArray(x) && Object.keys(x).length===1 && typeof x['@id']==='string';
/** Apply only to the final focused-page Search projection, NOT homepage or scientific graph.
 * Fail closed on any mismatch except absent item. Existing graph order and bytes (under JSON.stringify) remain unchanged apart from restored item properties.
 */
export function restoreMissingBreadcrumbItems(document,{canonicalById,canonicalUrl,routeUrls}) {
  const origin=new URL(canonicalUrl).origin;
  requireThat(canonicalUrl!==origin+'/' && routeUrls.has(canonicalUrl),'not a focused canonical route');
  requireThat(document?.['@context']==='https://schema.org' && Array.isArray(document['@graph']),'unexpected Search context');
  const nodes=document['@graph'];
  requireThat(nodes.every(n=>typeof n?.['@id']==='string') && new Set(nodes.map(n=>n['@id'])).size===nodes.length,'invalid/duplicate node IDs');
  const id=canonicalUrl+'#breadcrumb';
  const lists=nodes.filter(n=>type(n,'BreadcrumbList'));
  requireThat(lists.length===1 && lists[0]['@id']===id,'unexpected BreadcrumbList inventory');
  const pages=nodes.filter(n=>n['@id']===canonicalUrl+'#webpage');
  requireThat(pages.length===1 && equal(pages[0].breadcrumb,{'@id':id}),'page binding');
  const list=lists[0], expected=canonicalById.get(id);
  requireThat(type(expected,'BreadcrumbList') && equal(without(list,'itemListElement'),without(expected,'itemListElement')),'canonical list metadata drift');
  const items=list.itemListElement,want=expected.itemListElement;
  requireThat(Array.isArray(items)&&Array.isArray(want)&&items.length===want.length&&items.length>=2,'length');
  const seen=new Set();let restored=0;
  const fixed=items.map((item,i)=>{
    const ref=want[i]?.item;
    requireThat(item?.['@type']==='ListItem' && want[i]?.['@type']==='ListItem' && item.position===i+1 && want[i].position===i+1 && typeof item.name==='string' && item.name.trim() && equal(without(item,'item'),without(want[i],'item')),'item metadata at '+(i+1));
    requireThat(isRef(ref) && routeUrls.has(ref['@id']) && !seen.has(ref['@id']),'destination at '+(i+1));
    seen.add(ref['@id']);
    if (i===0) requireThat(ref['@id']===origin+'/','home endpoint');
    if (i===items.length-1) requireThat(ref['@id']===canonicalUrl,'current endpoint');
    if (own(item,'item')) {requireThat(equal(item.item,ref),'existing item drift at '+(i+1));return item;}
    restored++;return {...item,item:{'@id':ref['@id']}};
  });
  if(!restored) return document;
  const repaired={...list,itemListElement:fixed};
  return {...document,'@graph':nodes.map(n=>n===list?repaired:n)};
}
