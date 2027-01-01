"""Keep the preceding production release usable across a change of deployment."""
from fnmatch import fnmatchcase
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import subprocess
import unittest

from tools.check_dist_dependencies import Document, parse_headers, reader_release_error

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

# Public /assets/ paths and SHA-256 from the original Git blobs in
# 710ce463ca51e3e167349f8ccf9ef571503c296d, independent of surviving copies.
RELEASE_710CE463 = {
    'guide-meta.d3111903b822.json': 'd3111903b822b4334ac98690304be66e5bd7141ef11cfed1f702c0a6e9895037',
    'guide.fcc904c0e619.json': 'fcc904c0e619427c5cd8b8e3f5936373a95b7313ceaef56f995817fb433fec62',
    'reader.66d2568817b8.js': '66d2568817b85db9d8af8047688c1aaeb1196d21366006a2c7a8e6fd3121eae7',
}

# Tabs opened on the 131cc65a deployment can request these files after a release.
RELEASE_131CC65A = {
    'site.419202574ba5.css': '419202574ba5184e2572eebefed25501a0e6af512f60991679d57777d982ef9f',
    'guide-meta.3e65348f1c76.json': '3e65348f1c763c22ea0d3ae4754052006722746b42867c710c4fea61086e9c33',
    'guide.91c718b9fd57.json': '91c718b9fd57e427d67c5d0cb4ddd37b274db9fd9e40b1e394e36376fe3c4fdd',
    'guide-search.c2e648800348.json': 'c2e6488003483660967c84e3aa0686fdb5bae4e8c68ec1380ac6cc3bb4204b1b',
    'guide-search-engine.8050d58e7edd.js': '8050d58e7edd2b5da19952059a41d0b84c1d13ae5474ebae8926f26a956b38da',
    'reader.620230e68089.js': '620230e68089b7fed30f8ebfc4fbfb8181a622ee6ebabd495f99fbbbdbddc4b2',
}
# The previous Reader fetches its metadata lazily, even after a new
# deployment. A new profile must not change either of these old responses.
RELEASE_500D1A2D = {
    'guide-meta.54ef4e096ba8.json': '54ef4e096ba8e8a976e06c5a2a60e2d92f53cc2a51b9b3463cefd71c674dd014',
    'guide.476180dca2b5.json': '476180dca2b5edba6f97f8922878d7bf8c50de93da3327837139697f95627cc0',
}
# HTML received just before deployment still expects this exact Reader via SRI.
RELEASE_E6273EFE = {
    'reader.4f8274f0ddf8.js': '4f8274f0ddf8362336e01c7439e1713b49fdaad76b308dc9be6f555eac777e8e',
}
# Keep the guide used by tabs opened on the bcba9c0e edition.
RELEASE_BCBA9C0E = {
    'guide.3828fb1ebe1a.json': '3828fb1ebe1a13011148924d3dffdab7a90207987933260c4b185196d6c15045',
    'guide-meta.c841d93fa86e.json': 'c841d93fa86e7348427aae48211560c04d1d53aa5a007f6f74d1c562bdb093b7',
    'guide-search.040106618c14.json': '040106618c14de1da91c3e10c44c5b2c519fb857f98c0d1d1fba81e973034a9e',
}
RELEASE_A98397BD = {
    'guide.70189516b44d.json': '70189516b44dea221a56c32099bedb0aeed6f0115f53a65bbaf5ac7b50825d32',
    'guide-meta.9c2ef4184b6f.json': '9c2ef4184b6fdb18cf0d4e44b184f0bc52e3e4503901b99b11ea5ae0479fa012',
    'guide-search.c4f60a503645.json': 'c4f60a5036456a78485f50ed4f06097a6ba8b29def5783b5d7ede2aba85f758f',
}
PINNED = PREVIOUS | RELEASE_710CE463 | RELEASE_131CC65A | RELEASE_500D1A2D | RELEASE_E6273EFE | RELEASE_BCBA9C0E | RELEASE_A98397BD

