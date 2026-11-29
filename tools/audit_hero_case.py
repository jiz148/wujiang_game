"""Run one offline hero rule, inventory or AI measurement under Windows hard limits."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from wujiang.tools.ai_stress import (
    ChildGroup, RunLock, SCENARIOS, atomic_json, read_json, source_identity, start_child, stop_child,
)
from wujiang.tools.ai_stress_resources import pressure_reason, process_memory, system_resources

CASES = ROOT / 'docs' / 'hero-audit-cases.json'
REPORTS = ROOT / 'reports' / 'hero-rule-audit'


def system_stop():
    return pressure_reason({'system': system_resources(), 'coordinator': process_memory()}, {})


def run_one(spec, directory):
    group = ChildGroup(memory_mb=768, workers=1, cpu_percent=5)
    child = None
    try:
        if not group.limits['hard_limits']:
            return dict(status='guard_unavailable')
        reason = system_stop()
        if reason:
            return dict(status=reason)
        child = start_child(ROOT, spec, directory, group)
        process = child['process']
        deadline = child['started'] + spec['timeout']
        reason = child.get('startup_error')
        while not reason and process.poll() is None:
            if time.monotonic() >= deadline:
                reason = 'timeout'
            elif group.memory_exceeded(process):
                reason = 'memory_limit'
            else:
                reason = system_stop()
            if not reason:
                time.sleep(0.05)
        if reason or group.memory_exceeded(process):
            return dict(status=reason or 'memory_limit', phase=read_json(directory / 'progress.json', {}))
        result = read_json(directory / 'result.json', {})
        status = result.get('status', 'error')
        if process.returncode and status in ('ok', 'blocked'):
            status = 'error'
        return dict(status=status, exit_code=process.returncode,
                    observed=result, phase=read_json(directory / 'progress.json', {}))
    finally:
        try:
            if child:
                stop_child(child)
        finally:
            group.close()
            if child:
                try:
                    child['process'].wait(timeout=1)
                except subprocess.TimeoutExpired as exc:
                    raise RuntimeError('Worker exit unconfirmed after closing the job') from exc


def dimensions(spec, result):
    status = result['status']
    rule_status = status if spec['kind'] == 'rule_case' else 'not_tested'
    ai_status = status if spec['kind'] in ('skill', 'full') else 'not_measured'
    runtime_status = ('executed' if status in ('ok', 'mismatch', 'blocked')
                      and 'observed' in result else status)
    return dict(rule_expectation=rule_status, ai_timing=ai_status, runtime=runtime_status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hero', help='Registered hero code such as excel_r114')
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument('--case', help='Named source expectation in docs/hero-audit-cases.json')
    task.add_argument('--skill', help='Measure this skill in isolation')
    task.add_argument('--full', action='store_true', help='Measure standard AI choosing freely')
    task.add_argument('--inventory', action='store_true')
    task.add_argument('--catalog', action='store_true')
    parser.add_argument('--scenario', choices=SCENARIOS, default='mixed-contact')
    parser.add_argument('--seed', type=int, default=17)
    parser.add_argument('--timeout', type=float, help='Shorten the hard worker deadline in seconds')
    args = parser.parse_args()
    if not args.catalog and not args.hero:
        parser.error('--hero is required for this task')
    kind = ('catalog' if args.catalog else 'rule_case' if args.case else
            'skill' if args.skill else 'full' if args.full else 'inventory')
    limit = 12 if args.case else 8
    timeout = limit if args.timeout is None else args.timeout
    if not 0 < timeout <= limit:
        parser.error(f'--timeout must be greater than zero and at most {limit}')
    spec = dict(kind=kind, hero=args.hero, skill=args.skill, scenario=args.scenario,
                units=30, seed=args.seed, samples=3, timeout=timeout)
    if args.case:
        cases = json.loads(CASES.read_text(encoding='utf-8')).get(args.hero, {})
        if args.case not in cases:
            parser.error(f'Unknown expectation for {args.hero}: {args.case}')
        spec.update(cases[args.case], case_id=args.case)
    REPORTS.mkdir(parents=True, exist_ok=True)
    directory = REPORTS / uuid4().hex
    with RunLock(REPORTS / 'worker.lock'):
        directory.mkdir()
        atomic_json(directory / 'request.json', spec)
        source_hash = None
        try:
            # Includes the working tree, including uncommitted source and tests.
            source_hash = source_identity(ROOT)[0]
            result = run_one(spec, directory)
        except (OSError, RuntimeError) as exc:
            result = dict(status='error', error=f'{type(exc).__name__}: {exc}')
        atomic_json(directory / 'audit.json', dict(request=spec, result=result,
                    dimensions=dimensions(spec, result), source_sha256=source_hash,
                    python=sys.version, worker_limits=dict(cpu_percent=5, memory_mb=768)))
    print(f"{kind}: {result['status']}  {directory / 'audit.json'}", flush=True)
    return 0 if result['status'] == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
