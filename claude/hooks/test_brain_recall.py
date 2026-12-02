"""Run: python3 claude/hooks/test_brain_recall.py"""
import datetime, importlib.util, pathlib, unittest

spec = importlib.util.spec_from_file_location('recall', pathlib.Path(__file__).with_name('brain-recall.py'))
recall = importlib.util.module_from_spec(spec); spec.loader.exec_module(recall)

NOTES = {f'2026-01-{i:02}-claude-note-{i}.md': f'---\ntopics: misc\n---\n## Summary\nA page with a setup.\n## Atoms\n- review the current setup\n' for i in range(1, 30)}
NOTES['2026-02-01-claude-tuckbox.md'] = '---\ntopics: tuckbox, adb\n---\n## Summary\nHow is the tuckbox wired?\n## Atoms\n- review the current setup\n'


class Rank(unittest.TestCase):
    def test_a_rare_word_in_the_summary_makes_a_hint(self):
        self.assertEqual([n for _, n, _ in recall.rank('what is the status of tuckbox', NOTES)], ['2026-02-01-claude-tuckbox.md'])

    def test_a_short_technical_word_counts(self):
        self.assertEqual(recall.rank('adb fails', NOTES)[0][2], ['adb'])

    def test_common_words_make_no_hint(self):
        self.assertEqual(recall.rank('review the current setup and fix all the issues one by one', NOTES), [])

class Meta(unittest.TestCase):
    today = datetime.date(2026, 11, 25)

    def test_verified_beats_date(self):
        self.assertEqual(recall.meta('---\ndate: 2026-01-01\nverified: 2026-11-15\n---\n', self.today), (False, 10))

    def test_date_is_the_fallback_and_outdated_is_read(self):
        self.assertEqual(recall.meta('---\ndate: 2026-11-20\nstatus: outdated\n---\n', self.today), (True, 5))

    def test_no_frontmatter_gives_no_age(self):
        self.assertEqual(recall.meta('no head', self.today), (False, None))


if __name__ == '__main__':
    unittest.main()
