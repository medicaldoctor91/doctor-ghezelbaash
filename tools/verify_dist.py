#!/usr/bin/env python3
"""Read-only byte verification of an extracted release or a newly sealed dist.

No build, dependency installation, write, network access, or deployment occurs.
Use --expected-manifest-sha256 to bind this check to a specific release.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath

if __package__:
    from . import strict_json
else:
    import strict_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dist', nargs='?', default='dist')
    parser.add_argument('--expected-manifest-sha256')
    args = parser.parse_args()
    root = Path(args.dist).resolve()
    errors = []
    manifest_path = root / 'integrity-manifest.json'
    try:
        if manifest_path.is_symlink():
            raise ValueError('The integrity manifest must be a regular file')
        raw = manifest_path.read_bytes()
        manifest = strict_json.loads(raw)
        if not isinstance(manifest, dict) or manifest.get('algorithm') != 'sha256' or not isinstance(manifest.get('files'), dict):
            raise ValueError('Expected algorithm sha256 and a files object')
    except (OSError, ValueError) as exc:
        print(json.dumps({'status': 'FAIL', 'error': str(exc)}))
        return 1
    manifest_hash = hashlib.sha256(raw).hexdigest()
    if args.expected_manifest_sha256 and manifest_hash != args.expected_manifest_sha256.lower():
        errors.append({'path': '/integrity-manifest.json', 'error': 'Pinned manifest SHA-256 mismatch'})
    expected = {'integrity-manifest.json'}
    checked = 0
    for name, entry in manifest['files'].items():
        rel = PurePosixPath(name.lstrip('/'))
        if (not rel.parts or '..' in rel.parts or name != '/' + rel.as_posix()
                or name == '/integrity-manifest.json' or not isinstance(entry, dict)):
            errors.append({'path': name, 'error': 'Unsafe or invalid manifest path'})
            continue
        path = root.joinpath(*rel.parts)
        expected.add(rel.as_posix())
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            errors.append({'path': name, 'error': 'Symlink or path outside dist'})
            continue
        try:
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if len(data) != entry.get('bytes') or digest != entry.get('sha256'):
                errors.append({'path': name, 'error': 'Byte size or SHA-256 mismatch',
                               'actual_bytes': len(data), 'actual_sha256': digest})
            checked += 1
        except OSError as exc:
            errors.append({'path': name, 'error': str(exc)})
    actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() or p.is_symlink()}
    extra = sorted(actual - expected)
    missing = sorted(expected - actual)
    result = {'status': 'PASS' if not errors and not extra and not missing else 'FAIL',
              'manifest_sha256': manifest_hash, 'manifest_entries': len(manifest['files']),
              'files_checked': checked, 'total_files': len(actual),
              'missing': missing, 'unexpected': extra, 'errors': errors}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
