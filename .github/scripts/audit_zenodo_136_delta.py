"""Read-only comparison of original archive bytes with frozen current distribution."""
import json,hashlib,concurrent.futures
from pathlib import Path
from html.parser import HTMLParser
from collections import Counter
import requests
from rdflib import Graph
W=Path('/tmp/mutable-release')
A=W/'archive-public-before'
B=W/'website'
H=W/'hf-stage'
O=Path('/tmp/zenodo-delta-audit')
O.mkdir(parents=True,exist_ok=True)
load=lambda p:json.loads(p.read_text())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(W/'frozen-sha256.json')=='1762370073b6da6c9b5c60be295e0b3c49d65304fd40f99602be47d6bcb766a7'
baseline=load(W/'archive-baseline.json')
r=requests.get('https://zenodo.org/api/records/24354791',timeout=60)
r.raise_for_status()
record=r.json()
assert (record['id'],record['doi'],record['conceptdoi'],record['metadata']['version'])==(24354791,'10.5281/zenodo.24354791','10.5281/zenodo.18765168','1.3.6+zenodo.1')
files={f['key']:f for f in record['files']}
assert set(files)==set(baseline['files'])
assert len(files)==43
for n,f in files.items():
    old=baseline['files'][n]
    assert f['checksum']==old['checksum'] and f['size']==old['bytes']
    assert sha(A/n)==old['sha256'],n
frozen=load(W/'frozen-sha256.json')
for folder,root in [('website',B),('hf-stage',H)]:
    for n,digest in frozen[folder].items():assert sha(root/n)==digest,(folder,n)
def compare(name):
    a=load(A/name);b=load(B/name)
    x={r['answerId']:r for r in a['records']};y={r['answerId']:r for r in b['records']}
    return {'old':len(x),'new':len(y),'added':sorted(y.keys()-x.keys()),'removed':sorted(x.keys()-y.keys()),'changedAnswerText':sorted(k for k in x.keys()&y.keys() if x[k]['answer']!=y[k]['answer']),'changedQuestions':sorted(k for k in x.keys()&y.keys() if x[k]['question']!=y[k]['question'])}
a=load(A/'graph.jsonld');b=load(B/'graph.jsonld')
m={n['@id']:n for n in a['@graph']};n={v['@id']:v for v in b['@graph']}
changes=Counter(k for i in m.keys()&n.keys() for k in m[i].keys()|n[i].keys() if m[i].get(k)!=n[i].get(k))
ga=Graph().parse(A/'graph.ttl',format='turtle');gb=Graph().parse(B/'graph.ttl',format='turtle')
person='https://www.ghezelbaash.ir/#saeed-ghezelbash'
def sizes(v):
    return {k:len(v[person].get(k,[])) for k in ['authoredWork','subjectOf','knowsAbout']}
class Head(HTMLParser):
    def __init__(self):
        super().__init__();self.head=False;self.events=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='head':self.head=True
        if not self.head:return
        if tag=='meta':
            key=a.get('name',a.get('property',''))
            if key=='viewport' or key.startswith(('og:','twitter:')):self.events.append(key)
        if tag=='script' and a.get('id')=='canonical-entity-graph':self.events.append('canonical-entity-graph')
    def handle_endtag(self,tag):
        if tag=='head':self.head=False
def inspect(p):
    h=Head();h.feed(p.read_text())
    return {'metadataOrder':h.events,'beforeGraph':h.events[:h.events.index('canonical-entity-graph')] if 'canonical-entity-graph' in h.events else None}
same=[];changed=[];absent=[]
for k in sorted(files):
    target=B/k if (B/k).is_file() else H/k
    if not target.is_file():absent.append(k);continue
    (same if sha(A/k)==sha(target) else changed).append(k)
report={'record':record['id'],'doi':record['doi'],'version':record['metadata']['version'],'originalArchiveFilesVerified':len(files),'fileWrites':False,'sameComparableFiles':same,'changedComparableFiles':changed,'noDirectCurrentEquivalent':absent,'answerComparison':compare('fact-map.json'),'graph':{'oldNodes':len(m),'newNodes':len(n),'addedNodes':len(n.keys()-m.keys()),'removedNodes':len(m.keys()-n.keys()),'changedNodes':sum(m[i]!=n[i] for i in m.keys()&n.keys()),'oldTriples':len(ga),'newTriples':len(gb),'changedPropertiesByNodeCount':dict(changes.most_common()),'originalPersonLinks':sizes(m),'currentPersonLinks':sizes(n)},'archiveHead':inspect(A/'index.html'),'currentHead':inspect(B/'index.html')}
(O/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps(report,ensure_ascii=False))
