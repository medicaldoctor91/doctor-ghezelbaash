"""Deploy one approved, byte-pinned candidate to a dedicated Pages preview branch."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import sleep

import requests
from verify_unchanged_delivery import inventory

SITE = 'https://www.ghezelbaash.ir'
PROJECT = 'doctor-ghezelbaash'
PREVIEW_BRANCH = 'homepage-jsonld-coverage-preview-9035e13e'
SOURCE = '9035e13ef4ad91a5691bd1b389da0e6b2eb4eafa'
TREE = 'd7238cdbba5ed7902b68d8ea3b9df205eb377cf3'
MANIFEST = 'e17975cdbfa072339b0efd7feb968c8fff62a4fecefa276d0b3a62a9b702668c'
HOME = '7c2fb76d4f1a7cae72818ffdb89fb874a9db59f4eda42a6ebb4ea68cda38775b'
GRAPH = 'e17c6b7c7b38e015f99ff1e754aa59bfa8d8097a54bc2bd238145768c257b250'
CURRENT_DEPLOYMENT = 'ec1130dc-a43a-4d56-8ca6-f6a1222dd463'
CURRENT_MANIFEST = '7f5bb6c47e8f539960ba9c4131f4f3b0114e2d3fa7d5e6824e01549d9b628012'
CURRENT_HOME = 'ad70c79203f4cd885c808d8d2aedd269b81264ac690ab7639abb16748cda587b'

def read(url):
    response = requests.get(url, timeout=(8, 30), headers={
        'Cache-Control': 'no-cache', 'Accept-Encoding': 'identity',
    })
    response.raise_for_status()
    return response

def hash_body(body):
    return sha256(body).hexdigest()

def current_cloudflare_deployment():
    api = 'https://api.cloudflare.com/client/v4/accounts/' + os.environ['CLOUDFLARE_ACCOUNT_ID']
    response = requests.get(api + '/pages/projects/' + PROJECT, timeout=(8, 30), headers={
        'Authorization': 'Bearer ' + os.environ['CLOUDFLARE_API_TOKEN'],
    })
    response.raise_for_status()
    project = response.json()['result']
    assert project['production_branch'] == 'main' and PREVIEW_BRANCH != project['production_branch']
    return project['canonical_deployment']['id']

def production_state():
    return {
        'deploymentId': current_cloudflare_deployment(),
        'manifestSHA256': hash_body(read(SITE + '/integrity-manifest.json').content),
        'homepageSHA256': hash_body(read(SITE + '/').content),
    }

def verify_input(root):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()
    assert git('rev-parse', 'HEAD') == SOURCE and git('rev-parse', 'HEAD^{tree}') == TREE
    ref = 'refs/heads/codex/homepage-canonical-jsonld-coverage-20261211'
    assert git('ls-remote', 'origin', ref).split()[0] == SOURCE
    entries = inventory(root / 'dist')
    for name, digest in [('integrity-manifest.json', MANIFEST), ('index.html', HOME), ('graph.jsonld', GRAPH)]:
        assert entries[name]['sha256'] == digest, f'Unapproved preview bytes: {name}'
    sys.path.insert(0, str(root / '.github/scripts'))
    from browser_projection import require_current_home_profile_jsonld
    dist = root / 'dist'
    profile = require_current_home_profile_jsonld(dist/'graph.jsonld', (dist/'index.html').read_bytes())
    assert profile['profileVariant'] == 'expanded' and profile['nodes'] == 1916
    return dist, profile

def main(root, output):
    dist, profile = verify_input(root)
    before = production_state()
    assert before == {'deploymentId': CURRENT_DEPLOYMENT, 'manifestSHA256': CURRENT_MANIFEST,
                      'homepageSHA256': CURRENT_HOME}, 'Production baseline changed before preview'
    build = subprocess.run([
        'npx', '--yes', 'wrangler@4.171.0', 'pages', 'deploy', str(dist),
        '--project-name=' + PROJECT, '--branch=' + PREVIEW_BRANCH, '--commit-hash=' + SOURCE,
        '--commit-message=Preview expanded homepage structured data', '--commit-dirty=false',
    ], cwd=root,check=True,text=True,stdout=subprocess.PIPE)
    found = re.search(r'Take a peek over at (https://[a-f0-9]+\.doctor-ghezelbaash\.pages\.dev)', build.stdout)
    assert found, 'Cloudflare did not return its immutable preview URL'
    preview = found[1]
    print('Immutable preview URL:', preview, flush=True)
    for attempt in range(10):
        try:
            if hash_body(read(preview + '/integrity-manifest.json').content) == MANIFEST:
                break
        except requests.RequestException:
            pass
        if attempt < 9:
            sleep(3)
    else:
        raise RuntimeError('Preview manifest did not converge')
    homepage = read(preview + '/')
    assert hash_body(homepage.content) == HOME and 'noindex' in homepage.headers.get('X-Robots-Tag','')
    graph = read(preview + '/graph.jsonld')
    assert hash_body(graph.content) == GRAPH and graph.headers['Content-Type'].startswith('application/ld+json')
    after = production_state()
    assert before == after, 'Production baseline changed during preview'
    result = {'status':'PASS','observedUTC':datetime.now(timezone.utc).isoformat(),
              'previewURL':preview, 'previewBranch':PREVIEW_BRANCH,'sourceCommit':SOURCE,
              'manifestSHA256':MANIFEST,'homepageSHA256':HOME,'graphSHA256':GRAPH,
              'previewRobots':homepage.headers['X-Robots-Tag'],'productionBefore':before,'productionAfter':after,
              'projection':profile}
    output.mkdir(parents=True,exist_ok=True)
    (output/'preview.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2),flush=True)

if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve(), Path(os.environ['RUNNER_TEMP'])/'homepage-jsonld-preview')
