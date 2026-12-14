"""Check CI mode selection on independent, disposable fixture directories."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.pr_scope import comparison


class WorkflowScopeTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / 'base' / 'dist'
        self.head = Path(tmp.name) / 'head' / 'dist'
        for folder in (self.base, self.head):
            folder.mkdir(parents=True)
            (folder / 'index.html').write_text('<main>Shared text</main>')

    def test_ordinary_and_unlabelled_markup(self):
        self.assertEqual(comparison(self.base, self.head)[0], 'ordinary')
        self.assertEqual(comparison(self.base, self.head, markup_only=True)[0], 'strict')
        (self.head / 'index.html').write_text('<main itemscope>Shared text</main>')
        self.assertEqual(comparison(self.base, self.head)[0], 'strict')
        (self.head / 'index.html').write_text('<main>Shared text</main>')
        (self.head / 'graph.jsonld').write_text('{}')
        self.assertEqual(comparison(self.base, self.head)[0], 'strict')

    def test_only_mixed_pr_can_change_copy_or_inventory(self):
        for path in ('index.html', 'added.html'):
            (self.head / path).write_text('<main>New text</main>')
            self.assertEqual(comparison(self.base, self.head)[0], 'mixed')
            self.assertEqual(comparison(self.base, self.head, markup_only=True)[0], 'strict')
            (self.head / 'index.html').write_text('<main>Shared text</main>')
        self.assertEqual(comparison(self.head, self.base)[0], 'mixed')

    def test_sitemap_formatting_is_not_a_route_change(self):
        start = ('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                 '<url><loc>https://www.ghezelbaash.ir/</loc></url>')
        (self.base / 'sitemap.xml').write_text(start + '</urlset>')
        (self.head / 'sitemap.xml').write_text(start + '\n</urlset>')
        self.assertEqual(comparison(self.base, self.head)[0], 'strict')
        (self.head / 'sitemap.xml').write_text(
            start + '<url><loc>https://www.ghezelbaash.ir/about</loc></url></urlset>')
        self.assertEqual(comparison(self.base, self.head)[0], 'mixed')

    def test_editorial_map_reformat_vs_cohort_change(self):
        record = {'questionId': 'q', 'answerId': 'a'}
        for folder in (self.base, self.head):
            (folder / 'fact-map.json').write_text(json.dumps({'records': []}))
            (folder / 'editorial-answer-map.json').write_text(json.dumps(
                {'records': [record]}, indent=2 if folder == self.head else None))
        self.assertEqual(comparison(self.base, self.head)[0], 'strict')
        (self.head / 'fact-map.json').write_text(json.dumps({'records': [record]}))
        (self.head / 'editorial-answer-map.json').write_text(json.dumps({'records': []}))
        self.assertEqual(comparison(self.base, self.head)[0], 'mixed')

    def test_policy_inputs_trigger_checks_without_published_edits(self):
        (self.head.parent / 'README.md').write_text('Notes')
        self.assertEqual(comparison(self.base, self.head)[0], 'ordinary')
        for relative in ('tools/check_upgrade.py', 'tools/contexts/schema.org.jsonld',
                         'docs/semantic-changes.json',
                         'tests/reader_paths.py', '.github/workflows/validate-dist.yml'):
            with self.subTest(relative=relative):
                path = self.head.parent / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('change')
                self.assertEqual(comparison(self.base, self.head)[0], 'strict')
                path.unlink()

    def test_missing_or_self_comparison_fails(self):
        for base in (self.head, self.base / 'missing'):
            with self.assertRaises(ValueError):
                comparison(base, self.head, markup_only=True)

    def test_cli_exports_the_selected_mode(self):
        output = self.base.parent / 'output'
        (self.head / 'index.html').write_text('<main>New text</main>')
        tool = Path(__file__).resolve().parents[1] / 'tools/pr_scope.py'
        for options in ([], ['--markup-only']):
            subprocess.run([sys.executable, tool, self.base, self.head, *options],
                           env=dict(os.environ, GITHUB_OUTPUT=str(output)),
                           check=True, capture_output=True)
        self.assertEqual(output.read_text().splitlines(), ['mode=mixed', 'mode=strict'])
