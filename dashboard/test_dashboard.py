import functools
import http.client
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import agents
import fixtures
import ingest
import master
import notes
import probe
import reads
import server
import sync_log

TZ = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 10, 28, 21, 14, tzinfo=TZ)

# Shapes copied from the real ~/.hermes/logs/brain-sync.log on Homebot.
REAL = '''\
2026-10-23T08:54:05+05:30 start (dry run)
2026-10-23T08:54:07+05:30 dry run: 20 delete(s) planned
2026-10-24T08:00:01+05:30 start
2026-10-24T08:00:09+05:30 master offline, skipping
2026-10-24T08:15:01+05:30 start
2026-10-24T08:15:03+05:30 >f+++++++++ 2026-10-24-claude-x.md
2026-10-24T08:15:06+05:30 sync ok 2026-10-24T08:15:06+05:30 (0 deleted)
2026-10-24T08:30:01+05:30 start
2026-10-24T08:30:02+05:30 sync already running
2026-10-24T08:45:01+05:30 start
2026-10-24T08:45:04+05:30 sync FAILED in preview
2026-10-24T09:00:01+05:30 start
2026-10-24T09:00:04+05:30 ABORT: 21 deletes planned (limit 20), nothing changed
2026-10-24T09:15:01+05:30 start
'''.splitlines()


OFFLINE = {'ok': False, 'elapsed': 5.0, 'data': None, 'last_good': None, 'last_good_at': None}


def answer(files=None, ingest_last=None, **kw):
    return {'ok': True, 'elapsed': 0.4, 'data': {'files': files or {}, 'ingest_last': ingest_last, 'wsl_sync_runs': []}, 'last_good': None, 'last_good_at': None, **kw}


def runs_ending(minutes_ago, result='ok'):
    done = NOW - timedelta(minutes=minutes_ago)
    return [{'at': done - timedelta(seconds=5), 'done': done, 'result': result}]


class ParseRuns(unittest.TestCase):
    def test_real_shapes(self):
        got = [(r['at'].strftime('%d %H:%M'), r['result']) for r in sync_log.parse_runs(REAL)]
        self.assertEqual(got, [('24 08:00', 'none'), ('24 08:15', 'ok'), ('24 08:30', 'none'), ('24 08:45', 'fail'), ('24 09:00', 'fail')])

    def test_dry_run_and_unfinished_run_are_left_out(self):
        self.assertEqual(sync_log.parse_runs(REAL[:2] + REAL[-1:]), [])

    def test_unsynced_name_warning_does_not_break_a_run(self):
        lines = ['2026-11-24T10:00:00+05:30 start', '2026-11-24T10:00:01+05:30 WARN not synced, name has no Owner: notes/x.md',
                 '2026-11-24T10:00:05+05:30 sync ok 2026-11-24T10:00:05+05:30 (0 deleted)']
        self.assertEqual([r['result'] for r in sync_log.parse_runs(lines)], ['ok'])

    def test_empty_and_garbage(self):
        self.assertEqual(sync_log.parse_runs([]), [])
        self.assertEqual(sync_log.parse_runs(['', 'sync ok', 'not a stamp start']), [])


class LastSync(unittest.TestCase):
    def state(self, minutes_ago, **kw):
        return sync_log.check_last_sync(runs_ending(minutes_ago), NOW, **kw)['state']

    def test_ok_under_2_5_hours(self):
        self.assertEqual(self.state(149), 'ok')
        self.assertEqual(sync_log.check_last_sync(runs_ending(75), NOW)['value'], '1 h 15 min ago')
        self.assertEqual(sync_log.check_last_sync(runs_ending(9), NOW)['value'], '9 min ago')

    def test_2_5_hours_and_master_offline_is_warn(self):
        c = sync_log.check_last_sync(runs_ending(150), NOW, master_online=False)
        self.assertEqual((c['state'], c['hint']), ('warn', 'Start WSL. Sync starts in 15 min or less.'))
        self.assertIn('The Master copy is offline. Nothing has synced for 2 h 30 min.', c['finding'])

    def test_2_5_hours_and_master_online_or_unknown_is_fail(self):
        self.assertEqual(self.state(150, master_online=True), 'fail')
        self.assertEqual(self.state(150), 'fail')

    def test_newest_run_failed_is_fail_even_when_a_sync_was_recent(self):
        runs = runs_ending(30) + runs_ending(5, 'fail')
        c = sync_log.check_last_sync(runs, NOW)
        self.assertEqual((c['state'], c['value']), ('fail', 'Failed 21:09'))

    def test_skipped_runs_do_not_hide_the_last_result(self):
        runs = runs_ending(20) + runs_ending(5, 'none')
        self.assertEqual(sync_log.check_last_sync(runs, NOW)['state'], 'ok')

    def test_no_run_is_fail(self):
        self.assertEqual(sync_log.check_last_sync([], NOW)['state'], 'fail')


class Summary(unittest.TestCase):
    def test_healthy(self):
        s = server.summarise([{'name': 'Last sync', 'state': 'ok', 'value': '9 min ago'}])
        self.assertEqual((s['label'], s['tone']), ('Healthy', 'ok'))
        self.assertEqual(s['finding'], 'All checks pass. The last sync ran 9 min ago.')

    def test_worst_check_leads_and_fail_outranks_warn(self):
        w = {'name': 'a', 'state': 'warn', 'rank': 1, 'finding': 'A.', 'hint': 'Do a.'}
        f = {'name': 'b', 'state': 'fail', 'rank': 5, 'finding': 'B.', 'hint': 'Do b.'}
        s = server.summarise([w, f])
        self.assertEqual((s['label'], s['tone'], s['finding']), ('1 failing', 'fail', 'B. Do b. 1 more check below.'))
        self.assertEqual(server.summarise([w])['label'], '1 to check')


class Scenarios(unittest.TestCase):
    """The four fixture scenarios go through the real parser and thresholds."""
    def tone(self, name):
        lines, job, m, replica, use, recent = fixtures.scenario(name, NOW)
        return [c['state'] for c in server.overview(NOW, lines, job, m, replica, use, recent)['checks']]

    def test_states(self):
        # Last sync, Ingest Homebot, Ingest Master, Failures, Drift, Master reachable
        self.assertEqual({n: self.tone(n) for n in fixtures.SCENARIOS}, {
            'mixed': ['ok', 'ok', 'ok', 'warn', 'warn', 'ok'], 'ok': ['ok'] * 6,
            'offline': ['warn', 'ok', 'off', 'ok', 'off', 'warn'], 'failed': ['fail', 'fail', 'ok', 'fail', 'ok', 'ok']})

    def test_mixed_drift_is_the_three_files(self):
        lines, job, m, replica, use, recent = fixtures.scenario('mixed', NOW)
        self.assertEqual(server.overview(NOW, lines, job, m, replica, use, recent)['checks'][4]['value'], '3 files')

    def test_agent_use(self):
        weeks = {n: fixtures.scenario(n, NOW)[4] for n in fixtures.SCENARIOS}
        self.assertEqual(weeks['mixed']['hermes']['week']['saved'], 0)
        self.assertEqual(weeks['ok']['hermes']['week']['saved'], 1)
        self.assertIsNone(weeks['offline']['claude']['searches'])
        self.assertTrue(weeks['offline']['claude']['offline'])
        self.assertEqual(len(weeks['ok']['claude']['searches']), 30)

    def test_failed_runs_are_in_the_log(self):
        self.assertEqual(sum('sync FAILED' in l for l in fixtures.scenario('failed', NOW)[0]), 4)
        self.assertEqual(sum('sync FAILED' in l for l in fixtures.scenario('mixed', NOW)[0]), 1)
        self.assertEqual(sum('sync FAILED' in l for l in fixtures.scenario('ok', NOW)[0]), 0)


