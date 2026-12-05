#!/usr/bin/env bash
# Verify official run lineage, both downloaded archives and the original failure at the metadata gate.
set -euo pipefail
work="$1"
source_commit='abda9fcb52a4d255568fb10a0dbb9854e9a1c2c1'
base='https://api.github.com/repos/medicaldoctor91/doctor-ghezelbaash/actions'
auth=()
if [[ -n "${GH_TOKEN:-}" ]]; then auth=(-H "Authorization: Bearer $GH_TOKEN"); fi
for pair in "47552807399 success" "47553550374 failure"; do
  read -r run status <<< "$pair"
  curl -fsSL --retry 2 "${auth[@]}" "$base/runs/$run" > "$work/github-run-$run.json"
  jq -e --arg sha "$source_commit" --arg status "$status" '.status=="completed" and .head_branch=="main" and .head_sha==$sha and .conclusion==$status and .event=="workflow_dispatch" and .path==".github/workflows/mutable-platform-release.yml"' "$work/github-run-$run.json"
done
cd "$work"
echo '0581559772fdc5054cde2348a3bfa83adc13e7d08de92c78d74e5913182d7632  frozen.zip' | sha256sum --check
echo '7d41b0785b62fe579cbf5bfd3aba431f9dfd87808f91d70dfe5f6b388dd21066  publication-evidence.zip' | sha256sum --check
unzip -p frozen.zip candidate.tar.gz | tar -xz
python - <<'PY'
import json, pathlib, zipfile
work = pathlib.Path('mutable-release')
with zipfile.ZipFile('publication-evidence.zip') as archive:
    assert 'notebook-submission-attempt.json' not in archive.namelist()
    assert json.loads(archive.read('release-plan.json')) == json.loads((work/'release-plan.json').read_bytes())
    pending = json.loads(archive.read('kaggle-pending.json'))
    assert pending['status']=='pending' and pending['reason']=='AssertionError: Public Kaggle subtitle differs'
PY
