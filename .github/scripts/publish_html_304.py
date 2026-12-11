"""Prepare and publish only the reviewed HTTP delivery controls."""
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
import time

import requests

BASELINE_PAGES_ID = '6dd65e2f-6197-4d0f-832b-e3624d4fcb64'
BASELINE_ARCHIVE_SHA = 'c00f903350e1a170b569d207431b763af38dfae3b8f891949781b41d70a5de12'
BASELINE_MANIFEST_SHA = '540f61215b55c3e63992e6d7f852a954c31a8d43df91e76ff5da73031efaa6de'
PREVIEW_MANIFEST_SHA = '1162d27960947a866668a777269289316557da8ff483da8cc8892136c6fed73d'
PREVIEW_URL = 'https://4ba03748.doctor-ghezelbaash.pages.dev'
SITE = 'https://www.ghezelbaash.ir'
PROJECT = 'doctor-ghezelbaash'
CF_API = 'https://api.cloudflare.com/client/v4/accounts/884d1d90bd1fb6ecca14992c6c60d677/pages/projects/' + PROJECT
WORKSPACE = Path(os.environ['GITHUB_WORKSPACE'])
APP = WORKSPACE / 'reviewed'
DIST = APP / 'dist'
OUTPUT = Path(os.environ['RUNNER_TEMP']) / 'etag-production-evidence'
MAIN = os.environ['ETAG_APPROVED_MAIN']
OUTPUT.mkdir(exist_ok=True)

def digest(data):
    return sha256(data).hexdigest()

