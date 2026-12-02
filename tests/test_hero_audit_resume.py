"""Exercise real Windows workers through independent coordinator processes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import audit_hero_case as audit


class Probe(unittest.TestCase):
    # Named explicitly by the disposable worker, never discovered as a suite.
    def slow(self):
        Path('started.txt').write_text(str(os.getpid()), encoding='ascii')
        time.sleep(12)
        self.fail('The five-second lease did not terminate this worker')

    def quick(self):
        self.assertEqual(Path.cwd().parent.name, 'cases')
        self.assertEqual(Path(os.environ['WUJIANG_MATCH_HISTORY_DB']).parent, Path.cwd())
        Path('started.txt').write_text(str(os.getpid()), encoding='ascii')


def coordinator(root, command):
    with audit.RunLock(root / 'worker.lock'):
        if command == 'seed':
            path, state = audit.state_for(root, 'budget_probe')
            state['used_seconds'] = 55
            audit.atomic_json(path, state)
            return state['used_seconds']
        hero = 'budget_probe' if command in ('slow', 'at-cap') else 'skip_probe'
        test = 'slow' if command == 'slow' else 'quick'
        spec = dict(hero=hero, kind='rule_case', test=__name_for_probe(test),
                    case_id=command, seed=17, timeout=12, expected='执行器边界')
        return audit.dispatch(root, spec, audit.source_context())


def __name_for_probe(test):
    return 'test_hero_audit_resume.Probe.' + test


class ReceiptEnvironmentTests(unittest.TestCase):
    def test_previous_windows_build_keeps_only_matching_signed_evidence(self):
        current_os = 'Windows-11-10.0.26300-SP0'
        prior_os = 'Windows-11-10.0.26200-SP0'
        machine = dict(name='audit-host', cpu='test-cpu', processors=16, arch='AMD64',
                       os=current_os, python='3.12')
        previous = {'validity': 'previous-runtime'}
        context = dict(validity='current-runtime', machine=machine,
                       versions_for_os={prior_os: previous}.__getitem__)
        packet = dict(machine=machine | {'os': prior_os}, worker_limits=audit.LIMITS,
                      runtime_sha256=previous['validity'])
        entry = dict(key='key', identity=audit.fingerprint(['key', previous['validity'], 'test-sha']))
        request = dict(kind='rule_case')

        self.assertTrue(audit.receipt_identity_matches(context, request, ROOT, packet, entry, 'test-sha'))
        self.assertFalse(audit.receipt_identity_matches(context, request, ROOT, packet, entry, 'edited-test'))
        for changes in ({'cpu': 'other-cpu'}, {'python': '3.13'}, {'os': 'Windows-11-10.0.26100-SP0'}):
            with self.subTest(changes=changes):
                invalid = packet | {'machine': packet['machine'] | changes}
                self.assertFalse(audit.receipt_identity_matches(context, request, ROOT, invalid, entry, 'test-sha'))
        invalid = packet | {'worker_limits': audit.LIMITS | {'cpu_percent': 6}}
        self.assertFalse(audit.receipt_identity_matches(context, request, ROOT, invalid, entry, 'test-sha'))


@unittest.skipUnless(os.name == 'nt', 'Acceptance requires Windows Job limits')
class ResumeAcceptance(unittest.TestCase):
    def test_real_processes_after_restart(self):
        with tempfile.TemporaryDirectory() as name:
            self.verify(Path(name))

    def verify(self, root):
        def fresh(command):
            result = subprocess.run([sys.executable, str(Path(__file__).resolve()), 'child', str(root), command],
                                    cwd=ROOT, capture_output=True, text=True, timeout=25, check=True)
            return json.loads(result.stdout)

        self.assertEqual(fresh('seed'), 55)
        slow = fresh('slow')
        self.assertEqual((slow['status'], slow['grant_seconds'], slow['used_seconds']), ('timeout', 5, 60))
        case = root / slow['directory']
        self.assertTrue((case / 'started.txt').is_file())
        record = json.loads((case / 'audit.json').read_text(encoding='utf-8'))
        self.assertLessEqual(record['elapsed_seconds'], 5)
        self.assertEqual(fresh('at-cap')['status'], 'budget_exhausted')
        self.assertEqual(len(list((root / 'cases').iterdir())), 1)
        first = fresh('quick')
        self.assertEqual(first['status'], 'ok')
        again = fresh('quick')
        self.assertEqual((again['status'], again['directory']), ('skipped', first['directory']))
        self.assertEqual(len(list((root / 'cases').iterdir())), 2)
        state = json.loads((root / 'heroes/skip_probe.json').read_text(encoding='utf-8'))
        self.assertEqual(state['used_seconds'], first['used_seconds'])
        evidence = dict(start_seconds=55, requested_seconds=12, slow=slow, measured_seconds=record['elapsed_seconds'],
                        last_phase=record['result']['phase'], at_cap='no dispatch', first=first, restart=again,
                        worker_directories=2, limits=audit.LIMITS)
        audit.atomic_json(root / 'acceptance.json', evidence)
        return evidence


if __name__ == '__main__':
    if sys.argv[1:2] == ['child']:
        print(json.dumps(coordinator(Path(sys.argv[2]), sys.argv[3])))
    elif sys.argv[1:2] == ['--record']:
        target = audit.REPORTS / 'acceptance' / str(time.time_ns())
        target.mkdir(parents=True)
        print(json.dumps(ResumeAcceptance().verify(target)), target)
    else:
        unittest.main()