def run_at(day, hhmm, result='ok', secs=0):
    at = datetime.fromisoformat(f'2026-10-{day:02d}T{hhmm}:{secs:02d}+05:30')
    return {'at': at, 'done': at + timedelta(seconds=5), 'result': result}


class Strip(unittest.TestCase):
    def test_shape_and_days(self):
        s = sync_log.strip([], NOW)
        self.assertEqual(s['days'], [f'2026-10-{d}' for d in range(22, 29)])
        self.assertEqual([len(r) for r in s['runs']], [96] * 7)

    def test_future_slots_are_none_value_and_no_run_is_none_string(self):
        today = sync_log.strip([], NOW)['runs'][6]
        self.assertEqual(today[84], 'none')  # 21:00 slot: before now (21:14)
        self.assertIsNone(today[85])         # 21:15 slot: not yet
        self.assertEqual(sync_log.strip([], NOW)['runs'][0][95], 'none')

    def test_runs_fill_their_slot_and_the_worst_result_wins(self):
        runs = [run_at(28, '20:45'), run_at(28, '21:00', 'ok'), run_at(28, '21:00', 'fail', 37), run_at(28, '20:30', 'ok'), run_at(28, '20:30', 'none', 37),
                run_at(22, '00:00'), run_at(21, '23:59')]
        r = sync_log.strip(runs, NOW)['runs']
        self.assertEqual((r[6][83], r[6][84], r[6][82], r[0][0]), ('ok', 'fail', 'ok', 'ok'))
        self.assertEqual(sum(v == 'ok' for row in r for v in row), 3)  # the run on 21 Oct is before the window

    def test_a_run_in_another_timezone_lands_in_local_time(self):
        at = datetime(2026, 10, 28, 15, 15, 1, tzinfo=timezone.utc)  # 20:45 local
        r = sync_log.strip([{'at': at, 'done': at, 'result': 'ok'}], NOW)['runs'][6]
        self.assertEqual(r[83], 'ok')


class Failures(unittest.TestCase):
    OK = run_at(28, '20:45')

    def test_none_is_ok(self):
        c = sync_log.check_failures([self.OK, run_at(28, '21:00', 'none')], NOW)
        self.assertEqual((c['state'], c['value']), ('ok', '0'))

    def test_one_old_failure_and_a_passing_newest_run_is_warn(self):
        c = sync_log.check_failures([run_at(27, '03:15', 'fail'), self.OK], NOW)
        self.assertEqual((c['state'], c['value']), ('warn', '1'))
        self.assertEqual(c['finding'], '1 sync run failed this week, Tue at 03:15. Later runs pass.')

    def test_newest_run_failed_is_fail(self):
        c = sync_log.check_failures([self.OK] + [run_at(28, f'21:{m}', 'fail') for m in ('00', '01')], NOW)
        self.assertEqual((c['state'], c['value']), ('fail', '2'))
        self.assertEqual(c['finding'], '2 sync runs failed this week, the newest one too.')

    def test_a_missed_newest_run_does_not_make_a_pass_a_failure(self):
        c = sync_log.check_failures([run_at(25, '10:00', 'fail'), self.OK, run_at(28, '21:00', 'none')], NOW)
        self.assertEqual(c['state'], 'warn')

    def test_the_window_is_the_7_calendar_days_of_the_strip(self):
        self.assertEqual(sync_log.check_failures([run_at(21, '23:59', 'fail'), self.OK], NOW)['state'], 'ok')
        self.assertEqual(sync_log.check_failures([run_at(22, '00:00', 'fail'), self.OK], NOW)['state'], 'warn')

    def test_a_bad_ingest_counts_as_one_failure(self):
        c = sync_log.check_failures([self.OK], NOW, ingest_ok=False)
        self.assertEqual((c['state'], c['value'], c['finding']), ('fail', '1', 'The last Homebot Ingest did not finish ok.'))
        c = sync_log.check_failures([run_at(27, '03:15', 'fail'), self.OK], NOW, ingest_ok=False)
        self.assertEqual((c['state'], c['value']), ('fail', '2'))
        self.assertTrue(c['finding'].startswith('1 sync run failed'))


