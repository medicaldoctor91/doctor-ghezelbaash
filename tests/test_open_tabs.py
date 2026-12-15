"""Keep the preceding production release usable across a change of deployment."""
from fnmatch import fnmatchcase
from hashlib import sha256
import json
from pathlib import Path
import unittest

from tools.check_dist_dependencies import parse_headers

DIST = Path(__file__).resolve().parents[1] / 'dist'

# Historical evidence for tabs already holding the HTML from 9d6b775e.
# These digests bind only old URLs. The current Reader can change independently.
PREVIOUS = {
    'guide-meta.cf080bd263bc.json': 'cf080bd263bc2556a37e1ab089e3128f9d1edf295fb3fb3982eefe22c6cf9dae',
    'guide-search.5fc720249c72.json': '5fc720249c72bc966f63cdf402ed71426a6f47de1167e683e9822979475d106c',
    'guide.a38014298e3a.json': 'a38014298e3aa9bec9ee2910b68a6375d0c8a22e15a5583d0362f3be7e0ba64f',
    'reader.ad45734d481b.js': 'ad45734d481bd68ab61620a0d87639267e5ee50e4217bb1d55702b72dd77ad14',
    'site.001144c7994b.css': '001144c7994b22e51a3478e9eb26d5b2d310c02493d0ec519c44daba93717fff',
}


class OpenTabs(unittest.TestCase):
    def test_pinned_urls_serve_original_bytes_without_a_client_redirect(self):
        routes = json.loads((DIST / '_routes.json').read_bytes())
        rows = [line.split() for line in (DIST / '_redirects').read_text().splitlines()
                if line.strip() and not line.lstrip().startswith('#')]
        aliases = {source: (target, status) for source, target, status in rows}
        headers, _ = parse_headers((DIST / '_headers').read_text())

        def worker_handles(path):
            return (any(fnmatchcase(path, rule) for rule in routes['include'])
                    and not any(fnmatchcase(path, rule) for rule in routes['exclude']))

        for filename, expected in PREVIOUS.items():
            with self.subTest(filename=filename):
                original = '/assets/' + filename
                target, status = aliases[original]
                self.assertEqual(status, '200')
                self.assertNotIn(target, aliases)
                self.assertFalse(worker_handles(original))
                self.assertFalse(worker_handles(target))
                self.assertTrue(target.startswith('/compat/'))
                self.assertEqual(Path(target).name, filename)
                self.assertFalse((DIST / original[1:]).exists())
                self.assertEqual(sha256((DIST / target[1:]).read_bytes()).hexdigest(), expected)
        for rule in ('/assets/*', '/compat/*'):
            self.assertIn('immutable', headers[rule]['cache-control'])
        self.assertIn('noindex', headers['/compat/*']['x-robots-tag'])

    def test_current_html_and_runtime_do_not_select_retained_copies(self):
        # A stale Reader can render stale clinical metadata even with a valid SRI.
        stale = [b'/compat/'] + [b'/assets/' + name.encode() for name in PREVIOUS]
        for path in [*DIST.glob('*.html'), *(DIST / 'assets').glob('*.*')]:
            if path.is_file():
                payload = path.read_bytes()
                for url in stale:
                    self.assertFalse(url in payload, f'Current {path.name} refers to {url!r}')

    def test_retained_assets_keep_their_immutable_route(self):
        rules = [line.split() for line in (DIST / '_redirects').read_text().splitlines()]
        for script in (DIST / 'compat').rglob('*.*'):
            if not script.is_file():
                continue
            original = '/assets/' + script.name
            with self.subTest(script=script):
                self.assertEqual(script.stem.rsplit('.', 1)[-1], sha256(script.read_bytes()).hexdigest()[:12])
                self.assertEqual([r for r in rules if r and r[0] == original],
                                 [[original, '/' + script.relative_to(DIST).as_posix(), '200']])
                self.assertFalse((DIST / original[1:]).exists())
                for page in DIST.rglob('*.html'):
                    self.assertFalse(original in page.read_text(), page)
