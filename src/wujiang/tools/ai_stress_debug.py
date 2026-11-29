"""Opt-in live diagnostic launcher for an unchanged, frozen pressure worker.

Only cooperative callbacks on the executing thread read frames. Never walk
another thread's stack or enable timed faulthandler dumps on this machine.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import functools
import json
import os
from pathlib import Path
import sys
import threading
import time


class DurableJournal:
    def __init__(self, path, max_bytes=64 * 1024):
        self.path, self.max_bytes = Path(path), max_bytes
        self.lock = threading.Lock()
        self.sequence = 0

    def write(self, event, /, **details):
        with self.lock:
            self.sequence += 1
            row = dict(schema=2, time_utc=datetime.now(timezone.utc).isoformat(),
                       monotonic=time.monotonic(), cpu_seconds=time.process_time(),
                       pid=os.getpid(), sequence=self.sequence, event=event, data=details)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size >= self.max_bytes:
                self.path.replace(self.path.with_suffix('.previous.jsonl'))
            with self.path.open('a', encoding='utf-8', newline='\n') as stream:
                stream.write(json.dumps(row, ensure_ascii=True, separators=(',', ':')) + '\n')
                stream.flush()
                os.fsync(stream.fileno())


def location(code):
    filename = code.co_filename.replace('\\', '/')
    return dict(file='src/' + filename.split('/src/', 1)[-1] if '/src/' in filename else filename,
                function=code.co_qualname, line=code.co_firstlineno)


def boundary_codes():
    # Import at the first execute_request, after the original fixture exists.
    from wujiang.tactical.rooms import ai
    from wujiang.tactical.rooms.ai_skill_candidates import SkillCandidateBuilder
    from wujiang.tactical.rooms.ai_reaction_candidates import ReactionCandidateBuilder
    from wujiang.tactical.engine.core import Battle
    from wujiang.tactical import prediction
    entries = [('skill.candidates', SkillCandidateBuilder.build_skill_candidates),
               ('reaction.candidates', ReactionCandidateBuilder.build_reaction_candidates)]
    for owner, names in ((ai, ('skill_payloads_for_action', 'skill_payload_has_effective_enemy_impact',
                              'score_skill_payload', 'build_move_candidates')),
                         (Battle, ('build_queued_action', 'apply_action')),
                         (prediction, ('prediction_rollback',))):
        entries.extend((name, getattr(owner, name)) for name in names if hasattr(owner, name))
    codes = {}
    for name, function in entries:
        function = getattr(function, '__func__', function)
        while hasattr(function, '__wrapped__'):
            function = function.__wrapped__
        if hasattr(function, '__code__'):
            codes[function.__code__] = name
    return codes


class CooperativeBreadcrumbs:
    """Selected function entries only; throttled fsync, bounded caller names.

    This is diagnostic instrumentation, never an uninstrumented timing pass.
    No frame, actor, action, or game object is retained in the log or callback.
    """
    def __init__(self, journal, codes=None, interval=1.0):
        self.journal, self.codes, self.interval = journal, codes, interval
        self.last_write = float('-inf')
        self.tool = None

    def enter(self, code, offset):
        now = time.monotonic()
        if now - self.last_write < self.interval:
            return
        self.last_write = now
        frame = sys._getframe(1)  # Current executing thread only.
        values = frame.f_locals
        actor = values.get('actor')
        if actor is None:
            actor = values.get('reactor')
        skill = values.get('skill')
        action = values.get('action')
        skill_code = getattr(skill, 'code', '')
        if not skill_code and isinstance(action, dict):
            skill_code = action.get('code') or action.get('action_code', '')
        callers = []
        try:
            current = frame
            for _ in range(8):
                if current is None:
                    break
                callers.append(location(current.f_code) | {'line': current.f_lineno})
                current = current.f_back
            self.journal.write('boundary', boundary=self.codes[code], **location(code),
                               hero=str(getattr(actor, 'hero_code', ''))[:100],
                               skill=str(skill_code)[:100], callers=callers)
        finally:
            del frame, current, values

    def __enter__(self):
        if not hasattr(sys, 'monitoring'):
            raise RuntimeError('Freeze diagnostics require Python 3.12 monitoring')
        self.codes = boundary_codes() if self.codes is None else self.codes
        m = sys.monitoring
        self.tool = next((i for i in (4, 3) if m.get_tool(i) is None), None)
        if self.tool is None:
            raise RuntimeError('No free monitoring slot for freeze diagnostics')
        m.use_tool_id(self.tool, 'ai_stress_freeze_debug')
        try:
            m.register_callback(self.tool, m.events.PY_START, self.enter)
            for code in self.codes:
                m.set_local_events(self.tool, code, m.events.PY_START)
            self.journal.write('boundaries.enabled', entries=[location(c) for c in self.codes])
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        if self.tool is not None:
            m = sys.monitoring
            for code in self.codes:
                m.set_local_events(self.tool, code, 0)
            m.register_callback(self.tool, m.events.PY_START, None)
            m.free_tool_id(self.tool)
            self.tool = None


@contextmanager
def diagnostic_worker(worker, directory):
    journal = DurableJournal(Path(directory) / 'freeze-debug.jsonl')
    original_run, original_execute = worker.run_job, worker.execute_request

    @functools.wraps(original_execute)
    def execute(*args, **kwargs):
        journal.write('request.begin')
        try:
            with CooperativeBreadcrumbs(journal):
                result = original_execute(*args, **kwargs)
            journal.write('request.end')
            return result
        except BaseException as exc:
            journal.write('request.error', error=type(exc).__name__)
            raise

    @functools.wraps(original_run)
    def run(spec, directory, progress):
        def checkpoint(phase, **details):
            # Serialize only the existing small progress payload, never locals.
            journal.write('phase', phase=phase, details=details)
            return progress(phase, **details)
        journal.write('worker.begin', job=spec.get('job_id'), hero=spec.get('hero'),
                      skill=spec.get('skill'), source=spec.get('source'),
                      diagnostic_instrumented=True)
        result = original_run(spec, directory, checkpoint)
        result['diagnostic_instrumented'] = True
        journal.write('worker.end', status=result.get('status'))
        return result

    worker.run_job, worker.execute_request = run, execute
    try:
        yield
    finally:
        worker.run_job, worker.execute_request = original_run, original_execute


def main():
    # This file is executed by absolute LIVE path; PYTHONPATH remains frozen.
    # All game imports and the original worker come from the pinned snapshot.
    from wujiang.tools import ai_stress_worker as worker
    directory = Path(sys.argv[1]).resolve().parent
    with diagnostic_worker(worker, directory):
        return worker.main()


if __name__ == '__main__':
    raise SystemExit(main())
