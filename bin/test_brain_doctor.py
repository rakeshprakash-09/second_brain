"""Run: python3 bin/test_brain_doctor.py"""
import importlib.machinery, importlib.util, os, pathlib, tempfile, time, unittest

loader = importlib.machinery.SourceFileLoader('doctor', str(pathlib.Path(__file__).with_name('brain-doctor')))
doctor = importlib.util.module_from_spec(importlib.util.spec_from_loader('doctor', loader)); loader.exec_module(doctor)


def vault(root, note, name='2026-11-01-claude-a.md'):
    for d in ('notes', 'sessions'):
        (root / d).mkdir()
    (root / 'notes' / name).write_text(note)
    (root / 'sessions' / '2026-11-01-hermes-d.md').write_text('x')
    (root / 'sync.log').write_text(time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime()) + ' exit 0\n')


class Doctor(unittest.TestCase):
    def run_doctor(self, note, **kw):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d); vault(root, note, **kw)
            return doctor.problems(root)

    def test_clean_vault(self):
        self.assertEqual(self.run_doctor('---\ndate: 2026-11-01\ntopics: a, b\n---\n'), [])

    def test_each_rule_is_reported(self):
        note = '---\ndate: 2026-11-01\ntopics: a,b,c,d,e,f,g\nsupersedes: gone.md\n---\n'
        got = '\n'.join(self.run_doctor(note, name='oops.md'))
        for w in ('no Owner', 'more than 6 topics', 'supersedes target missing'):
            self.assertIn(w, got)

    def test_changed_checked_path(self):
        with tempfile.NamedTemporaryFile() as f:
            os.utime(f.name, (time.time(), time.time()))
            got = self.run_doctor(f'---\ndate: 2020-01-01\ntopics: a\nchecks: {f.name}\n---\n')
        self.assertIn('checked path changed', '\n'.join(got))


if __name__ == '__main__':
    unittest.main()
