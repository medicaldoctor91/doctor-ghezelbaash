"""Match semantic edits to review evidence outside the published tree.

A changed docs/semantic-changes.json maps canonical URLs to exact before/after
HTML hashes and decisions. The record is for human review, not authorization.
It never overrides identity, evidence, rendering or editorial checks.
"""

from hashlib import sha256
import re
from urllib.parse import urlsplit

if __package__:
    from . import pages, strict_json
else:
    import pages, strict_json

require = pages.require


def _record(root):
    path = root.parent / 'docs' / 'semantic-changes.json'
    require(not path.parent.is_symlink() and not path.is_symlink(), 'Linked semantic change record')
    return path.read_bytes() if path.exists() else None


def _page_files(root, urls):
    paths = {}
    for path in root.rglob('*.html'):
        url = pages.ORIGIN + pages.route(path.relative_to(root))
        if url in urls:
            require(url not in paths and not path.is_symlink(), f'Ambiguous review target {url}')
            paths[url] = path
    require(paths.keys() == urls, 'Missing reviewed HTML')
    return paths


def _body(path):
    # This checks static support only. Reviewers must check rendered visibility
    # and whether the quote actually supports the specific scope of the claim.
    doc = pages.load_page(path)
    for el in doc.xpath('//body//*[@style]'):
        if re.search(r'(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\b',
                     el.get('style'), re.I):
            el.set('hidden', '')
    fragments = doc.xpath(
        '//body//text()[not(ancestor::script or ancestor::style or ancestor::template '
        'or ancestor::noscript or ancestor::*[@hidden])]')
    return ' '.join(''.join(fragments).split())


def _edges(rows, url):
    require(isinstance(rows, list) and all(
        isinstance(row, list) and len(row) == 4 and all(isinstance(v, str) for v in row)
        for row in rows), f'Invalid reviewed tuple at {url}')
    result = {tuple(row) for row in rows}
    require(len(result) == len(rows) and len({r[1:] for r in result}) <= 1,
            f'Use one decision per claim at {url}')
    return result


def _check_page(url, record, old_file, new_file, additions, removals):
    require(isinstance(record, dict) and set(record) == {'before_sha256', 'after_sha256', 'decisions'}
            and record['before_sha256'] == sha256(old_file.read_bytes()).hexdigest()
            and record['after_sha256'] == sha256(new_file.read_bytes()).hexdigest(),
            f'Review does not match HTML hashes at {url}')
    decisions = record['decisions']
    require(isinstance(decisions, list) and decisions, f'Missing decisions at {url}')
    body = _body(new_file) if additions else ''
    fields = {'add', 'remove', 'reviewer', 'reason', 'source'}
    for row in decisions:
        require(isinstance(row, dict) and set(row) in (fields, fields | {'quote'})
                and all(isinstance(row[k], str) and row[k].strip()
                        for k in ('reviewer', 'reason', 'source')),
                f'Incomplete decision at {url}')
        source = urlsplit(row['source'])
        require(source.scheme in ('http', 'https') and source.hostname and '*' not in source.hostname
                and source.username is None and not any(c.isspace() for c in row['source']),
                f'Invalid source URL at {url}')
        add, remove = (_edges(row[k], url) for k in ('add', 'remove'))
        require((add or remove) and add <= additions and remove <= removals,
                f'Unused or duplicate decision at {url}')
        if add:
            quote = row.get('quote')
            require(isinstance(quote, str) and quote.strip() and ' '.join(quote.split()) in body,
                    f'No supporting body quote at {url}')
        additions -= add
        removals -= remove
    require(not additions and not removals, f'Unreviewed changes at {url}: {sorted(additions | removals)[:2]}')
    return len(decisions)


def check(previous, root, old_roles, new_roles, *, review=None):
    """Compare (format, subject, predicate, object) on corresponding URLs.

    Adding a second serialization of a retained fact on the same page adds
    no new claim. Losing a serialization is still a change. A previous review
    file cannot apply again just because it remains in the repository.
    """
    require(old_roles.keys() == new_roles.keys(), 'Different semantic comparison URLs')
    if review is None:
        raw, prior = _record(root), _record(previous)
        review = {}
        if raw is not None and raw != prior:
            current = strict_json.loads(raw)
            previous_rows = strict_json.loads(prior) if prior is not None else {}
            require(isinstance(current, dict) and isinstance(previous_rows, dict),
                    'Expected semantic changes keyed by URL')
            require(current, 'Empty semantic change record')
            # Keep historical evidence in the file without reusing its decisions.
            review = {url: row for url, row in current.items()
                      if url not in previous_rows or row != previous_rows[url]}
    require(isinstance(review, dict), 'Expected semantic changes keyed by URL')
    changes = {}
    result = {'added': 0, 'removed': 0, 'reviewed': 0}
    for url in sorted(old_roles):
        before, after = old_roles[url], new_roles[url]
        added, removed = after - before, before - after
        require(not any(row[2] == 'pageURL' for row in added | removed),
                f'Changed page identity at {url}')
        result['added'] += len(added)
        result['removed'] += len(removed)
        retained = {row[1:] for row in before & after}
        claims = {row for row in added if row[1:] not in retained}
        if claims or removed:
            changes[url] = claims, removed
    for url in sorted(changes.keys() - review.keys()):
        added, removed = changes[url]
        raise ValueError(f'Unreviewed semantic change at {url}: added {sorted(added)[:2]}, '
                         f'removed {sorted(removed)[:2]}')
    require(review.keys() == changes.keys(), 'Unused semantic review URL')
    if changes:
        old_files = _page_files(previous, changes.keys())
        new_files = _page_files(root, changes.keys())
        for url, (add, remove) in changes.items():
            result['reviewed'] += _check_page(url, review[url], old_files[url], new_files[url], add, remove)
    return result