# Preserve each immutable file used by the preceding Reader at its own URL.
# These files consume no Pages rewrites when the active assets rotate.
DIRECT = {
    # Open tabs from 9bf4dc0 still need the exact stylesheet and Reader.
    'reader.513d122103cb.js': '513d122103cbc6de185e1f14481e05a215d081ea752b1b02ccffaba1cabff627',
    'site.b36fbb77ec4c.css': 'b36fbb77ec4c3d7d1cc43669adf2a60ce8c786b897050650b107c35a4ffe95f4',
    # Tabs on 9bf4dc0 have a shared search index and a matching guide and metadata.
    'guide.d9ce771f2b7a.json': 'd9ce771f2b7a66e791927df686cd7b33f3a4590fa57e2a2ca39ce1424bf23c2b',
    'guide-meta.6eafe1c96a09.json': '6eafe1c96a0951a1062ec9ad93acbdfc1f5748aebe659c1fd801b618cc8bbe0d',
    'guide-search.d03d6ed7fc94.json': 'd03d6ed7fc94e7b5ca724a326ac71064806c7e2aefe9c2bb57eddb9d245b272c',
    # Tabs opened on 44789a6d retain their complete guide and prior profile.
    'guide.1e86e23dc949.json': '1e86e23dc9498d525a14d23b9a87eee00cf1f4cb27214554ef422e267783d48c',
    'guide-meta.8229ddcb3ccb.json': '8229ddcb3ccb0297c9a399a5ecbe3062a8ac3bd7046df1f0d5c550ad7821c092',
    'guide.f77ed977b04d.json': 'f77ed977b04dc68ac454ebb5df56d3e84aec74effe0b035937dbd9fd9773b33e',
    'guide-meta.52f4fb142a65.json': '52f4fb142a650c1a9e61b69e38ed159d09e8b664f8c9efd9f183e8f4a8f74cd9',
    'guide-search.98bcec57a890.json': '98bcec57a8905fbfa45ed3dc2d46bdc2618b5db0ec4b81a6ce8044b2ce127400',
    'reader.e378ba8633c2.js': 'e378ba8633c2214fc174cbaca92be657e546e6a4ab2bfb083ddd9291f256152f',
    'site.97289b7efb3f.css': '97289b7efb3f6a1f249376a7d1cbbaa8952e0d1a51e9c2229e451ebb9fd6ab38',
}


