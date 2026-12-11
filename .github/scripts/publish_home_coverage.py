"""Promote only the exact reviewed website through the guarded Pages cutover."""
from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep
import json
import os
import re
import subprocess
import sys

import requests
from verify_unchanged_delivery import inventory

SITE = 'https://www.ghezelbaash.ir'
PROJECT = 'doctor-ghezelbaash'
CF_API = 'https://api.cloudflare.com/client/v4/accounts/884d1d90bd1fb6ecca14992c6c60d677/pages/projects/' + PROJECT
OLD_DEPLOYMENT = 'ec1130dc-a43a-4d56-8ca6-f6a1222dd463'
OLD_MANIFEST = '7f5bb6c47e8f539960ba9c4131f4f3b0114e2d3fa7d5e6824e01549d9b628012'
OLD_APP = '0ccc679a725fcc472f6f9322efbb3724cf016a0c'
CANDIDATE = '9035e13ef4ad91a5691bd1b389da0e6b2eb4eafa'
CANDIDATE_TREE = 'd7238cdbba5ed7902b68d8ea3b9df205eb377cf3'
APPROVED_MANIFEST = 'e17975cdbfa072339b0efd7feb968c8fff62a4fecefa276d0b3a62a9b702668c'
APPROVED_HOME = '7c2fb76d4f1a7cae72818ffdb89fb874a9db59f4eda42a6ebb4ea68cda38775b'
APPROVED_PREVIEW = 'https://33b72677.doctor-ghezelbaash.pages.dev'
ARCHIVE = 'eafb138d596a91504ed0af66e2557f52848e36b6'
ARCHIVE_DOI = '10.5281/zenodo.24354791'
GRAPH_DIGESTS = {
    'graph.jsonld': 'e17c6b7c7b38e015f99ff1e754aa59bfa8d8097a54bc2bd238145768c257b250',
    'graph.ttl': '885eb541f25e80b2921c360cdf3209f6eeedc1604a6f6efb05f588562035f9a4',
    'entity-facts.csv': '492cc89f1600eae82df9f89a01fa29a7aca1046f74044ca3a714a609a0427601',
}
HF = 'https://huggingface.co/datasets/doctor-ghezelbaash/dr-saeid-ghezelbaash-entity-data/resolve/'
HF_REVISION = '434098ef1086ec73b275c0fe26b9190343eb3677'
KAGGLE = 'https://www.kaggle.com/api/v1/datasets/download/saeedghezelbash/dr-saeed-ghezelbash-knowledge-graph-and-nlp-data/'
OUT = Path(os.environ.get('RUNNER_TEMP', '/tmp')) / 'home-coverage-production-evidence'


def require(value, message):
    if not value:
        raise RuntimeError(message)


def digest(body):
    return sha256(body).hexdigest()