class IngestHomebot(unittest.TestCase):
    def state(self, minutes, status='ok'):
        job = {'last_run_at': (NOW - timedelta(minutes=minutes)).isoformat(), 'last_status': status}
        return ingest.check_ingest_homebot(job, NOW)['state']

    def test_boundaries(self):
        self.assertEqual([self.state(m) for m in (149, 150, 270, 271)], ['ok', 'warn', 'warn', 'fail'])

    def test_a_status_that_is_not_ok_is_fail_even_when_recent(self):
        self.assertEqual(self.state(10, 'error'), 'fail')
        self.assertEqual(self.state(10, None), 'fail')

    def test_values_and_hints(self):
        job = {'last_run_at': (NOW - timedelta(minutes=296)).isoformat(), 'last_status': 'ok'}
        c = ingest.check_ingest_homebot(job, NOW)
        self.assertEqual((c['value'], c['finding']), ('4 h 56 min ago', 'The Homebot Ingest has not run for 4 h 56 min.'))
        self.assertIn('~/.hermes/cron/output/', c['hint'])

    def test_a_missing_job_is_fail_not_ok(self):
        self.assertEqual(ingest.check_ingest_homebot(None, NOW)['state'], 'fail')
        self.assertEqual(ingest.check_ingest_homebot({'last_run_at': 'soon'}, NOW)['state'], 'fail')

    def test_read_job(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'jobs.json'
            self.assertIsNone(ingest.read_job(f))
            f.write_text('not json')
            self.assertIsNone(ingest.read_job(f))
            f.write_text(json.dumps({'jobs': [{'name': 'other'}, {'name': 'brain-ingest', 'last_status': 'ok'}]}))
            self.assertEqual(ingest.read_job(f)['last_status'], 'ok')
            f.write_text(json.dumps({'jobs': [{'name': 'other'}]}))
            self.assertIsNone(ingest.read_job(f))


class MasterClient(unittest.TestCase):
    def cmd(self, code):
        return [sys.executable, '-c', code]

    def test_answer_and_failures(self):
        good = master.Master(self.cmd('import json; print(json.dumps({"files": {}}))')).get()
        self.assertEqual((good['ok'], good['data']), (True, {'files': {}}))
        for code in ('import sys; sys.exit(1)', 'print("not json")', 'print("[1]")', 'print("{}")'):
            self.assertFalse(master.Master(self.cmd(code)).get()['ok'], code)
        self.assertFalse(master.Master(['/no/such/command']).get()['ok'])

    def test_time_out(self):
        m = master.Master(self.cmd('import time; time.sleep(5)'), timeout=0.3).get()
        self.assertFalse(m['ok'])
        self.assertLess(m['elapsed'], 2)

    def test_result_is_kept_for_the_ttl_and_a_failure_too(self):
        with tempfile.TemporaryDirectory() as d:
            count = Path(d) / 'n'
            code = f'import sys; open({str(count)!r}, "a").write("x"); sys.exit(1)'
            m = master.Master(self.cmd(code), ttl=300)
            m.get(), m.get()
            self.assertEqual(count.read_text(), 'x')
            m.ttl = 0
            m.get()
            self.assertEqual(count.read_text(), 'xx')

    def test_the_last_good_result_stays_after_a_failure(self):
        m = master.Master(self.cmd('import json; print(json.dumps({"files": {"a": 1}}))'), ttl=0)
        m.get()
        m.cmd = self.cmd('import sys; sys.exit(1)')
        after = m.get()
        self.assertFalse(after['ok'])
        self.assertEqual(after['last_good'], {'files': {'a': 1}})
        self.assertIsNotNone(after['last_good_at'])


class MasterChecks(unittest.TestCase):
    OK_AT = NOW - timedelta(hours=1)

    def test_ingest_master_boundaries(self):
        st = lambda minutes: master.check_ingest_master(answer(ingest_last=(NOW - timedelta(minutes=minutes)).isoformat()), NOW)['state']
        self.assertEqual([st(29), st(30)], ['ok', 'warn'])
        self.assertEqual(master.check_ingest_master(answer(), NOW)['state'], 'warn')
        self.assertEqual(master.check_ingest_master(OFFLINE, NOW), {'name': 'Last Ingest, Master copy', 'state': 'off', 'value': None})
        self.assertEqual(master.check_ingest_master(answer(ingest_last=(NOW - timedelta(minutes=45)).isoformat()), NOW)['hint'], 'Check the WSL crontab.')

    def drift(self, master_files, replica_files, last_ok=OK_AT):
        return master.check_drift(answer(master_files), replica_files, last_ok, NOW)

    def test_drift_counts_size_differences_and_files_on_one_side(self):
        old = int((self.OK_AT - timedelta(days=1)).timestamp())
        same = {'notes/a.md': [10, old]}
        self.assertEqual(self.drift(same, dict(same))['value'], '0 files')
        self.assertEqual(self.drift({'notes/a.md': [11, old]}, same)['value'], '1 file')
        self.assertEqual(self.drift(same, {})['value'], '1 file')
        self.assertEqual(self.drift({}, same)['value'], '1 file')
        c = self.drift({**same, 'notes/b.md': [1, old], 'notes/c.md': [2, old]}, {})
        self.assertEqual((c['state'], c['value'], c['finding']), ('warn', '3 files', '3 files differ between the Master copy and the Replica.'))
        self.assertEqual(c['hint'], 'Run `~/bin/brain-sync`.')

    def test_a_file_newer_than_the_last_sync_ok_is_not_drift(self):
        new = int((self.OK_AT + timedelta(minutes=5)).timestamp())
        old = int((self.OK_AT - timedelta(minutes=5)).timestamp())
        self.assertEqual(self.drift({'notes/a.md': [1, new]}, {})['value'], '0 files')
        self.assertEqual(self.drift({'notes/a.md': [1, old]}, {'notes/a.md': [2, new]})['value'], '0 files')  # one side changed after the sync
        self.assertEqual(self.drift({'notes/a.md': [1, old]}, {}, last_ok=None)['value'], '0 files')  # no sync ok: cannot judge

    def test_drift_is_off_when_the_master_is_offline(self):
        self.assertEqual(master.check_drift(OFFLINE, {}, self.OK_AT, NOW)['state'], 'off')

    def test_drift_is_off_when_homebot_never_answered(self):  # an empty list would count every file as Drift
        self.assertEqual(master.check_drift(answer({'notes/a.md': [1, 1]}), None, self.OK_AT, NOW)['state'], 'off')

    def test_reachable(self):
        self.assertEqual(master.check_reachable(answer(), self.OK_AT, NOW)['value'], '0.4 s')
        c = master.check_reachable(OFFLINE, NOW - timedelta(hours=23, minutes=59), NOW)
        self.assertEqual((c['state'], c['finding']), ('warn', 'Homebot does not answer.'))
        c = master.check_reachable(OFFLINE, NOW - timedelta(hours=24), NOW)
        self.assertEqual((c['state'], c['finding']), ('fail', 'Homebot has not answered for 24 h 0 min.'))
        self.assertEqual(master.check_reachable(OFFLINE, None, NOW)['state'], 'fail')
        self.assertIn('ssh homebot', c['hint'])

    def test_wsl_exit_with_no_homebot_run_is_a_failed_run(self):
        homebot = [run_at(28, '20:45')]
        lost = {'at': '2026-10-28T21:00:09+05:30', 'exit': 255}
        got = master.with_wsl_failures(homebot, [lost])
        self.assertEqual([r['result'] for r in got], ['ok', 'fail'])
        # the same exit code with a Homebot run just before it is that run, already counted; exit 0 is a pass
        self.assertEqual(len(master.with_wsl_failures(homebot, [{'at': '2026-10-28T20:45:09+05:30', 'exit': 1}])), 1)
        self.assertEqual(len(master.with_wsl_failures(homebot, [{'at': '2026-10-28T21:00:09+05:30', 'exit': 0}])), 1)

    def test_a_lost_wsl_run_counts_in_the_strip_and_in_failures(self):
        runs = master.with_wsl_failures([run_at(28, '20:45')], [{'at': '2026-10-28T21:00:09+05:30', 'exit': 255}])
        self.assertEqual(sync_log.strip(runs, NOW)['runs'][6][84], 'fail')
        self.assertEqual(sync_log.check_failures(runs, NOW)['state'], 'fail')


class ProbeScript(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name)
        for d in ('notes', 'sessions', 'inbox'):
            (self.brain / d).mkdir()
        self.addCleanup(self.tmp.cleanup)

    def test_list_files_is_what_the_sync_moves(self):
        for name in ('notes/2026-10-28-claude-a.md', 'notes/2026-10-28-hermes-b.md', 'sessions/2026-10-28-claude-c.md',
                     'notes/2026-10-28-other-d.md', 'notes/2026-10-28-claude-e.txt', 'inbox/2026-10-28-claude-f.md', 'AGENTS.md'):
            (self.brain / name).write_text('xx')
        got = probe.list_files(self.brain)
        self.assertEqual(sorted(got), ['AGENTS.md', 'notes/2026-10-28-claude-a.md', 'notes/2026-10-28-hermes-b.md', 'sessions/2026-10-28-claude-c.md'])
        self.assertEqual(got['AGENTS.md'][0], 2)

    def test_list_files_with_no_brain(self):
        self.assertEqual(probe.list_files(self.brain / 'nope'), {})

    def test_sync_exits(self):
        log = self.brain / 'sync.log'
        log.write_text('2026-10-28T20:45:09+05:30 exit 0\n2026-10-28T21:00:09+05:30 exit 255\n2026-10-28T21:00:09+05:30 sync ok x\n'
                       'junk\n2026-10-01T10:00:00+05:30 exit 1\n2026-10-28T21:05:00+05:30 exit x\n')
        self.assertEqual(probe.sync_exits(log, NOW), [{'at': '2026-10-28T20:45:09+05:30', 'exit': 0}, {'at': '2026-10-28T21:00:09+05:30', 'exit': 255}])
        self.assertEqual(probe.sync_exits(self.brain / 'nope.log', NOW), [])

    def test_ingest_last(self):
        log = self.brain / 'ingest.log'
        log.write_text('2026-10-28T20:45:21+05:30 ingest done: 3 candidate(s)\nwrote sessions/x.md\n2026-10-28T21:00:01+05:30 ingest done: 5 candidate(s)\nwrote sessions/y.md\n')
        self.assertEqual(probe.ingest_last(log), '2026-10-28T21:00:01+05:30')
        log.write_text('wrote sessions/y.md\n')
        self.assertIsNone(probe.ingest_last(log))
        self.assertIsNone(probe.ingest_last(self.brain / 'nope.log'))

    def test_the_probe_prints_one_json_object(self):
        out = json.loads(json.dumps(probe.probe(self.brain, NOW, self.brain / 'no-projects')))
        self.assertEqual(sorted(out), ['claude', 'files', 'ingest_last', 'probed_at', 'wsl_sync_runs'])
        self.assertEqual(out['claude'], {'searches': {}, 'reads': {}})

    def transcript(self, rel, *records, age_days=0):
        path = self.brain / 'projects' / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('\n'.join(r if isinstance(r, str) else json.dumps(r) for r in records) + '\n')
        if age_days:
            old = NOW.timestamp() - age_days * 86400  # from the test's NOW, not the real clock
            os.utime(path, (old, old))

    @staticmethod
    def bash(cmd, id, ts='2026-10-28T10:00:00.000Z', name='Bash', type='assistant'):
        return {'type': type, 'timestamp': ts, 'message': {'content': [{'type': 'tool_use', 'id': id, 'name': name, 'input': {'command': cmd}}]}}

    def test_claude_searches_rule(self):
        b = self.bash
        self.transcript('p1/s1.jsonl',
                        b('rg -n foo ~/brain/notes', 'a'), b('grep -ri x $HOME/brain/', 'b'), b('find /home/user/brain -name x', 'c'), b('cd ~/brain && rg x', 'd'),
                        b('rg x ~/projects/second_brain', 'e'), b('ls ~/brain', 'f'), b('cat ~/brain/notes/a.md', 'g'),     # not the Brain, or not a search
                        b('rg x ~/brain', 'h', name='Grep'), b('rg x ~/brain', 'i', type='user'),                          # not Bash, or not the assistant
                        b('rg x ~/brain', 'j', ts='2026-09-28T10:00:00.000Z'),                                               # 30 days ago: out
                        b('rg x ~/brain', 'k', ts='2026-09-29T10:00:00.000Z'),                                               # 29 days ago: the first day
                        b('rg x ~/brain', 'a'),                                                                              # the same tool call again
                        'Bash brain not json', json.dumps({'type': 'assistant', 'timestamp': 'x', 'message': {}}))
        self.transcript('p2/s2/subagents/agent-1.jsonl', b('rg x ~/brain', 'z'))
        self.transcript('p3/old.jsonl', b('rg x ~/brain', 'y'), age_days=40)  # a file not changed in 30 days is not read
        got = probe.claude_searches(self.brain / 'projects', NOW)
        self.assertEqual(got, {'2026-10-28': 5, '2026-09-29': 1})

    def test_claude_searches_use_the_local_day(self):
        self.transcript('p/s.jsonl', self.bash('rg x ~/brain', 'a', ts='2026-10-28T20:00:00.000Z'))  # 01:30 next day in +05:30
        self.assertEqual(probe.claude_searches(self.brain / 'projects', NOW + timedelta(days=1)), {'2026-10-29': 1})

    def test_claude_searches_with_no_transcripts(self):
        self.assertEqual(probe.claude_searches(self.brain / 'nope', NOW), {})


class Topics(unittest.TestCase):
    def test_the_three_forms_of_topics(self):
        fm = lambda line: f'---\ndate: 2026-10-28\n{line}\n---\n## Summary\n'
        self.assertEqual(notes.parse_topics(fm('topics: brain, Dashboard ,sync-log,png render')), ['brain', 'dashboard', 'sync-log', 'png render'])
        self.assertEqual(notes.parse_topics(fm('topics: [adb, android, s25-ultra]')), ['adb', 'android', 's25-ultra'])
        self.assertEqual(notes.parse_topics(fm('topics:\n- a\n  - "B c"\n- \'d\'\nagent: claude')), ['a', 'b c', 'd'])
        self.assertEqual(notes.parse_topics(fm('topics:')), [])
        self.assertEqual(notes.parse_topics(fm('topics: [ ]')), [])
        self.assertEqual(notes.parse_topics(fm('agent: claude')), [])
        self.assertEqual(notes.parse_topics('topics: a, b\n'), [])  # not in a frontmatter
        self.assertEqual(notes.parse_topics(''), [])


HOME = '/home/user'
A, B = '2026-10-23-claude-a.md', '2026-10-24-hermes-b.md'


class ReadRules(unittest.TestCase):
    def shell(self, cmd):
        return reads.classify_shell(cmd, HOME, {A, B})

    def test_the_shell_forms_of_a_read(self):
        for cmd in [f'cat ~/brain/notes/{A}', f'cat {HOME}/brain/notes/{A}', f'cat $HOME/brain/notes/{A}', f'sed -n 1,80p ~/brain/notes/{A}',
                    f'head -15 ~/brain/notes/{A}', f'tail -n 3 ~/brain/notes/{A} | cut -c1-80', f'timeout 5 cat ~/brain/notes/{A}', f'cat ~/brain/notes/{A} 2>/dev/null',
                    f'cat ~/brain/notes/{A} 2>&1', f'nl ~/brain/notes/{A}', f'cd ~/brain; sed -n 1,80p notes/{A}', f'cd ~/brain/sessions; sed -n 1,50p ../notes/{A}',
                    f'cat ~/brain/notes/{A} "oops']:  # the last one has an open quote
            self.assertEqual(self.shell(cmd), {A: 'read'}, cmd)

    def test_two_segments_and_two_notes(self):
        self.assertEqual(self.shell(f'cat ~/brain/notes/{A}; head -3 ~/brain/notes/{B} && ls'), {A: 'read', B: 'read'})
        self.assertEqual(self.shell(f'FOO=1 sudo -n timeout --signal=KILL 2.5s cat ~/brain/notes/{A}'), {A: 'read'})
        self.assertEqual(self.shell(f'cat ~/brain/notes/{A} | grep x'), {A: 'read'})

    def test_the_false_matches_of_the_research(self):
        for cmd in [f'cat notes/{A}',                                    # a bare name when the command does not name the Brain
                    f'grep -E "a|b" ~/brain/notes/{A}', f'rg x ~/brain/notes/{A}', f'awk 1 ~/brain/notes/{A}',   # a search
                    f'ls ~/brain/notes/{A}', f'wc -l ~/brain/notes/{A}', f'find ~/brain/notes/{A}', f'f=~/brain/notes/{A}',
                    f'python3 - <<EOF\ncat ~/brain/notes/{A}\nEOF',      # a heredoc body
                    'cat ~/brain/notes/2026-10-30-claude-missing.md',      # not a Note that exists
                    f'cat ~/projects/x/notes/{A}']:
            self.assertNotEqual(self.shell(cmd).get(A), 'read', cmd)

    def test_a_search_with_a_pipe_in_quotes_is_one_segment_and_a_search(self):
        self.assertEqual(self.shell(f'grep -E "a|b" ~/brain/notes/{A}'), {A: 'search'})

    def test_writes_win_over_reads(self):
        for cmd in [f'sed -i s/a/b/ ~/brain/notes/{A}', f"cat > ~/brain/notes/{A} <<'EOF'\nx\nEOF", f'echo x >> ~/brain/notes/{A}', f'tee ~/brain/notes/{A}',
                    f'cp x ~/brain/notes/{A}', f'mv ~/brain/notes/{A} y', f'rm ~/brain/notes/{A}', f'touch ~/brain/notes/{A}', f'cat x > ~/brain/notes/{A}']:
            self.assertEqual(self.shell(cmd), {A: 'write'}, cmd)

    def test_a_script_is_not_a_read(self):
        self.assertEqual(self.shell(f'python3 s.py ~/brain/notes/{A}'), {A: 'script'})

    def test_note_of_path(self):
        n = {A}
        cases = {f'{HOME}/brain/notes/{A}': A, f'~/brain/notes/{A}': A, f'{HOME}/brain/sessions/../notes/{A}': A, f'{HOME}/brain/sessions/{A}': None,
                 f'{HOME}/brain/notes/x.md': None, f'/tmp/{A}': None, 5: None, None: None}
        for path, want in cases.items():
            self.assertEqual(reads.note_of_path(path, HOME, n), want, path)
        self.assertEqual(reads.note_of_path(f'notes/{A}', HOME, n, cwd=f'{HOME}/brain'), A)
        self.assertIsNone(reads.note_of_path(f'notes/{A}', HOME, n))

    def test_the_save_flow_is_not_a_read(self):
        ev = lambda *rows: [(t, A, k) for t, k in rows]
        self.assertEqual(reads.count_reads(ev((1000, 'read')), 0), {A: 1})
        self.assertEqual(reads.count_reads(ev((1000, 'read'), (1120, 'write')), 0), {})        # 120 s after: part of the save
        self.assertEqual(reads.count_reads(ev((1000, 'read'), (1121, 'write')), 0), {A: 1})    # 121 s after: a Read
        self.assertEqual(reads.count_reads(ev((1000, 'read'), (880, 'write')), 0), {})         # 120 s before
        self.assertEqual(reads.count_reads(ev((1000, 'read'), (879, 'write')), 0), {A: 1})
        self.assertEqual(reads.count_reads(ev((1000, 'read'), (1000, 'read'), (5000, 'write')), 0), {A: 2})
        self.assertEqual(reads.count_reads([(1000, B, 'write'), (1000, A, 'read')], 0), {A: 1})  # a write of another Note
        self.assertEqual(reads.count_reads(ev((100, 'read'), (2000, 'read')), 1000), {A: 1})     # the window


class ReadEvents(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.now = datetime(2026, 10, 28, 21, 0, tzinfo=TZ)

    def ts(self, days_ago=0, seconds=0):
        return (self.now - timedelta(days=days_ago) + timedelta(seconds=seconds)).astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')

    def rec(self, name, inp, id, days_ago=0, seconds=0):
        return {'type': 'assistant', 'timestamp': self.ts(days_ago, seconds), 'message': {'content': [{'type': 'tool_use', 'id': id, 'name': name, 'input': inp}]}}

    def transcript(self, rel, *records):
        path = self.dir / 'projects' / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('\n'.join(r if isinstance(r, str) else json.dumps(r) for r in records) + '\n')

    def test_claude_reads(self):
        r, notes_ = self.rec, {A, B}
        p = f'{HOME}/brain/notes/'
        self.transcript('p1/s1.jsonl',
                        r('Read', {'file_path': p + A}, '1'), r('Bash', {'command': f'cat ~/brain/notes/{A}; head -2 ~/brain/notes/{B}'}, '2'),
                        r('Read', {'file_path': p + A}, '1'),                                                              # the same call twice
                        r('Bash', {'command': f'grep x ~/brain/notes/{A}'}, '3'), r('Grep', {'path': p + A}, '4'),        # searches
                        r('Read', {'file_path': f'{HOME}/projects/x/{A}'}, '5'), r('Read', {'file_path': p + 'nope.md'}, '6'),
                        r('Read', {'file_path': p + A}, '7', days_ago=31),                                                 # out of the 30 days
                        r('Read', {'file_path': p + B}, '8', seconds=10), r('Write', {'file_path': p + B}, '9', seconds=40),  # B: a read, then a save
                        {'type': 'user', 'timestamp': self.ts(), 'message': {'content': [{'type': 'tool_use', 'id': 'u', 'name': 'Read', 'input': {'file_path': p + A}}]}},
                        'brain not json')
        self.transcript('p1/s1/subagents/agent-1.jsonl', r('Bash', {'command': f'sed -n 1,5p ~/brain/notes/{A}'}, '10'), r('Bash', {'command': f'head -2 ~/brain/notes/{B}'}, '11', days_ago=2))
        # B is read in the first Bash call and by Read '8', both within 2 minutes of the Write: that is the save. The sub-agent read 2 days ago counts.
        self.assertEqual(reads.claude_reads(self.dir / 'projects', HOME, notes_, self.now), {A: 3, B: 1})

    def test_claude_reads_with_no_transcripts(self):
        self.assertEqual(reads.claude_reads(self.dir / 'nope', HOME, {A}, self.now), {})

    def db(self, rows, sessions=((1, '/home/user/brain'),)):
        path = self.dir / 'state.db'
        con = sqlite3.connect(path)
        con.execute('CREATE TABLE sessions (id INTEGER PRIMARY KEY, cwd TEXT)')
        con.execute('CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id INTEGER, role TEXT, tool_calls TEXT, timestamp REAL)')
        con.executemany('INSERT INTO sessions VALUES (?, ?)', sessions)
        con.executemany('INSERT INTO messages (session_id, role, tool_calls, timestamp) VALUES (1, ?, ?, ?)', rows)
        con.commit()
        con.close()
        return path

    @staticmethod
    def call(tool, **args):
        return {'function': {'name': tool, 'arguments': json.dumps(args)}}

    def test_hermes_reads(self):
        t = lambda days_ago=0, seconds=0: (self.now - timedelta(days=days_ago) + timedelta(seconds=seconds)).timestamp()
        c, p = self.call, f'{HOME}/brain/notes/'
        rows = [('assistant', json.dumps([c('read_file', path=p + A), c('read_file', path=f'notes/{B}')]), t()),            # a relative path uses the session cwd
                ('assistant', json.dumps([c('terminal', command=f'cat ~/brain/notes/{A}')]), t()),
                ('assistant', json.dumps([c('terminal', command=f'grep x ~/brain/notes/{A}')]), t()),
                ('assistant', json.dumps([c('execute_code', code=f'r = read_file(path="{p}{A}")\nterminal("cat ~/brain/notes/{B}")')]), t()),
                ('assistant', json.dumps([c('tool_call', **{'name': 'read_file', 'arguments': {'path': p + A}})]), t()),             # a wrapped call
                ('assistant', json.dumps([c('tool_call', **{'name': 'read_file', 'arguments': json.dumps({'path': p + A})})]), t()),
                ('assistant', json.dumps([c('read_file', path=f'{HOME}/brain/sessions/{A}')]), t()),                         # not a Note
                ('assistant', json.dumps([c('search_files', path=p + A)]), t()),
                ('assistant', json.dumps([c('read_file', path=p + A)]), t(31)),                                              # out of the window
                ('assistant', 'brain not json', t()), ('assistant', json.dumps([{'function': 'brain'}]), t()),
                ('assistant', json.dumps([c('read_file', path=p + B)]), t(3)), ('assistant', json.dumps([c('write_file', path=p + B)]), t(3, 60))]  # B, 3 days ago: a read, then a save
        got = reads.hermes_reads(self.db(rows), HOME, {A, B}, self.now)
        self.assertEqual(got, {A: 5, B: 2})  # A: read_file, cat, execute_code, and two wrapped calls

    def test_hermes_reads_unreadable_database(self):
        self.assertIsNone(reads.hermes_reads(self.dir / 'nope.db', HOME, {A}, self.now))
        bad = self.dir / 'bad.db'
        bad.write_text('x')
        self.assertIsNone(reads.hermes_reads(bad, HOME, {A}, self.now))


class AgentUse(unittest.TestCase):
    TODAY = NOW.date()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name)
        (self.brain / 'notes').mkdir()
        (self.brain / 'sessions').mkdir()
        self.addCleanup(self.tmp.cleanup)

    def touch(self, folder, name):
        (self.brain / folder / name).write_text('x')

    def test_agent_of_and_file_day(self):
        self.assertEqual([agents.agent_of(n) for n in ('2026-10-28-claude-x.md', '2026-10-28-hermes-telegram-ab12.md', '2026-10-28-other-x.md', 'README.md')],
                         ['claude', 'hermes', 'other', 'other'])
        self.assertEqual(str(agents.file_day(Path('2026-10-23-claude-x.md'))), '2026-10-23')
        self.touch('notes', 'no-date-claude-x.md')
        self.assertEqual(agents.file_day(self.brain / 'notes' / 'no-date-claude-x.md'), datetime.now().date())  # falls back to the file time

    def test_daily_counts_by_file_name(self):
        for folder, name in [('notes', '2026-10-28-claude-a.md'), ('notes', '2026-10-28-claude-b.md'), ('notes', '2026-10-27-hermes-c.md'),
                             ('sessions', '2026-10-28-claude-s1-aa.md'), ('sessions', '2026-10-28-hermes-t-bb.md'), ('sessions', '2026-10-28-hermes-t-cc.md'),
                             ('notes', '2026-09-29-claude-old.md'),      # 29 days ago: the first day
                             ('notes', '2026-09-28-claude-older.md'),    # 30 days ago: out
                             ('notes', '2026-10-29-claude-future.md'),   # tomorrow: out
                             ('notes', '2026-10-28-other-x.md')]:        # not an Agent
            self.touch(folder, name)
        got = agents.daily(self.brain, self.TODAY)
        self.assertEqual((got['claude']['saved'][29], got['hermes']['saved'][28], got['claude']['sessions'][29], got['hermes']['sessions'][29]), (2, 1, 1, 2))
        self.assertEqual((got['claude']['saved'][0], sum(got['claude']['saved']), sum(got['hermes']['saved'])), (1, 3, 1))

    def db(self, rows):
        path = self.brain / 'state.db'
        con = sqlite3.connect(path)
        con.execute('CREATE TABLE messages (id INTEGER PRIMARY KEY, role TEXT, tool_calls TEXT, timestamp REAL)')
        con.executemany('INSERT INTO messages (role, tool_calls, timestamp) VALUES (?, ?, ?)', rows)
        con.commit()
        con.close()
        return path

    @staticmethod
    def call(tool, **args):
        return {'function': {'name': tool, 'arguments': json.dumps(args)}}

    def test_hermes_searches(self):
        t = lambda days_ago: (NOW - timedelta(days=days_ago)).timestamp()
        rows = [('assistant', json.dumps([self.call('terminal', command='rg -n x ~/brain/notes')]), t(0)),
                ('assistant', json.dumps([self.call('terminal', command='grep -ri x ~/brain/'), self.call('terminal', command='find ~/brain/ -name x')]), t(1)),
                ('assistant', json.dumps([self.call('terminal', command='cat ~/brain/notes/a.md')]), t(0)),   # a Read, not a search
                ('assistant', json.dumps([self.call('terminal', command='rg x ~/projects')]), t(0)),          # not the Brain
                ('assistant', json.dumps([self.call('read_file', path='~/brain/notes/a.md', command='rg')]), t(0)),  # not the terminal tool
                ('assistant', json.dumps([self.call('execute_code', code='grep brain/')]), t(0)),
                ('user', json.dumps([self.call('terminal', command='rg x ~/brain/')]), t(0)),                  # not an assistant row
                ('assistant', json.dumps([self.call('terminal', command='rg x ~/brain/')]), t(30)),            # out of the 30 days
                ('assistant', 'brain/ not json', t(0)),
                ('assistant', json.dumps({'function': 'brain/'}), t(0)),
                ('assistant', json.dumps([self.call('terminal', command='rg x ~/brain/')]), t(29))]            # the first day
        got = agents.hermes_searches(self.db(rows), NOW)
        self.assertEqual((got[29], got[28], got[0], sum(got)), (1, 2, 1, 4))

    def test_hermes_searches_unreadable_database(self):
        self.assertIsNone(agents.hermes_searches(self.brain / 'nope.db', NOW))
        bad = self.brain / 'bad.db'
        bad.write_text('not a database')
        self.assertIsNone(agents.hermes_searches(bad, NOW))
        self.assertIsNone(agents.hermes_searches(self.brain / 'notes', NOW))

    def test_server_adds_the_claude_and_hermes_reads_and_says_when_claude_is_missing(self):
        (self.brain / 'notes' / A).write_text('x')
        (self.brain / 'notes' / B).write_text('x')
        good = {'files': {}, 'claude': {'searches': {}, 'reads': {A: 2, B: 1, 'gone.md': 9}}}
        at = datetime(2026, 10, 28, 20, 0, tzinfo=TZ)
        for m, want in [({'ok': True, 'elapsed': 1, 'data': good, 'last_good': good, 'last_good_at': at}, ({B: 2, A: 2}, (True, False, None))),
                        ({**OFFLINE, 'last_good': good, 'last_good_at': at}, ({B: 2, A: 2}, (True, True, at.isoformat()))),
                        (OFFLINE, ({B: 1}, (False, True, None)))]:
            server._cache.clear()
            with mock.patch.object(server, 'FIXTURES', False), mock.patch.object(server, 'BRAIN', self.brain), mock.patch.object(server, 'REPLICA', mock.Mock(get=lambda: {'ok': True, 'elapsed': 1, 'data': {'files': {}, 'hermes_reads': {B: 1}}, 'last_good': None, 'last_good_at': None})), mock.patch.object(server, 'MASTER', mock.Mock(get=lambda: m)), \
                    mock.patch.object(Path, 'home', return_value=Path(HOME)):
                v = server.current_overview()['notes']
            self.assertEqual({n['name']: n['reads'] for n in v['most_read']}, want[0])
            self.assertEqual((v['claude_reads']['known'], v['claude_reads']['offline'], v['claude_reads']['as_of']), want[1])

    def test_claude_searches_series(self):
        got = agents.claude_searches({'2026-10-28': 3, '2026-10-20': 1, '2026-08-01': 9}, self.TODAY)
        self.assertEqual((len(got), got[29], got[21], sum(got)), (30, 3, 1, 4))
        self.assertIsNone(agents.claude_searches(None, self.TODAY))

    def test_server_shows_the_last_good_claude_searches_with_their_age(self):
        good = {'files': {}, 'claude': {'searches': {datetime.now().astimezone().date().isoformat(): 4}}}  # the server reads the real clock
        at = datetime(2026, 10, 28, 20, 0, tzinfo=TZ)
        for m, want in [({'ok': True, 'elapsed': 1, 'data': good, 'last_good': good, 'last_good_at': at}, (4, False, None)),
                        ({**OFFLINE, 'last_good': good, 'last_good_at': at}, (4, True, at.isoformat())),
                        (OFFLINE, (None, True, None)),
                        ({'ok': True, 'elapsed': 1, 'data': {'files': {}}, 'last_good': None, 'last_good_at': None}, (None, False, None))]:  # an older probe: no field
            server._cache.clear()
            with mock.patch.object(server, 'FIXTURES', False), mock.patch.object(server, 'BRAIN', self.brain), mock.patch.object(server, 'REPLICA', mock.Mock(get=lambda: OFFLINE)), mock.patch.object(server, 'MASTER', mock.Mock(get=lambda: m)):
                c = server.current_overview()['agents']['claude']
            self.assertEqual((None if c['searches'] is None else c['searches'][29], c['offline'], c['as_of']), want)

    def test_view_sums_the_last_7_days_and_computes_the_save_rate(self):
        series = {'claude': {'saved': [9] * 23 + [1, 0, 0, 0, 0, 0, 1], 'sessions': [9] * 23 + [4] * 7, 'searches': None},
                  'hermes': {'saved': [0] * 30, 'sessions': [0] * 30, 'searches': [1] * 30}}
        v = agents.view(self.TODAY, series, claude_offline=True)
        self.assertEqual(v['claude']['week'], {'saved': 2, 'sessions': 28, 'searches': None, 'rate': 2 / 28})
        self.assertEqual(v['hermes']['week'], {'saved': 0, 'sessions': 0, 'searches': 7, 'rate': None})
        self.assertEqual((v['days'][0], v['days'][29], v['claude']['offline'], v['hermes'].get('offline')), ('2026-09-29', '2026-10-28', True, None))


NOTE = """---
date: 2026-10-28
agent: claude
topics: brain, dashboard
---
## Summary
What is this?
"""


class Notes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name)
        (self.brain / 'notes').mkdir()
        self.addCleanup(self.tmp.cleanup)

    def add(self, name, text=NOTE, mtime=None):
        p = self.brain / 'notes' / name
        p.write_text(text)
        if mtime:
            os.utime(p, (mtime, mtime))
        return p

    def test_listing_is_newest_first_by_the_date_in_the_name_then_the_file_time(self):
        self.add('2026-10-27-claude-b.md', mtime=300)
        self.add('2026-10-28-hermes-a-note.md', mtime=100)
        self.add('2026-10-28-claude-c.md', mtime=200)
        self.add('README.md')
        self.add('2026-10-28-other-x.md')
        self.add('2026-10-20-claude-old.md')
        got = notes.listing(self.brain)
        self.assertEqual([n['name'] for n in got], ['2026-10-28-claude-c.md', '2026-10-28-hermes-a-note.md', '2026-10-27-claude-b.md', '2026-10-20-claude-old.md'])
        self.assertEqual(got[1], {'name': '2026-10-28-hermes-a-note.md', 'title': 'A note', 'agent': 'hermes', 'date': '2026-10-28'})

    def test_listing_with_no_notes_folder(self):
        self.assertEqual(notes.listing(self.brain / 'nope'), [])

    def test_view_counts_recent_most_read_and_zero(self):
        entries = [notes.entry(f'2026-10-{d}-claude-n{d}.md') for d in (28, 27, 26, 25, 24, 23, 22)]  # newest first
        reads = {'2026-10-22-claude-n22.md': 5, '2026-10-26-claude-n26.md': 2, '2026-10-24-claude-n24.md': 2, '2026-10-23-claude-n23.md': 1}
        v = notes.view(entries, reads, {'known': True, 'offline': False, 'as_of': None}, limit=3)
        self.assertEqual(v['count'], 7)
        self.assertEqual([n['name'][8:10] for n in v['recent']], ['28', '27', '26'])
        self.assertEqual([(n['name'][8:10], n['reads']) for n in v['most_read']], [('22', 5), ('26', 2), ('24', 2)])  # equal Reads: newest first
        self.assertEqual([n['name'][8:10] for n in v['zero']], ['28', '27', '25'])
        self.assertEqual(v['recent'][2]['reads'], 2)

    def test_read_a_note(self):
        self.add('2026-10-28-claude-x.md')
        n = notes.read(self.brain, '2026-10-28-claude-x.md')
        self.assertEqual((n['title'], n['agent'], n['date'], n['topics']), ('X', 'claude', '2026-10-28', 'brain, dashboard'))
        self.assertEqual(n['body'], '## Summary\nWhat is this?\n')

    def test_read_a_note_without_frontmatter(self):
        self.add('2026-10-28-claude-x.md', '## Summary\nNo frontmatter\n')
        self.assertEqual(notes.read(self.brain, '2026-10-28-claude-x.md')['body'], '## Summary\nNo frontmatter\n')

    def test_read_refuses_everything_that_is_not_a_note_in_notes(self):
        self.add('2026-10-28-claude-x.md')
        (self.brain / 'sessions').mkdir()
        (self.brain / 'sessions' / '2026-10-28-claude-s.md').write_text('digest')
        (self.brain / 'secret.md').write_text('secret')
        os.symlink(self.brain / 'secret.md', self.brain / 'notes' / '2026-10-28-claude-link.md')
        for name in ['../sessions/2026-10-28-claude-s.md', '../notes/2026-10-28-claude-x.md', '/etc/passwd', '2026-10-28-claude-x.md/', '2026-10-28-claude-..md/../x.md',
                     '2026-10-28-claude-x.md\x00', 'secret.md', 'AGENTS.md', '2026-10-28-claude-missing.md', '2026-10-28-other-x.md', '..', '', '2026-10-28-claude-link.md',
                     '2026-10-28-claude-x.txt', '2026-10-28-claude-../x.md', '2026-10-28-claude-x.md\n']:
            self.assertIsNone(notes.read(self.brain, name), repr(name))


