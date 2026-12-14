"""Select a PR comparison from the two distributions without using branch names as exemptions."""
import argparse
import os
from pathlib import Path

if __package__:
    from . import check_upgrade, pages, quality
else:
    import check_upgrade, pages, quality


def _policy_inputs(repo):
    # A validation-only PR needs to exercise its changed code. Ignore bytecode
    # produced by importing this script and unrelated documentation.
    patterns = ('tools/*.py', 'tools/contexts/*.jsonld', 'tests/*.py', 'tests/*.mjs', 'tests/fixtures/*',
                'requirements.txt', '.github/workflows/*.yml', 'docs/semantic-changes.json')
    return {file.relative_to(repo): file.read_bytes()
            for pattern in patterns for file in repo.glob(pattern) if file.is_file()}


def comparison(previous, current, *, markup_only=False):
    if previous.resolve() == current.resolve():
        raise ValueError('Use separate checkouts for the PR base and head')
    if not previous.is_dir() or not current.is_dir():
        raise ValueError('Missing base or head distribution')
    # A promised markup-only edit must never relax its checks by changing the UI.
    if markup_only:
        return 'strict', 'explicit markup-only scope'
    delta = quality.diff(previous, current)
    paths = set(delta['changed'] + delta['added'] + delta['removed'])
    if not paths:
        if _policy_inputs(previous.parent) != _policy_inputs(current.parent):
            return 'strict', 'validation inputs changed'
        return 'ordinary', 'no distribution changes'
    if any(p.endswith('.html') for p in delta['added'] + delta['removed']):
        return 'mixed', 'HTML inventory changed'
    if delta['changed_static_text']:
        return 'mixed', 'static UI changed'
    if 'sitemap.xml' in paths and pages.sitemap(previous) != pages.sitemap(current):
        return 'mixed', 'public routes changed'
    if paths & {'fact-map.json', 'editorial-answer-map.json'}:
        if check_upgrade.review_sets(previous) != check_upgrade.review_sets(current):
            return 'mixed', 'answer review cohorts changed'
    return 'strict', 'payload changed with the same HTML routes, text and review cohorts'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous', type=Path)
    parser.add_argument('current', type=Path)
    parser.add_argument('--markup-only', action='store_true')
    args = parser.parse_args()
    mode, reason = comparison(args.previous, args.current, markup_only=args.markup_only)
    print(f'PR comparison: {mode} ({reason})')
    if 'GITHUB_OUTPUT' in os.environ:
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
            print(f'mode={mode}', file=output)