def record(name, body):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(body, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def read(url):
    response = requests.get(url, timeout=(12, 50), headers={
        'Cache-Control': 'no-cache, no-store, max-age=0', 'Pragma': 'no-cache', 'Accept-Encoding': 'identity',
    })
    resource = url.split('?', 1)[0]
    require(response.ok, f'Public resource returned HTTP {response.status_code}: {resource}')
    return response.content


def main_sha():
    value = os.environ.get('HOME_IDENTITY_APPROVED_MAIN', '')
    require(re.fullmatch(r'[a-f0-9]{40}', value), 'Unconfigured approved main SHA')
    return value


def git(app, *args):
    return subprocess.check_output(['git', '-C', str(app), *args], text=True).strip()


def verify_main(app):
    main = main_sha()
    require(git(app, 'ls-remote', 'origin', 'refs/heads/main').split()[0] == main,
            'Remote main changed since the approved source freeze')
    return main


def verify_candidate(app):
    require(git(app, 'rev-parse', 'HEAD') == CANDIDATE, 'Candidate SHA differs')
    require(git(app, 'rev-parse', 'HEAD^{tree}') == CANDIDATE_TREE, 'Candidate tree differs')
    dist = app / 'dist'
    files = inventory(dist)
    require(files['integrity-manifest.json']['sha256'] == APPROVED_MANIFEST, 'Sealed manifest differs from the reviewed artifact')
    require(files['index.html']['sha256'] == APPROVED_HOME, 'Homepage differs from the reviewed artifact')
    require(all(files[name]['sha256'] == expected for name, expected in GRAPH_DIGESTS.items()), 'Candidate graph transport differs')
    source = json.loads((dist / 'release-provenance.json').read_bytes())
    require(source['sourceCommit'] == CANDIDATE and source['node'] == '22.19.0', 'Candidate provenance differs')
    policy = json.loads((dist / 'doi-policy.json').read_bytes())['currentArchive']
    require(policy['sourceCommit'] == ARCHIVE and policy['doi'] == ARCHIVE_DOI, 'Immutable archive binding differs')
    return dist, files


def verify_projection(app, html_body):
    require(digest(html_body) == APPROVED_HOME, 'Observed homepage bytes do not match the approved HTML')
    sys.path.insert(0, str(app / '.github/scripts'))
    from browser_projection import require_current_home_profile_jsonld
    projection = require_current_home_profile_jsonld(app / 'dist/graph.jsonld', html_body)
    require(projection['status'] == 'PASS' and projection['nodes'] == 1916, 'Homepage structure differs')
    return projection


def verify_preview():
    require(digest(read(APPROVED_PREVIEW + '/integrity-manifest.json')) == APPROVED_MANIFEST,
            'Approved preview seal differs')
    require(digest(read(APPROVED_PREVIEW + '/')) == APPROVED_HOME, 'Approved preview homepage differs')
    provenance = json.loads(read(APPROVED_PREVIEW + '/release-provenance.json'))
    require(provenance['sourceCommit'] == CANDIDATE, 'Approved preview source differs')


def verify_baseline(files):
    old_raw = read(SITE + '/integrity-manifest.json')
    require(digest(old_raw) == OLD_MANIFEST, 'Live website baseline manifest drift')
    require(json.loads(read(SITE + '/release-provenance.json'))['sourceCommit'] == OLD_APP,
            'Live website baseline source drift')
    baseline = json.loads(old_raw)['files']
    staged = {'/' + name: data for name, data in files.items() if name != 'integrity-manifest.json'}
    changed = {name for name in set(baseline) | set(staged)
               if (baseline.get(name) or {}).get('sha256') != (staged.get(name) or {}).get('sha256')}
    expected_new = {
        '/assets/guide-meta.cf080bd263bc.json', '/assets/guide.a38014298e3a.json',
        '/assets/reader.ad45734d481b.js',
    }
    expected_retired = {
        '/assets/guide-meta.da8bd0c31455.json', '/assets/guide.a765c4d7c488.json',
        '/assets/reader.c622b91a44f8.js',
    }
    expected_sealing = {'/_worker.js', '/release-provenance.json'}
    html = {name for name in changed if name.endswith('.html')}
    require(set(staged) - set(baseline) == expected_new, 'Unapproved added website paths')
    require(set(baseline) - set(staged) == expected_retired, 'Unapproved removed website paths')
    require(len(html) == 72 and '/index.html' in html and
            changed - html == expected_new | expected_retired | expected_sealing,
            'Website changes exceed the approved homepage and Reader payloads')
    return sorted(changed)


def verify_graph_parity():
    links = {
        'website': (SITE + '/', ''), 'huggingFaceMain': (HF + 'main/', ''),
        'huggingFacePinned': (HF + HF_REVISION + '/', ''),
        'kaggleDefault': (KAGGLE, '?raw=true'), 'kaggle47': (KAGGLE, '?datasetVersionNumber=47&raw=true'),
    }
    proof = {}
    for platform, (base, suffix) in links.items():
        files = {path: digest(read(base + path + suffix)) for path in GRAPH_DIGESTS}
        require(files == GRAPH_DIGESTS, f'{platform} public RDF transport differs')
        proof[platform] = files
    return proof


def prepare(app):
    main = verify_main(app)
    dist, files = verify_candidate(app)
    projection = verify_projection(app, (dist / 'index.html').read_bytes())
    changes = verify_baseline(files)
    verify_preview()
    parity = verify_graph_parity()
    record('candidate-verification.json', {
        'status': 'PASS', 'authoritativeMain': main, 'appCommit': CANDIDATE, 'appTree': CANDIDATE_TREE,
        'manifestSHA256': APPROVED_MANIFEST, 'homepageSHA256': APPROVED_HOME, 'publicGraphParity': parity,
        'websiteFiles': len(files), 'changesSinceProduction': changes, 'homepageProjection': projection,
        'approvedPreview': APPROVED_PREVIEW,
        'archiveWrites': False,
    })
    print('Exact website artifact and unchanged cross-platform RDF verified', flush=True)


def cloudflare(suffix='', method='GET'):
    response = requests.request(method, CF_API + suffix, timeout=(12, 45), headers={
        'Authorization': 'Bearer ' + os.environ['CLOUDFLARE_API_TOKEN'], 'Accept': 'application/json',
    })
    response.raise_for_status()
    data = response.json()
    require(data['success'], 'Cloudflare deployment API request was unsuccessful')
    return data['result']


def deployment():
    project = cloudflare()
    require(project['production_branch'] == 'main', 'Unexpected Cloudflare production branch')
    current = project['canonical_deployment']
    metadata = (current.get('deployment_trigger') or {}).get('metadata') or {}
    return {'id': current['id'], 'url': current['url'], 'branch': metadata.get('branch'),
            'commit': metadata.get('commit_hash'), 'message': metadata.get('commit_message')}


def wait_manifest(expected):
    for attempt in range(18):
        try:
            if digest(read(SITE + '/integrity-manifest.json')) == expected:
                return
        except requests.RequestException:
            pass
        if attempt < 17:
            sleep(4)
    raise RuntimeError('Production integrity manifest did not converge')


def wait_for_home_revalidation(current):
    """Allow Cloudflare edge convergence while requiring exact final validators."""
    deadline = monotonic() + 120
    receipt = OUT / 'edge-convergence.json'
    observations = json.loads(receipt.read_text()) if receipt.exists() else []
    consecutive = 0
    with requests.Session() as session:
        session.headers.update({'Accept-Encoding': 'identity', 'Cache-Control': 'no-cache'})
        while monotonic() < deadline:
            require(deployment() == current, 'Canonical deployment changed during edge convergence')
            try:
                full = session.get(SITE + '/', timeout=(6, 12))
                tag = full.headers.get('ETag')
                observation = {
                    'status': full.status_code, 'sha256': digest(full.content),
                    'etag': tag, 'cacheControl': full.headers.get('Cache-Control'),
                    'ray': full.headers.get('CF-Ray'),
                }
                matched = False
                if full.status_code == 200 and observation['sha256'] == APPROVED_HOME and tag:
                    conditional = session.get(SITE + '/', headers={'If-None-Match': tag}, timeout=(6, 12))
                    observation.update({
                        'conditionalStatus': conditional.status_code,
                        'conditionalETag': conditional.headers.get('ETag'),
                        'conditionalSize': len(conditional.content),
                        'conditionalSHA256': digest(conditional.content),
                        'conditionalRay': conditional.headers.get('CF-Ray'),
                    })
                    matched = (conditional.status_code == 304 and not conditional.content and
                               conditional.headers.get('ETag') == tag and
                               conditional.headers.get('Cache-Control') == full.headers.get('Cache-Control') and
                               'Content-Digest' not in conditional.headers)
            except requests.RequestException as exc:
                observation = {'requestError': type(exc).__name__}
                matched = False
            consecutive = consecutive + 1 if matched else 0
            observation['consecutiveExactPairs'] = consecutive
            observations.append(observation)
            record('edge-convergence.json', observations)
            if consecutive == 3:
                return
            sleep(6)
    raise RuntimeError('Production homepage did not converge on exact 304 responses')


def run_public_checks(app, dist):
    verify_env = {key: value for key, value in os.environ.items() if key != 'CLOUDFLARE_API_TOKEN'}
    script_dir = Path(__file__).resolve().parent
    scripts = {
        'conditional-and-ranges.json': app / '.github/scripts/verify_conditional_delivery.py',
        'public-inventory.json': script_dir / 'verify_unchanged_delivery.py',
    }
    for output, script in scripts.items():
        with (OUT / output).open('w', encoding='utf-8') as stdout:
            subprocess.run([sys.executable, str(script), str(dist), SITE], cwd=app,
                           env=verify_env, stdout=stdout, check=True)
    observed = read(SITE + '/')
    projection = verify_projection(app, observed)
    parity = verify_graph_parity()
    return projection, parity


def verify_after_cutover(app, dist, current):
    failures = []
    for attempt in range(1, 4):
        require(deployment() == current, 'Canonical deployment changed before public checks')
        try:
            return run_public_checks(app, dist)
        except (RuntimeError, subprocess.CalledProcessError, requests.RequestException) as exc:
            failures.append({'attempt': attempt, 'error': type(exc).__name__, 'detail': str(exc)})
            record('public-verification-retries.json', failures)
            if attempt == 3:
                raise
            sleep(15)
            wait_for_home_revalidation(current)


def publish(app):
    main = verify_main(app)
    proof = json.loads((OUT / 'candidate-verification.json').read_text())
    require(proof['status'] == 'PASS' and proof['authoritativeMain'] == main and
            proof['manifestSHA256'] == APPROVED_MANIFEST and proof['appCommit'] == CANDIDATE,
            'Exact reviewed build receipt is missing')
    dist, files = verify_candidate(app)
    before = deployment()
    require(before['id'] == OLD_DEPLOYMENT, 'Canonical deployment changed since approval')
    verify_baseline(files)
    verify_preview()
    require(deployment() == before and verify_main(app) == main, 'Production or main changed immediately before cutover')
    record('deployment-before.json', before)
    message = 'Publish reviewed homepage graph coverage ' + os.environ['GITHUB_RUN_ID'] + '/' + os.environ['GITHUB_RUN_ATTEMPT']

    def candidate_deployment(value):
        return value['id'] != before['id'] and value['branch'] == 'main' and value['commit'] == main and value['message'] == message

    candidate_id = None
    try:
        subprocess.run(['npx', '--yes', 'wrangler@4.171.0', 'pages', 'deploy', str(dist),
                        '--project-name=' + PROJECT, '--branch=main', '--commit-hash=' + main,
                        '--commit-message=' + message, '--commit-dirty=false'], cwd=app, check=True)
        wait_manifest(APPROVED_MANIFEST)
        current = deployment()
        require(candidate_deployment(current), 'Canonical deployment does not match the job-owned candidate')
        candidate_id = current['id']
        record('deployment-after.json', current)
        wait_for_home_revalidation(current)
        projection, parity = verify_after_cutover(app, dist, current)
        require(deployment() == current, 'Canonical deployment changed during verification')
        require(digest(read(SITE + '/integrity-manifest.json')) == APPROVED_MANIFEST, 'Manifest changed during verification')
        record('publication.json', {'status': 'PASS', 'before': before, 'current': current,
                                    'sourceCommit': CANDIDATE, 'approvedMain': main, 'approvedPreview': APPROVED_PREVIEW,
                                    'checkedUTC': datetime.now(timezone.utc).isoformat(),
                                    'manifestSHA256': APPROVED_MANIFEST, 'homepageSHA256': APPROVED_HOME,
                                    'homepageProjection': projection, 'publicGraphParity': parity,
                                    'archiveWrites': False})
    except Exception:
        failing = deployment()
        if candidate_deployment(failing) and (candidate_id is None or failing['id'] == candidate_id):
            require(deployment() == failing, 'Deployment changed immediately before rollback')
            cloudflare('/deployments/' + before['id'] + '/rollback', method='POST')
            wait_manifest(OLD_MANIFEST)
            restored = deployment()
            require(restored['id'] == before['id'], 'Rollback did not restore the original deployment')
            record('rollback.json', {'status': 'PASS', 'restored': restored, 'afterFailure': failing})
        else:
            record('rollback-skipped.json', {'status': 'NO_OWNED_CANDIDATE', 'observed': failing,
                                             'expectedCandidateId': candidate_id})
        raise


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('prepare', 'publish'))
    parser.add_argument('app', type=Path)
    args = parser.parse_args()
    (prepare if args.operation == 'prepare' else publish)(args.app.resolve())


if __name__ == '__main__':
    main()