@unittest.skipUnless(shutil.which('node'), 'node is needed to run the page script')
class MarkdownReader(unittest.TestCase):
    def render(self, text):
        js = "console.log(JSON.stringify(require('./static/text.js').markdown(process.argv[1])))"
        return json.loads(subprocess.run(['node', '-e', js, '--', text], cwd=server.HERE, capture_output=True, text=True, check=True).stdout)

    def test_html_in_a_note_is_escaped(self):
        out = self.render('<script>alert(1)</script>\n<img src=x onerror=alert(1)>\n# <b>h</b>\n- <i>x</i>')
        self.assertNotIn('<script', out)
        self.assertNotIn('<img', out)
        self.assertNotIn('<b>h', out)
        self.assertIn('&lt;script&gt;', out)
        self.assertIn('<h3>&lt;b&gt;h&lt;/b&gt;</h3>', out)

    def test_only_http_links_become_links_and_a_quote_cannot_leave_the_attribute(self):
        self.assertIn('<a href="https://x.com" target="_blank" rel="noopener noreferrer">go</a>', self.render('[go](https://x.com)'))
        self.assertNotIn('<a ', self.render('[go](javascript:alert(1))'))
        out = self.render('[go](https://x.com/"onmouseover="alert(1))')
        self.assertNotIn('" onmouseover', out)
        self.assertNotIn('"onmouseover=', out.replace('&quot;onmouseover=', ''))

    def test_formatting(self):
        out = self.render('## Summary\nA **bold** `code **not bold** <x>` word.\n- one\n- two\n\n1. first\n2. second\n\n```\n<b>raw</b>\nline 2\n```\nafter')
        self.assertEqual(out, '<h4>Summary</h4><p>A <b>bold</b> <code>code **not bold** &lt;x&gt;</code> word.</p><ul><li>one</li><li>two</li></ul>'
                              '<ol><li>first</li><li>second</li></ol><pre><code>&lt;b&gt;raw&lt;/b&gt;\nline 2</code></pre><p>after</p>')

    def test_an_unclosed_code_block_and_empty_text(self):
        self.assertEqual(self.render('```\nx < y'), '<pre><code>x &lt; y</code></pre>')
        self.assertEqual(self.render(''), '')


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.Handler.log_message = lambda *args: None
        cls.httpd =ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.httpd.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def setUp(self):
        server._cache.clear()

    def get(self, path):
        try:
            return urllib.request.urlopen(self.base + path)
        except urllib.error.HTTPError as e:
            return e

    def test_page_and_assets_are_served_by_the_server_itself(self):
        for path, ctype in [('/', 'text/html'), ('/static/app.js', 'javascript'), ('/static/charts.js', 'javascript'),
                            ('/static/fonts/Figtree-Variable.woff2', 'font/woff2'), ('/static/fonts/Bitter-Variable.woff2', 'font/woff2'), ('/static/fonts/GeistMono-Variable.woff2', 'font/woff2')]:
            r = self.get(path)
            self.assertEqual(r.status, 200, path)
            self.assertIn(ctype, r.headers['Content-Type'])
        html = self.get('/').read().decode() + self.get('/static/app.css').read().decode()
        self.assertNotIn('googleapis', html)
        self.assertNotIn('://', html.replace('www.w3.org', ''))

    def test_favicon_is_an_empty_answer(self):
        self.assertEqual(self.get('/favicon.ico').status, 204)

    def test_paths_outside_static_are_404(self):
        for path in ['/static/../server.py', '/static/%2e%2e/server.py', '/server.py', '/static/', '/static/fonts', '/etc/passwd']:
            self.assertEqual(self.get(path).status, 404, path)

    def test_overview_reads_the_sync_log(self):
        with mock.patch.object(server, 'BRAIN', server.HERE / 'no-such-brain'), mock.patch.object(server, 'MASTER', mock.Mock(get=lambda: OFFLINE)), \
                mock.patch.object(server, 'REPLICA', mock.Mock(get=lambda: OFFLINE)):
            data = json.load(self.get('/api/overview'))
        self.assertEqual([c['name'] for c in data['checks']], ['Last sync', 'Last Ingest, Homebot', 'Last Ingest, Master copy', 'Failures, 7 days', 'Drift', 'Homebot reachable'])
        self.assertEqual(data['notes'], {'count': 0, 'recent': [], 'most_read': [], 'zero': [], 'claude_reads': {'known': False, 'offline': True, 'as_of': None}})
        self.assertEqual(data['summary']['tone'], 'fail')  # no log, no run, no job
        self.assertEqual(len(data['strip']['runs']), 7)
        self.assertEqual((len(data['agents']['days']), data['agents']['hermes']['searches'], data['agents']['claude']['offline']), (30, None, True))

    def test_scenario_works_only_in_fixture_mode(self):
        with mock.patch.object(server, 'FIXTURES', False), mock.patch.object(server, 'BRAIN', server.HERE / 'no-such-brain'), \
                mock.patch.object(server, 'MASTER', mock.Mock(get=lambda: OFFLINE)), mock.patch.object(server, 'REPLICA', mock.Mock(get=lambda: OFFLINE)):
            self.assertEqual(json.load(self.get('/api/overview?scenario=ok'))['fixtures'], False)
            self.assertEqual(json.load(self.get('/api/overview?scenario=ok'))['summary']['tone'], 'fail')
        server._cache.clear()
        with mock.patch.object(server, 'FIXTURES', True):
            self.assertEqual(json.load(self.get('/api/overview?scenario=ok'))['summary']['tone'], 'ok')
            self.assertEqual(json.load(self.get('/api/overview?scenario=failed'))['summary']['tone'], 'fail')
            self.assertEqual(json.load(self.get('/api/overview?scenario=nope'))['fixtures'], True)

    def test_note_route(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'notes').mkdir()
            (Path(d) / 'notes' / '2026-10-28-claude-x.md').write_text(NOTE)
            (Path(d) / 'secret.md').write_text('secret')
            with mock.patch.object(server, 'FIXTURES', False), mock.patch.object(server, 'BRAIN', Path(d)):
                self.assertEqual(json.load(self.get('/api/note?name=2026-10-28-claude-x.md'))['topics'], 'brain, dashboard')
                for q in ['', '?name=', '?name=secret.md', '?name=..%2Fsecret.md', '?name=%2e%2e/secret.md', '?name=/etc/passwd', '?name=2026-10-28-claude-nope.md', '?other=1']:
                    self.assertEqual(self.get('/api/note' + q).status, 404, q)

    def test_note_route_in_fixture_mode_serves_only_fixture_notes(self):
        with mock.patch.object(server, 'FIXTURES', True):
            name = fixtures.notes_view(NOW)['recent'][0]['name']
            self.assertEqual(json.load(self.get(f'/api/note?name={name}'))['agent'], 'claude')
            self.assertEqual(self.get('/api/note?name=2026-10-28-claude-x.md').status, 404)

    def test_security_headers(self):
        r = self.get('/')
        self.assertIn("default-src 'self'", r.headers['Content-Security-Policy'])
        self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')