class OpenTabs(unittest.TestCase):
    def check_rewrite(self, filename, digest, rows, read):
        original = '/assets/' + filename
        matches = [row for row in rows if row[0] == original]
        self.assertEqual(len(matches), 1, f'{original}: missing or duplicate rewrite')
        _, target, status = matches[0]
        self.assertEqual(status, '200', f'{original}: expected an internal rewrite')
        self.assertTrue(target.startswith('/compat/') and Path(target).name == filename
                        and '..' not in Path(target).parts, f'{original}: wrong target {target}')
        self.assertNotIn(target, {row[0] for row in rows}, f'{original}: chained rewrite')
        payload = read(target)
        self.assertIsNotNone(payload, f'{original}: missing retained bytes at {target}')
        self.assertEqual(sha256(payload).hexdigest(), digest, f'{original}: wrong retained bytes')
        return target

    def test_pinned_urls_serve_original_bytes_without_a_client_redirect(self):
        routes = json.loads((DIST / '_routes.json').read_bytes())
        rows = [line.split() for line in (DIST / '_redirects').read_text().splitlines()
                if line.strip() and not line.lstrip().startswith('#')]
        headers, _ = parse_headers((DIST / '_headers').read_text())

        def read(path):
            file = DIST / path[1:]
            return file.read_bytes() if file.is_file() else None

        def worker_handles(path):
            return (any(fnmatchcase(path, rule) for rule in routes['include'])
                    and not any(fnmatchcase(path, rule) for rule in routes['exclude']))

        for filename, expected in PINNED.items():
            with self.subTest(filename=filename):
                original = '/assets/' + filename
                target = self.check_rewrite(filename, expected, rows, read)
                self.assertFalse(worker_handles(original))
                self.assertFalse(worker_handles(target))
                self.assertFalse((DIST / original[1:]).exists())
        for rule in ('/assets/*', '/compat/*'):
            self.assertIn('immutable', headers[rule]['cache-control'])
        self.assertIn('noindex', headers['/compat/*']['x-robots-tag'])

    def test_pinned_files_at_original_paths_are_direct_and_immutable(self):
        rules = {line.split()[0] for line in (DIST / '_redirects').read_text().splitlines()
                 if line.startswith('/')}
        routes = json.loads((DIST / '_routes.json').read_bytes())
        headers, _ = parse_headers((DIST / '_headers').read_text())
        self.assertIn('immutable', headers['/assets/*']['cache-control'])
        self.assertIn('noindex', headers['/assets/guide*']['x-robots-tag'])
        self.assertTrue(DIRECT.keys().isdisjoint(PINNED))
        for name, digest in DIRECT.items():
            path = '/assets/' + name
            with self.subTest(path=path):
                self.assertNotIn(path, rules)
                self.assertFalse(any(fnmatchcase(path, rule) for rule in routes['include'])
                                 and not any(fnmatchcase(path, rule) for rule in routes['exclude']))
                self.assertEqual(sha256((DIST / 'assets' / name).read_bytes()).hexdigest(), digest)
        for name in DIRECT:
            if name.startswith('guide.'):
                data = json.loads((DIST / 'assets' / name).read_bytes())
                self.assertIn(data['metadataPath'], {'/assets/' + n for n in DIRECT})

    def test_signatures_reject_a_stale_resource_from_an_intact_old_bundle(self):
        groups, docs, refs = {}, [], []
        for mark in ('a', 'b'):
            signature = mark * 64
            suffix = '.' + mark * 12 + '.json'
            guide, meta, search = ['assets/' + name + suffix
                                   for name in ('guide', 'guide-meta', 'guide-search')]
            groups[signature] = [guide, meta, search]
            shell = Document(guide + '#html', 'https://www.ghezelbaash.ir/')
            shell.signatures = [signature]
            docs.append(shell)
            refs.append(dict(source=guide, attribute='metadataPath', url='/' + meta))
            refs.append(dict(source=shell.label, attribute='meta@guide-search-resource', url='/' + search))
            if mark == 'a':
                groups[signature].append('index.html')
                refs.extend([dict(source='index.html', attribute='meta@guide-reader-resource', url='/' + guide),
                             dict(source='index.html', attribute='meta@guide-search-resource', url='/' + search)])
        self.assertIsNone(reader_release_error(groups, docs, refs))
        for link in refs:
            with self.subTest(link=link):
                good = link['url']
                mark = Path(good).stem.rsplit('.', 1)[1][0]
                link['url'] = good.replace(mark * 12, ('a' if mark == 'b' else 'b') * 12)
                self.assertNotEqual(good, link['url'])
                self.assertIsNotNone(reader_release_error(groups, docs, refs))
                link['url'] = good
        # One signature may support two metadata versions, but each guide
        # must have its own metadata. All live HTML must use one version.
        key = 'a' * 64
        first = groups[key][0]
        second, other = ['assets/' + name + '.' + 'c' * 12 + '.json'
                         for name in ('guide', 'guide-meta')]
        doc = Document(second + '#html', 'https://www.ghezelbaash.ir/')
        doc.signatures = [key]
        docs.append(doc)
        groups[key].extend([second, other, 'focused.html'])
        refs.extend([dict(source=second, attribute='metadataPath', url='/' + other),
                     dict(source=doc.label, attribute='meta@guide-search-resource', url='/' + groups[key][2]),
                     dict(source='focused.html', attribute='meta@guide-reader-resource', url='/' + first),
                     dict(source='focused.html', attribute='meta@guide-search-resource', url='/' + groups[key][2])])
        self.assertIsNone(reader_release_error(groups, docs, refs))
        for offset, wrong in ((-4, groups[key][1]), (-3, groups['b' * 64][2]), (-2, second)):
            old = refs[offset]['url']
            refs[offset]['url'] = '/' + wrong
            self.assertIsNotNone(reader_release_error(groups, docs, refs))
            refs[offset]['url'] = old
        groups[key].remove(other)
        self.assertIsNotNone(reader_release_error(groups, docs, refs))
        groups[key].append(other)
        self.assertIsNone(reader_release_error(groups, docs, refs))
        groups['b' * 64].append('focused.html')
        self.assertIsNotNone(reader_release_error(groups, docs, refs))
        groups['b' * 64].pop()
        groups['b' * 64].pop()
        self.assertIsNotNone(reader_release_error(groups, docs, refs))

    def test_reject_retired_asset_loss_redirects_and_substitution(self):
        for name, digest in RELEASE_710CE463.items():
            path, target = '/assets/' + name, '/compat/710ce463/' + name
            row = [path, target, '200']
            for rules, files, reason in (
                ([], {}, 'missing or duplicate rewrite'),
                ([row, row], {}, 'missing or duplicate rewrite'),
                ([row], {}, 'missing retained bytes'),
                ([row], {target: b'wrong'}, 'wrong retained bytes'),
                ([[path, target, '301']], {}, 'expected an internal rewrite'),
                ([[path, '/assets/other.js', '200']], {}, 'wrong target'),
                ([row, [target, path, '200']], {}, 'chained rewrite'),
            ):
                with self.subTest(path=path, fault=reason), self.assertRaisesRegex(AssertionError, reason):
                    self.check_rewrite(name, digest, rules, files.get)

    def test_public_urls_on_local_preview(self):
        # Exercise the shipped rules over loopback. HTTPConnection never follows a redirect.
        with subprocess.Popen(['node', 'tools/preview.mjs', '0'], cwd=DIST.parent,
                              stdout=subprocess.PIPE, text=True) as server:
            try:
                address = re.search(r'http://127\.0\.0\.1:(\d+)/', server.stdout.readline())
                self.assertIsNotNone(address, 'Local preview did not start')
                for name, digest in (PINNED | DIRECT).items():
                    with self.subTest(name=name):
                        client = HTTPConnection('127.0.0.1', int(address[1]), timeout=10)
                        try:
                            client.request('GET', '/assets/' + name)
                            response = client.getresponse()
                            self.assertEqual(response.status, 200)
                            self.assertIsNone(response.getheader('Location'))
                            self.assertEqual(sha256(response.read()).hexdigest(), digest)
                        finally:
                            client.close()
            finally:
                server.terminate()

    def test_current_html_and_runtime_do_not_select_retained_copies(self):
        # A stale Reader can render stale clinical metadata even with a valid SRI.
        stale = [b'/compat/'] + [b'/assets/' + name.encode() for name in PINNED | DIRECT]
        for path in [*DIST.rglob('*.html'), *(DIST / 'assets').rglob('*.*')]:
            if path.is_file():
                # Pinned files can reference their own release. All active
                # pages, guides and scripts must refer to the current one.
                if path.parent == DIST / 'assets' and path.name in DIRECT:
                    self.assertEqual(sha256(path.read_bytes()).hexdigest(), DIRECT[path.name])
                    continue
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
