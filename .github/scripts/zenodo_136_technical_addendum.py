"""Deposit one transparent supplementary technical clarification on the existing record."""
import os, re, json, hashlib
from pathlib import Path
from urllib.parse import quote
import requests
import zenodo_file_correction as z

RECORD=24354791
DOI='10.5281/zenodo.24354791'
CONCEPT='10.5281/zenodo.18765168'
VERSION='1.3.6+zenodo.1'
PUBLIC='https://zenodo.org/api/records/'+str(RECORD)
DEPOSIT='https://zenodo.org/api/deposit/depositions/'+str(RECORD)
NAME='technical-distribution-clarification-2026-11-30.md'
W=Path('/tmp/mutable-release')
OUT=Path('/tmp/zenodo-technical-addendum')
OUT.mkdir(parents=True,exist_ok=True)
body=(Path(__file__).resolve().parents[2]/'docs'/NAME).read_bytes()
assert len(body)<20000
assert z.sha((W/'frozen-sha256.json').read_bytes())=='1762370073b6da6c9b5c60be295e0b3c49d65304fd40f99602be47d6bcb766a7'
baseline=z.load(W/'archive-baseline.json')
old={name:{'checksum':v['checksum'],'bytes':v['bytes']} for name,v in baseline['files'].items()}
assert len(old)==43 and NAME not in old
expected={**old,NAME:{'checksum':z.md5(body),'bytes':len(body)}}
def inventory(entries):
    if isinstance(entries,dict): entries=list(entries.values())
    result={e['key']:{'checksum':e['checksum'],'bytes':e['size']} for e in entries}
    assert len(result)==len(entries)
    return result
def public():
    r=z.read_public(PUBLIC).json()
    assert (r['id'],r['doi'],r['conceptdoi'],r['metadata']['version'])==(RECORD,DOI,CONCEPT,VERSION)
    assert 'Current connected distributions' in r['metadata']['description']
    return r
def verify(r):
    assert inventory(r['files'])==expected
    response=requests.get('https://zenodo.org/records/'+str(RECORD)+'/files/'+quote(NAME,safe=''),timeout=90)
    response.raise_for_status()
    assert response.content==body
    z.dump(OUT/'publication-report.json',{'status':'PASS','record':RECORD,'doi':DOI,'conceptDOI':CONCEPT,'version':VERSION,'originalFilesUnchanged':43,'supplementaryFilesAdded':1,'newFile':NAME,'sha256':z.sha(body),'originalScientificPayloadReplaced':False})
    print('SAME DOI TECHNICAL ADDENDUM PUBLISHED AND VERIFIED')
before=public()
if inventory(before['files'])==expected:
    verify(before)
    raise SystemExit(0)
assert inventory(before['files'])==old
z.window(before,30)
for name,v in baseline['files'].items():
    assert z.sha((W/'archive-public-before'/name).read_bytes())==v['sha256'],name
s=requests.Session()
s.headers['Authorization']='Bearer '+os.environ['ZENODO_TOKEN']
owner=z.read_owner(s,DEPOSIT).json()
assert owner['id']==RECORD and owner['doi']==DOI and owner['metadata']['version']==VERSION
pending=z.read_owner(s,PUBLIC+'/draft',allowed=(200,404),accept=z.RDM)
assert pending.status_code==404,'Existing draft needs independent inspection; no write'
old_bucket=z.bucket_url(owner)
journal=[]
def mutate(label,method,url,*,data=None,content_type='application/json'):
    assert not any(x['operation']==label for x in journal)
    journal.append({'operation':label,'state':'attempted','utc':z.utc()})
    z.dump(OUT/'mutation-journal.json',journal)
    r=s.request(method,url,data=data,headers={'Content-Type':content_type},timeout=(15,180),allow_redirects=False)
    journal[-1].update(state='acknowledged' if r.status_code in (200,201,202,204) else 'rejected',http=r.status_code)
    z.dump(OUT/'mutation-journal.json',journal)
    return z.checked(r,(200,201,202,204))
mutate('edit','POST',DEPOSIT+'/actions/edit')
draft=z.read_owner(s,DEPOSIT).json()
bucket=z.bucket_url(draft)
assert bucket!=old_bucket
def draft_files():
    return inventory(z.read_owner(s,PUBLIC+'/draft/files',accept=z.RDM).json()['entries'])
assert draft_files()==old
assert inventory(public()['files'])==old
unlock=before['links']['file_modification']
assert unlock==PUBLIC+'/file-modification'
mutate('unlock','POST',unlock,data=z.canonical({'comment':'Add a supplementary technical clarification distinguishing archived provenance and current distribution links. All 43 original scientific and archive files remain unchanged.'}))
r=mutate('addendum','PUT',bucket+'/'+quote(NAME,safe=''),data=body,content_type='application/octet-stream').json()
assert r['key']==NAME and r['size']==len(body) and r['checksum']==z.md5(body)
assert draft_files()==expected
draft=z.read_owner(s,DEPOSIT).json()
assert draft['metadata']==owner['metadata']
entry=next(e for e in draft['files'] if e.get('filename',e.get('key'))==NAME)
url=entry['links']['download']
assert url==PUBLIC+'/draft/files/'+quote(NAME,safe='')+'/content'
assert z.read_owner(s,url).content==body
assert inventory(public()['files'])==old
assert public()['metadata']==before['metadata']
z.window(before,45)
mutate('publish','POST',DEPOSIT+'/actions/publish')
after=public()
assert after['metadata']==before['metadata']
verify(after)