class Bind(unittest.TestCase):
    def test_never_all_interfaces(self):
        for ip in ('0.0.0.0', '::'):
            with mock.patch.dict('os.environ', {'DASHBOARD_BIND': ip}), self.assertRaises(SystemExit):
                server.bind_addresses()

    def test_no_tailscale_ip_stops_the_server(self):
        with mock.patch.dict('os.environ', {}, clear=True), mock.patch('subprocess.run', side_effect=FileNotFoundError), \
                self.assertRaises(SystemExit):
            server.bind_addresses()
        with mock.patch.dict('os.environ', {}, clear=True), mock.patch('subprocess.run', return_value=mock.Mock(stdout='')), \
                self.assertRaises(SystemExit):
            server.bind_addresses()

    def test_uses_the_tailscale_ip(self):
        with mock.patch.dict('os.environ', {}, clear=True), mock.patch('subprocess.run', return_value=mock.Mock(stdout='100.64.0.1\n')):
            self.assertEqual(server.bind_addresses(), ['100.64.0.1', '127.0.0.1'])  # Windows reaches WSL on 127.0.0.1


class SiteServer(unittest.TestCase):
    def test_clean_urls_and_no_way_out_of_the_folder(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'site').mkdir()
            (Path(d) / 'site' / 'note.html').write_text('<p>note</p>')
            (Path(d) / 'secret.txt').write_text('secret')
            srv = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(server.Site, directory=str(Path(d) / 'site')))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            get = lambda path: http.client.HTTPConnection('127.0.0.1', srv.server_port, timeout=5)
            for path, want in [('/note.html', 200), ('/note', 200), ('/nope', 404), ('/../secret.txt', 404), ('/%2e%2e/secret.txt', 404)]:
                c = get(path); c.request('GET', path); self.assertEqual(c.getresponse().status, want, path)
            srv.shutdown()


if __name__ == '__main__':
    unittest.main()
