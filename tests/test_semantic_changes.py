"""A recorded correction covers one actual delta on the exact reviewed page."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools import pages, semantic_changes


URL = pages.ORIGIN + '/visit/'
PROVIDER = ('ld', URL + '#assessment', 'provider', pages.DOCTOR)
WRONG = (*PROVIDER[:3], URL + '#office')
COPY = ('md', *PROVIDER[1:])
PROFILE = ('ld', pages.DOCTOR, 'sameAs', 'https://www.wikidata.org/entity/Q140287622')


class SemanticChanges(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.previous, self.root = (Path(tmp.name) / key / 'dist' for key in ('before', 'after'))
        for path, label in ((self.previous, 'old'), (self.root, 'new')):
            (path / 'visit').mkdir(parents=True)
            (path.parent / 'docs').mkdir()
            (path / 'visit/index.html').write_text(
                f'<main class="{label}"><p>The doctor <b>provides</b> an assessment.</p>'
                '<p style="display: none">performs surgery</p>'
                '<p style="color: blue; visibility: hidden">performs surgery</p>'
                '<p hidden>performs surgery</p><script>performs surgery</script>'
                '<template>performs surgery</template><noscript>performs surgery</noscript></main>')
        self.path = self.root.parent / 'docs/semantic-changes.json'
        self.decision = {
            'add': [list(PROVIDER)], 'remove': [list(WRONG)],
            'reviewer': 'Clinical editor', 'reason': 'Identify the physician, not the location.',
            'source': 'https://example.org/practice#consultation',
            'quote': 'The doctor provides an assessment.'
        }
        self.record = {
            'before_sha256': sha256((self.previous / 'visit/index.html').read_bytes()).hexdigest(),
            'after_sha256': sha256((self.root / 'visit/index.html').read_bytes()).hexdigest(),
            'decisions': [self.decision],
        }

    def compare(self, before, after):
        return semantic_changes.check(self.previous, self.root, {URL: before}, {URL: after})

    def save(self):
        self.path.write_text(json.dumps({URL: self.record}))

    def test_preservation_and_additive_copy_need_no_review(self):
        self.assertEqual(self.compare({PROVIDER}, {PROVIDER, COPY}),
                         dict(added=1, removed=0, reviewed=0))
        self.assertEqual(self.compare({WRONG}, {WRONG})['reviewed'], 0)
        for before, after in ((set(), {PROVIDER}), ({PROVIDER}, {WRONG}),
                              ({PROFILE}, set()), ({PROVIDER, COPY}, {PROVIDER}),
                              ({PROVIDER}, {COPY})):
            with self.subTest(before=before), self.assertRaisesRegex(ValueError, 'Unreviewed'):
                self.compare(before, after)

    def test_correct_one_claim_but_never_lose_another(self):
        self.save()
        self.assertEqual(self.compare({WRONG}, {PROVIDER}), dict(added=1, removed=1, reviewed=1))
        with self.assertRaisesRegex(ValueError, 'Unreviewed'):
            self.compare({WRONG, PROFILE}, {PROVIDER})
        with self.assertRaisesRegex(ValueError, 'Unused'):
            self.compare({PROVIDER}, {PROVIDER})
        with self.assertRaisesRegex(ValueError, 'Unreviewed'):
            semantic_changes.check(self.previous, self.root, {URL + 'other': {WRONG}},
                                   {URL + 'other': {PROVIDER}})
        self.record['decisions'].append(self.decision)
        self.save()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.compare({WRONG}, {PROVIDER})

    def test_removal_and_addition_are_directional(self):
        self.decision.update(add=[], remove=[list(PROFILE)], reason='Wrong account owner')
        del self.decision['quote']
        self.save()
        self.assertEqual(self.compare({PROFILE}, set())['reviewed'], 1)
        with self.assertRaises(ValueError):
            self.compare(set(), {PROFILE})
        self.decision.update(add=[list(PROVIDER), list(COPY)], remove=[],
                             quote='The doctor provides an assessment.')
        self.save()
        self.assertEqual(self.compare(set(), {PROVIDER, COPY})['reviewed'], 1)
        self.decision['add'].append(list(PROFILE))
        self.save()
        with self.assertRaisesRegex(ValueError, 'one decision'):
            self.compare(set(), {PROVIDER, COPY, PROFILE})

    def test_hidden_or_missing_evidence_and_incomplete_records(self):
        for key, value in (('quote', 'performs surgery'), ('quote', ' '), ('source', 'file:///x'),
                           ('source', 'https:///bad'), ('reason', ''), ('reviewer', None),
                           ('add', [['*']]), ('ignore', True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.record['decisions'] = [{**self.decision, key: value}]
                self.save()
                self.compare({WRONG}, {PROVIDER})

    def test_stale_review_or_mismatched_bytes_fail(self):
        self.save()
        old = self.previous.parent / 'docs' / self.path.name
        old.write_bytes(self.path.read_bytes())
        self.assertEqual(self.compare({PROVIDER}, {PROVIDER})['reviewed'], 0)
        with self.assertRaisesRegex(ValueError, 'Unreviewed'):
            self.compare({WRONG}, {PROVIDER})
        old.unlink()
        for root in self.previous, self.root:
            path = root / 'visit/index.html'
            source = path.read_bytes()
            path.write_bytes(source + b' ')
            with self.assertRaisesRegex(ValueError, 'hashes'):
                self.compare({WRONG}, {PROVIDER})
            path.write_bytes(source)

    def test_cannot_waive_page_identity_or_hide_ambiguous_keys(self):
        page = ('ld', URL + '#page', 'pageURL', URL)
        self.decision.update(remove=[list(page)], add=[])
        self.save()
        with self.assertRaisesRegex(ValueError, 'page identity'):
            self.compare({page}, set())
        self.path.write_text('{"dupe":1,"dupe":2}')
        with self.assertRaisesRegex(ValueError, 'Duplicate JSON key'):
            self.compare(set(), set())

    def test_keep_history_while_reviewing_another_page(self):
        prior = self.previous.parent / 'docs' / self.path.name
        archived = URL + 'archived'
        historical = {archived: self.record}
        prior.write_text(json.dumps(historical, sort_keys=True))
        self.path.write_text(json.dumps({**historical, URL: self.record}, indent=2))
        self.assertEqual(self.compare({WRONG}, {PROVIDER})['reviewed'], 1)
        # An edited historical record is still subject to the unused-URL check.
        historical[archived] = {**self.record, 'decisions': []}
        self.path.write_text(json.dumps({**historical, URL: self.record}))
        with self.assertRaisesRegex(ValueError, 'Unused'):
            self.compare({WRONG}, {PROVIDER})

    def test_reformatting_or_adding_a_record_cannot_reactivate_an_old_decision(self):
        prior = self.previous.parent / 'docs' / self.path.name
        prior.write_text(json.dumps({URL: self.record}, sort_keys=True))
        for extra in ({}, {URL + 'other': self.record}):
            self.path.write_text(json.dumps({URL: self.record, **extra}, indent=2))
            with self.subTest(other=bool(extra)), self.assertRaisesRegex(ValueError, 'Unreviewed'):
                self.compare({WRONG}, {PROVIDER})