def record(name, data):
    (OUTPUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')

def prepare(archive):
    with archive.open('rb') as f:
        assert file_digest(f, 'sha256').hexdigest() == BASELINE_ARCHIVE_SHA
    DIST.mkdir()
    with tarfile.open(archive, 'r:gz') as bundle:
        for member in bundle:
            parts = PurePosixPath(member.name).parts
            if parts[:2] != ('mutable-release', 'website') or not member.isfile():
                continue
            assert len(parts) > 2 and '..' not in parts
            name = DIST.joinpath(*parts[2:])
            name.parent.mkdir(parents=True, exist_ok=True)
            with bundle.extractfile(member) as source, name.open('xb') as target:
                shutil.copyfileobj(source, target)
    manifest = DIST / 'integrity-manifest.json'
    original = manifest.read_bytes()
    assert digest(original) == BASELINE_MANIFEST_SHA
    expected = json.loads(original)
    inventory = {'/' + p.relative_to(DIST).as_posix() for p in DIST.rglob('*') if p.is_file()}
    assert inventory == set(expected['files']) | {'/integrity-manifest.json'}
    subprocess.run(['node', '--input-type=module', '-e',
                    "import {SOURCE} from './src/canonical/source.mjs';"
                    "import {materializeMediaWorker} from './build/materialize-media-worker.mjs';"
                    "await materializeMediaWorker({distDir:'dist',source:SOURCE})"],
                   cwd=APP, check=True)
    changes = set()
    for name, entry in expected['files'].items():
        content = (DIST / name.lstrip('/')).read_bytes()
        if entry['sha256'] != digest(content):
            changes.add(name)
            entry.update(bytes=len(content), sha256=digest(content))
        else:
            assert len(content) == entry['bytes'], name
    assert changes == {'/_worker.js', '/_routes.json'}, changes
    manifest.write_text(json.dumps(expected, ensure_ascii=False, indent=2) + '\n')
    assert digest(manifest.read_bytes()) == PREVIEW_MANIFEST_SHA
    preview = requests.get(PREVIEW_URL+'/integrity-manifest.json',
                           headers={'Cache-Control':'no-cache','Accept-Encoding':'identity'},timeout=30)
    preview.raise_for_status()
    assert preview.content == manifest.read_bytes()
    record('validated-overlay.json', {'status':'PASS','approvedMain':MAIN,'originalManifest':BASELINE_MANIFEST_SHA,
         'previewManifest':PREVIEW_MANIFEST_SHA,'changedFiles':sorted(changes|{'/integrity-manifest.json'})})
    subprocess.run(['node','--test','tests/media-range-worker.test.mjs'],cwd=APP,check=True)

def cloudflare(suffix='', method='GET'):
    response = requests.request(method, CF_API+suffix, timeout=35,
        headers={'Authorization':'Bearer '+os.environ['CLOUDFLARE_API_TOKEN'],'Accept':'application/json'})
    response.raise_for_status()
    data = response.json()
    assert data['success']
    return data['result']

def live_manifest():
    response=requests.get(SITE+'/integrity-manifest.json', timeout=30,
                          headers={'Cache-Control':'no-cache','Accept-Encoding':'identity'})
    response.raise_for_status()
    return digest(response.content)

def deployment():
    project=cloudflare()
    assert project['production_branch']=='main'
    active=project['canonical_deployment']
    return {'id':active['id'], 'url':active['url'],
            'commit':(active.get('deployment_trigger') or {}).get('metadata',{}).get('commit_hash')}

def await_manifest(expected):
    for attempt in range(18):
        try:
            if live_manifest()==expected:
                return
        except requests.RequestException:
            pass
        if attempt<17:
            time.sleep(4)
    raise RuntimeError('Production integrity manifest did not converge')

def publish():
    proof=json.loads((OUTPUT/'validated-overlay.json').read_text())
    assert proof['status']=='PASS' and proof['approvedMain']==MAIN
    actual_main=subprocess.check_output(['git','ls-remote','origin','refs/heads/main'],cwd=APP,text=True).split()[0]
    assert actual_main==MAIN
    before=deployment()
    assert before['id']==BASELINE_PAGES_ID and live_manifest()==BASELINE_MANIFEST_SHA
    record('deployment-before.json',before)
    verify_env={k:v for k,v in os.environ.items() if k!='CLOUDFLARE_API_TOKEN'}
    try:
        subprocess.run(['npx','--yes','wrangler@4.171.0','pages','deploy','dist',
                        '--project-name='+PROJECT,'--branch=main','--commit-hash='+MAIN,
                        '--commit-message=Restore HTML revalidation headers','--commit-dirty=false'],
                       cwd=APP,check=True)
        await_manifest(PREVIEW_MANIFEST_SHA)
        current=deployment()
        assert current['id']!=before['id'] and current['commit']==MAIN, current
        record('deployment-after.json',current)
        for name, command in [
            ('conditional.json',[sys.executable,str(APP/'.github/scripts/verify_conditional_delivery.py'),str(DIST),SITE]),
            ('inventory.json',[sys.executable,str(WORKSPACE/'.github/scripts/verify_unchanged_delivery.py'),str(DIST),SITE]),
        ]:
            with (OUTPUT / name).open('w') as stdout:
                subprocess.run(command,cwd=APP,env=verify_env,stdout=stdout,check=True)
        assert deployment()==current and live_manifest()==PREVIEW_MANIFEST_SHA
        record('publication.json', {'status':'PASS','verifiedUTC':datetime.now(timezone.utc).isoformat(),
                                    'before':before,'current':current,'manifestSHA256':PREVIEW_MANIFEST_SHA})
    except Exception:
        failing=deployment()
        if failing['id']!=before['id'] and failing['commit']==MAIN:
            cloudflare('/deployments/'+before['id']+'/rollback',method='POST')
            await_manifest(BASELINE_MANIFEST_SHA)
            restored=deployment()
            assert restored['id']==before['id']
            record('rollback.json',{'status':'PASS','restored':restored,'afterFailure':failing})
        raise

if sys.argv[1]=='prepare':
    prepare(Path(sys.argv[2]))
elif sys.argv[1]=='publish':
    publish()
else:
    raise SystemExit('Expected prepare or publish')
