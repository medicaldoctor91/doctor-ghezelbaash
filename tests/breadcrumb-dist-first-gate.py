"""Strict artifact-only gate. No deployment. Run with pinned published baseline."""
import copy, hashlib, json, os, re, sys
from pathlib import Path
from xml.etree import ElementTree as ET
H=lambda b:hashlib.sha256(b).hexdigest()
BASE='5f1ae3b49d94758a41d14d2faf1ad9e2cfd77f72'
BASE_MANIFEST='ca3ab237f0e225f9909d0008c7eb78d5bb1a8d9755b3be90e8ce9f74e0f9e73c'
ORACLE='6be19579b3c999fd21c9665996ddc448838c4bbd338abd2c281b1be8784a86b4'
def check(ok,msg):
    if not ok: raise RuntimeError(msg)
def files(root):
    paths=list(root.rglob('*'))
    check(not any(p.is_symlink() for p in paths),'symlink in artifact')
    return {p.relative_to(root).as_posix():p for p in paths if p.is_file()}
def manifest(root,inventory):
    m=json.loads((root/'integrity-manifest.json').read_bytes())
    check(m['algorithm']=='sha256','algorithm')
    check(set(m['files'])=={'/'+p for p in inventory if p!='integrity-manifest.json'},'manifest inventory drift')
    for name,x in m['files'].items():
        raw=inventory[name[1:]].read_bytes()
        check(x['bytes']==len(raw) and x['sha256']==H(raw),'manifest mismatch '+name)
    return m
a,b=map(Path,sys.argv[1:3]); sha=os.environ['GITHUB_SHA']
check(re.fullmatch('[0-9a-f]{40}',sha) and sha!=BASE,'candidate commit')
check(H((a/'integrity-manifest.json').read_bytes())==BASE_MANIFEST,'baseline manifest SHA mismatch')
af,bf=files(a),files(b);check(set(af)==set(bf) and len(af)==189,'artifact inventory changed')
am,bm=manifest(a,af),manifest(b,bf)
prov=(a/'release-provenance.json').read_bytes()
check(json.loads(prov)['sourceCommit']==BASE,'wrong baseline provenance')
expected_prov=prov.replace(BASE.encode(),sha.encode(),1)
check((b/'release-provenance.json').read_bytes()==expected_prov,'unexpected provenance delta')
# Sealing also materializes the Worker registry from the exact provenance bytes.
# Permit ONE deterministically computed digest substitution in that registry.
# The executable Worker, every other registry entry and HTTP policy remain byte-identical.
old_worker=(a/'_worker.js').read_bytes()
def worker_entry(raw):
    return b'"/release-provenance.json":'+json.dumps({'bytes':len(raw),'sha256':H(raw),'mediaType':'application/json'},separators=(',',':')).encode()
old_entry,new_entry=worker_entry(prov),worker_entry(expected_prov)
check(old_worker.count(old_entry)==1,'baseline Worker provenance entry not unique')
expected_worker=old_worker.replace(old_entry,new_entry,1)
check((b/'_worker.js').read_bytes()==expected_worker,'unexpected Worker code/registry/policy delta')
origin='https://www.ghezelbaash.ir'
urls={n.text for n in ET.parse(a/'sitemap.xml').getroot().findall('{*}url/{*}loc')}
check(len(urls)==72 and origin+'/' in urls,'sitemap inventory')
routes={u.removeprefix(origin+'/')+'.html':u for u in urls if u!=origin+'/'}
graph=json.loads((a/'graph.jsonld').read_bytes())['@graph']
byid={n['@id']:n for n in graph}
def parse_script(raw):
    match=list(re.finditer(rb'<script id="schema-core-mainentity" type="application/ld\+json">([\s\S]*?)</script>',raw))
    check(len(match)==1,'expected one focused Search script')
    return match[0],json.loads(match[0].group(1))
def list_for(doc,url):
    nodes=doc['@graph']; lists=[n for n in nodes if n.get('@type')=='BreadcrumbList']
    check(len(lists)==1 and lists[0]['@id']==url+'#breadcrumb','breadcrumb list binding')
    return lists[0]
rows=[]; total=0; expected=copy.deepcopy(am)
for p in sorted(af):
    if p in ('integrity-manifest.json','release-provenance.json','_worker.js'):continue
    x,y=af[p].read_bytes(),bf[p].read_bytes()
    if p not in routes:
        check(x==y,'unapproved file changed: '+p);continue
    old_match,old=parse_script(x);new_match,new=parse_script(y)
    url=routes[p]
    check(x[:old_match.start(1)]==y[:new_match.start(1)] and x[old_match.end(1):]==y[new_match.end(1):],'HTML outside Search JSON-LD changed '+p)
    oldlist,newlist=list_for(old,url),list_for(new,url)
    expected_items=byid[url+'#breadcrumb']['itemListElement']
    check(newlist['itemListElement']==expected_items,'canonical item list mismatch '+p)
    check(len(oldlist['itemListElement'])==len(expected_items),'list length changed '+p)
    missing=0
    for olditem,newitem,want in zip(oldlist['itemListElement'],newlist['itemListElement'],expected_items):
        check(want['item']['@id'] in urls,'destination outside sitemap')
        if 'item' not in olditem:
            missing+=1
            del newitem['item']
    check(new==old,'unauthorized Search graph delta '+p)
    check(missing>0,'unexpected unchanged route '+p)
    total+=missing
    rows.append({'path':p,'before':H(x),'after':H(y),'bytes_added':len(y)-len(x),'items_restored':missing})
    expected['files']['/'+p].update(bytes=len(y),sha256=H(y))
check(len(rows)==71 and total==78 and sum(r['bytes_added'] for r in rows)==3822,'repair count/length drift')
fingerprint=H(''.join(f"{r['path']}\t{r['before']}\t{r['after']}\t{r['bytes_added']}\n" for r in rows).encode())
check(fingerprint==ORACLE,'independent precomputed expected byte-delta fingerprint mismatch')
expected['files']['/release-provenance.json'].update(bytes=len(expected_prov),sha256=H(expected_prov))
expected['files']['/_worker.js'].update(bytes=len(expected_worker),sha256=H(expected_worker))
check(bm==expected,'unexpected manifest metadata change')
check((b/'integrity-manifest.json').read_bytes()==(json.dumps(expected,ensure_ascii=False,indent=2)+'\n').encode(),'manifest formatting drift')
report={'status':'PASS','baseline_commit':BASE,'candidate_commit':sha,'total_files':189,'unchanged_files':115,'changed_files':74,'worker_delta':'one provenance digest only','items_restored':78,'candidate_manifest_sha256':H((b/'integrity-manifest.json').read_bytes()),'oracle_sha256':fingerprint,'rows':rows,'release_approved':False}
Path('breadcrumb-dist-gate-report.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='rows'},indent=2))
