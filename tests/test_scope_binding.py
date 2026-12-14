"""Guard the per-document signature relation independently of asset digests."""
from pathlib import Path
import unittest

from tools.check_dist_dependencies import Document

SITE = 'https://www.ghezelbaash.ir'
ROOT = Path(__file__).resolve().parents[1] / 'dist'
MARKER = '<meta name="guide-source-signature" content="one">'
SCOPE = '<script type="application/json" id="guide-reader-scope">{"sourceSignature":"one"}</script>'


def error(raw, path='example.html'):
    page = Document(path, SITE)
    page.feed(raw)
    page.close()
    return page.reader_error()


class ReaderBinding(unittest.TestCase):
    def test_contrasts(self):
        def focused(marker, scope):
            return '<html data-route-view="focused"><head>' + marker + '</head><body>' + scope
        self.assertIsNone(error(focused(MARKER, SCOPE)))
        self.assertIsNone(error(focused(MARKER, SCOPE).replace('one', 'new')))
        self.assertIsNone(error('<head>' + MARKER + '</head>', 'index.html'))
        self.assertIsNone(error('<body>Ordinary standalone page</body>'))
        for marker, scope in [
            (MARKER, SCOPE.replace('{', '{"sourceSignature":"stale",')),
            ('', SCOPE), (MARKER, ''), (MARKER, SCOPE.replace('one', 'stale')),
            (MARKER * 2, SCOPE), (MARKER, SCOPE * 2), (MARKER, SCOPE.replace('{', '')),
            (MARKER, SCOPE.replace('sourceSignature', 'another')),
            ('', MARKER + SCOPE), (MARKER, SCOPE.replace('</script>', '')),
            (MARKER, SCOPE.replace('script', 'div')), ('', ''),
        ]:
            with self.subTest(marker=marker, scope=scope):
                self.assertTrue(error(focused(marker, scope)))

    def test_real_reader_documents(self):
        count = 0
        for path in ROOT.rglob('*.html'):
            source = path.read_text(encoding='utf-8')
            self.assertIsNone(error(source, path.relative_to(ROOT).as_posix()), str(path))
            if 'guide-reader-scope' in source:
                count += 1
        self.assertGreater(count, 0)
