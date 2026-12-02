"""Crash-resumable coordinator. Game imports and requests run only in children."""
from __future__ import annotations

import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
VERSION = 1
COORDINATOR_VERSION = '2026-11-28.1'
CLEANUP_GRACE_SECONDS = 10.0
SCENARIOS = ('mixed-open', 'mixed-contact', 'mixed-wounded-history',
             'electronic-equipped', 'hell-equipped', 'focus-equipped', 'mixed-reaction')
FLAGS = {'PYTHONIOENCODING': 'utf-8', 'PYTHONHASHSEED': '0', 'PYTHONDONTWRITEBYTECODE': '1',
         'WUJIANG_AI_WORKERS': '0'}


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('w', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        stream.flush()
        os.fsync(stream.fileno())
    with _json_checkpoint_lock(path):
        # External readers (such as antivirus) do not take our mutex. Retry
        # briefly, but leave persistent failures visible to the coordinator.
        for attempt in range(10):
            try:
                os.replace(temporary, path)
                break
            except PermissionError as exc:
                if getattr(exc, 'winerror', None) not in (5, 32, 33) or attempt == 9:
                    raise
                time.sleep(min(.002 * 2 ** attempt, .020))


@contextlib.contextmanager
def _json_checkpoint_lock(path):
    if os.name != 'nt':
        yield
        return
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    create.restype = wintypes.HANDLE
    wait = kernel.WaitForSingleObject
    wait.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    wait.restype = wintypes.DWORD
    release = kernel.ReleaseMutex
    release.argtypes = (wintypes.HANDLE,)
    release.restype = wintypes.BOOL
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    name = hashlib.sha256(os.path.normcase(str(Path(path).resolve())).encode('utf-8')).hexdigest()
    handle = create(None, False, 'Local\\WujiangAIStressJSON-' + name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        state = wait(handle, 2000)
        if state not in (0, 0x80):  # normal acquisition / owner died
            raise OSError('Timed out acquiring JSON checkpoint: ' + str(path))
        try:
            yield
        finally:
            release(handle)
    finally:
        close(handle)


def read_json(path, default=None):
    try:
        with _json_checkpoint_lock(path):
            return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def durable_bytes(path, raw):
    with path.open('wb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())


def source_files(root):
    files = {p for p in (root / 'src').rglob('*') if p.suffix in ('.py', '.json', '.c')}
    files.update(path for path in (root / 'data').glob('*.xlsx') if not path.name.startswith('~$'))
    files.update(root / name for name in ('run.py', 'start_windows_server.bat', 'start_windows_server_legacy.bat'))
    files.update((root / 'tools').glob('*.py'))
    files.update(p for p in (root / 'tests').rglob('*.py'))
    files.update((root / 'scripts').glob('*.ps1'))
    files.update(p for p in (root / 'static').rglob('*') if p.suffix in ('.js', '.css', '.html', '.json'))
    return sorted(p for p in files if p.is_file())


def source_identity(root):
    digest = hashlib.sha256()
    files = source_files(root)
    values = {}
    for path in files:
        raw = path.read_bytes()
        name = path.relative_to(root).as_posix()
        values[name] = hashlib.sha256(raw).hexdigest()
        digest.update(name.encode() + b'\0' + raw)
    return digest.hexdigest(), values


def freeze_source(root, target, identity, hashes, binaries):
    """Only source and selected immutable native artifacts; no live rooms."""
    target.mkdir(parents=True, exist_ok=True)
    for name, expected in hashes.items():
        raw = (root / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise RuntimeError('Source changed during capture; rerun after the edit finishes: ' + name)
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        durable_bytes(path, raw)
    for filename in binaries:
        binary = Path(filename).resolve()
        if not binary.is_relative_to((root / '.runtime').resolve()):
            continue
        for path in binary.parent.iterdir():
            if path.is_file() and path.suffix in ('.pyd', '.so', '.dll', '.json'):
                dest = target / path.relative_to(root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                durable_bytes(dest, path.read_bytes())
    if source_identity(root)[0] != identity:
        raise RuntimeError('Source changed during capture; no mixed-source run was started. Rerun.')
    atomic_json(target / 'stress-source.json', {'identity': identity, 'files': hashes})


def native_binaries(root):
    """Small source-keyed caches only; never copy the compiler or live data."""
    return sorted({str(path.resolve()) for directory in (root / '.runtime').glob('ai-*')
        if directory.is_dir() and 'toolchain' not in directory.name
        for path in directory.rglob('*') if path.is_file() and path.suffix in ('.pyd', '.so', '.dll')
        and (path.parent / 'manifest.json').is_file()})


class RunLock:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        self.stream = self.path.open('a+b')
        self.stream.seek(0)
        if self.path.stat().st_size == 0:
            self.stream.write(b'0'); self.stream.flush()
        self.stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.stream.close()
            raise RuntimeError('This report already has a running coordinator.') from None
        return self

    def __exit__(self, *_):
        self.stream.close()


class Store:
    def __init__(self, path):
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute('PRAGMA journal_mode=WAL')
        self.connection.execute('PRAGMA synchronous=FULL')
        self.connection.executescript('''
            CREATE TABLE IF NOT EXISTS revisions(id TEXT PRIMARY KEY, config TEXT NOT NULL, catalog TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, revision TEXT NOT NULL, priority INTEGER NOT NULL, kind TEXT NOT NULL,
                hero TEXT NOT NULL, skill TEXT NOT NULL, scenario TEXT NOT NULL, seed INTEGER NOT NULL,
                status TEXT NOT NULL, attempt INTEGER NOT NULL DEFAULT 0, spec TEXT NOT NULL,
                result TEXT, progress TEXT, error TEXT, started REAL, finished REAL);
            CREATE INDEX IF NOT EXISTS pending_jobs ON jobs(revision,status,priority,seed,scenario,hero);
        ''')

    def add(self, revision, kind, hero, scenario='', seed=17, skill='', **extra):
        spec = dict(kind=kind, hero=hero, scenario=scenario, seed=seed, skill=skill, **extra)
        key = hashlib.sha256((revision + json.dumps(spec, sort_keys=True)).encode()).hexdigest()[:24]
        priority = {'inventory': 0, 'full': 10, 'skill': 10, 'after_skill': 11, 'profile': 30}[kind]
        self.connection.execute('INSERT OR IGNORE INTO jobs(id,revision,priority,kind,hero,skill,scenario,seed,status,spec) VALUES(?,?,?,?,?,?,?,?,?,?)',
            (key, revision, priority, kind, hero, skill, scenario, seed, 'pending', json.dumps(spec)))
        return key

    def recover(self, revision):
        rows = list(self.connection.execute("SELECT id,hero,skill,progress,attempt FROM jobs WHERE revision=? AND status='running'", (revision,)))
        self.connection.execute("UPDATE jobs SET status='pending',error='Interrupted previous attempt; retry pending' WHERE revision=? AND status='running'", (revision,))
        self.connection.commit()
        return [dict(row) for row in rows]

    def claim(self, revision):
        row = self.connection.execute("SELECT * FROM jobs WHERE revision=? AND status='pending' ORDER BY priority,seed,scenario,hero,skill LIMIT 1", (revision,)).fetchone()
        if row is None:
            return None
        self.connection.execute("UPDATE jobs SET status='running',attempt=attempt+1,started=?,finished=NULL WHERE id=?", (time.time(), row['id']))
        self.connection.commit()
        return dict(self.connection.execute('SELECT * FROM jobs WHERE id=?', (row['id'],)).fetchone())

    def complete(self, key, status, result, error=None):
        self.connection.execute('UPDATE jobs SET status=?,result=?,error=?,finished=? WHERE id=?',
            (status, json.dumps(result, ensure_ascii=True, allow_nan=False), error, time.time(), key))
        self.connection.commit()

    def rows(self, revision):
        return [dict(row) for row in self.connection.execute('SELECT * FROM jobs WHERE revision=?', (revision,))]


def expand_skills(store, revision, hero, skills, scenarios, seed):
    for skill in skills:
        timing = skill.get('timing')
        for scenario in scenarios:
            if timing == 'passive' and scenario not in ('mixed-contact', 'mixed-reaction'):
                continue
            if timing == 'active' and scenario == 'mixed-reaction':
                continue
            store.add(revision, 'skill', hero, scenario, seed, skill['code'])
        if timing in ('active', 'instant') and 'mixed-contact' in scenarios:
            store.add(revision, 'after_skill', hero, 'mixed-contact', seed, skill['code'])


def schedule_profiles(store, revision, count):
    groups = {'full': {}, 'skill': {}, 'after_skill': {}}
    for row in store.rows(revision):
        result = read_json_text(row['result']) or {}
        if (row['kind'] not in groups or row['status'] not in ('ok', 'blocked')
                or result.get('diagnostic_instrumented') or not isinstance(result.get('median_ms'), (int, float))):
            continue
        key = row['hero'], row['skill']
        previous = groups[row['kind']].get(key)
        if previous is None or result['median_ms'] > previous[0]:
            groups[row['kind']][key] = result['median_ms'], row
    selected = []
    for kind, limit in (('full', (count + 2) // 3), ('skill', (count + 1) // 3), ('after_skill', count // 3)):
        selected.extend(row for _, row in sorted(groups[kind].values(), key=lambda x: x[0], reverse=True)[:limit])
    for row in selected:
        store.add(revision, 'profile', row['hero'], row['scenario'], row['seed'], row['skill'],
                  original_kind=row['kind'], original_job=row['id'], profile_version=1)
    store.connection.commit()


def worker_environment(source):
    return os.environ | FLAGS | {'PYTHONPATH': str(source / 'src') + os.pathsep + str(source)}


class ChildGroup:
    """Windows kill-on-parent-close job. Only our newly spawned workers join."""
    def __init__(self, memory_mb=None, workers=1, cpu_percent=None):
        self.handle = None
        self.port = None
        self.memory_hits = set()
        self.limits_required = memory_mb is not None or cpu_percent is not None
        self.limits = dict(memory_mb=memory_mb, workers=workers, cpu_percent=cpu_percent,
                           hard_limits=False)
        if os.name != 'nt':
            return
        import ctypes
        from ctypes import wintypes as w
        class Basic(ctypes.Structure):
            _fields_ = [('a', ctypes.c_int64), ('b', ctypes.c_int64), ('flags', w.DWORD),
                ('min', ctypes.c_size_t), ('max', ctypes.c_size_t), ('active', w.DWORD),
                ('affinity', ctypes.c_size_t), ('priority', w.DWORD), ('scheduling', w.DWORD)]
        class IO(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in ('read_ops', 'write_ops', 'other_ops', 'read', 'write', 'other')]
        class Extended(ctypes.Structure):
            _fields_ = [('basic', Basic), ('io', IO), ('process', ctypes.c_size_t), ('job', ctypes.c_size_t),
                       ('peak_process', ctypes.c_size_t), ('peak_job', ctypes.c_size_t)]
        self.api = ctypes.WinDLL('kernel32', use_last_error=True)
        self.api.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
        self.api.CreateJobObjectW.restype = w.HANDLE
        self.api.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        self.api.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        self.api.CloseHandle.argtypes = [w.HANDLE]
        handle = self.api.CreateJobObjectW(None, None)
        info = Extended(); info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if memory_mb is not None:
            info.basic.flags |= 0x100 | 0x200  # Per-process AND group committed-memory caps.
            info.process = memory_mb * 1024 * 1024
            info.job = info.process * workers
        if handle and self.api.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
            self.handle = handle
        elif handle:
            self.api.CloseHandle(handle)
        if self.handle and cpu_percent is not None:
            class CpuRate(ctypes.Structure):
                _fields_ = [('flags', w.DWORD), ('rate', w.DWORD)]
            cpu = CpuRate(0x1 | 0x4, cpu_percent * 100)
            if not self.api.SetInformationJobObject(self.handle, 15, ctypes.byref(cpu), ctypes.sizeof(cpu)):
                self.close()
        if self.handle and self.limits_required:
            self.api.CreateIoCompletionPort.argtypes = [w.HANDLE, w.HANDLE, ctypes.c_size_t, w.DWORD]
            self.api.CreateIoCompletionPort.restype = w.HANDLE
            self.api.GetQueuedCompletionStatus.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD),
                ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_void_p), w.DWORD]
            self.api.GetQueuedCompletionStatus.restype = w.BOOL
            class Association(ctypes.Structure):
                _fields_ = [('key', ctypes.c_void_p), ('port', w.HANDLE)]
            self.port = self.api.CreateIoCompletionPort(w.HANDLE(-1), None, 0, 1)
            association = Association(1, self.port)
            if (not self.port or not self.api.SetInformationJobObject(
                    self.handle, 7, ctypes.byref(association), ctypes.sizeof(association))):
                self.close()
        self.limits['hard_limits'] = bool(self.handle) and self.limits_required

    def assign(self, process):
        if self.handle:
            return bool(self.api.AssignProcessToJobObject(self.handle, int(process._handle)))
        return False

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle); self.handle = None
        if self.port:
            self.api.CloseHandle(self.port); self.port = None

    def memory_exceeded(self, process):
        """Also reject observed quota hits if a skill caught MemoryError itself.

        Windows documents these hard-limit messages as best-effort. They
        complement escaped MemoryError and resource counters, not proof that
        no allocation ever failed when the queue is empty.
        """
        if not self.port:
            return False
        import ctypes
        from ctypes import wintypes as w
        for _ in range(128):
            message, key, pid = w.DWORD(), ctypes.c_size_t(), ctypes.c_void_p()
            if not self.api.GetQueuedCompletionStatus(self.port, ctypes.byref(message),
                    ctypes.byref(key), ctypes.byref(pid), 0):
                break
            if message.value == 6:  # A new process: clear any recycled PID's history.
                self.memory_hits.discard(pid.value)
            elif message.value in (9, 10):
                self.memory_hits.add(pid.value)
        return getattr(process, 'pid', None) in self.memory_hits


def process_rss(process):
    try:
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes as w
            class Memory(ctypes.Structure):
                _fields_ = [('cb', w.DWORD), ('faults', w.DWORD)] + [(n, ctypes.c_size_t) for n in
                    ('peak', 'working', 'pool_peak', 'pool', 'nonpaged_peak', 'nonpaged', 'pagefile', 'pagefile_peak')]
            value = Memory(); value.cb = ctypes.sizeof(value)
            api = ctypes.WinDLL('psapi')
            api.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD]
            if api.GetProcessMemoryInfo(int(process._handle), ctypes.byref(value), value.cb):
                return value.working
        else:
            for line in Path(f'/proc/{process.pid}/status').read_text().splitlines():
                if line.startswith('VmRSS:'):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError):
        pass
    return 0


def start_child(source, request, directory, group, *, working_directory=None, environment=None):
    directory.mkdir(parents=True, exist_ok=True)
    atomic_json(directory / 'request.json', request)
    log = (directory / 'worker.log').open('wb')
    flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name == 'nt' else 0
    entry = ([str(Path(__file__).with_name('ai_stress_debug.py'))] if request.get('debug_freeze')
             else ['-m', 'wujiang.tools.ai_stress_worker'])
    process = subprocess.Popen([sys.executable, *entry, str(directory / 'request.json')],
        cwd=working_directory or source, env=worker_environment(source) | (environment or {}),
        stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
    assigned = group.assign(process)
    child = dict(process=process, log=log, directory=directory, started=time.monotonic(), progress_mtime=0,
                 peak_rss=0, job_object=assigned, request=request,
                 resource_limits=getattr(group, 'limits', None))
    if os.name == 'nt' and getattr(group, 'limits_required', False) and not assigned:
        child['startup_error'] = 'Cannot enforce worker resource limits; unguarded worker stopped'
        child['stop_reason'] = 'error'
        stop_child(child)
    return child


def stop_child(child):
    """Request termination without blocking the coordinator on Windows I/O.

    The process keeps its slot until poll confirms exit. A successful kill
    request is asynchronous on Windows; it does not imply a signalled handle.
    """
    process = child['process']
    errors = child.setdefault('cleanup_errors', [])
    def note_error(exc):
        message = type(exc).__name__ + ': ' + str(exc)
        if message not in errors and len(errors) < 4:
            errors.append(message)
    try:
        if process.poll() is None:
            now = time.monotonic()
            child.setdefault('stop_started', now)
            if not child.get('kill_sent') and now - child.get('last_kill_attempt', float('-inf')) >= 1:
                child['last_kill_attempt'] = now
                child['kill_attempts'] = child.get('kill_attempts', 0) + 1
                try:
                    process.kill()  # This Popen's owned handle, never a looked-up PID.
                    child['kill_sent'] = True
                except OSError as exc:
                    note_error(exc)
        child['cleanup_pending'] = process.poll() is None
    except OSError as exc:
        note_error(exc)
        child.setdefault('stop_started', time.monotonic())
        child['cleanup_pending'] = True
    finally:
        try:
            child['log'].close()
        except OSError as exc:
            note_error(exc)
    return not child['cleanup_pending']


def cleanup_details(child):
    return dict(pending=child.get('cleanup_pending', False),
                kill_attempts=child.get('kill_attempts', 0),
                wait_seconds=max(0, time.monotonic() - child.get('stop_started', time.monotonic())),
                errors=child.get('cleanup_errors', []), checked_at=time.time(),
                pid=getattr(child['process'], 'pid', None))


def child_result(run, child, config, failure):
    process, directory = child['process'], child['directory']
    result = read_json(directory / 'result.json', {})
    if (not failure and str(result.get('error', '')).startswith('MemoryError')
            and (child.get('resource_limits') or {}).get('hard_limits')):
        result['error_detail'] = result['error']
        failure = 'memory_limit'
    fixture = read_json(directory / 'fixture.json', {})
    needed = ('actor_name', 'actual_units', 'input_sha256')
    if child['request']['kind'] in ('inventory', 'full', 'after_skill'):
        needed += ('skills',)
    for name in needed:
        if name not in result and name in fixture:
            result[name] = fixture[name]
    status = failure or result.get('status', 'error')
    error = result.get('error') or (f'Worker exit {process.returncode}; last phase retained'
                                  if status not in ('ok', 'blocked') else None)
    result.update(artifact=directory.relative_to(run).as_posix(), peak_rss_bytes=child['peak_rss'],
                  child_exit=process.returncode, job_object=child['job_object'],
                  concurrent_workers=config['workers'] if child['request']['kind'] != 'profile' else 1)
    result['resource_limits'] = child.get('resource_limits')
    result['cpu_percent_limit'] = config.get('cpu_percent')
    if child['request'].get('debug_freeze'):
        result['diagnostic_instrumented'] = True
    if child.get('stop_started') is not None or child.get('cleanup_errors'):
        result['worker_cleanup'] = cleanup_details(child)
    if failure:
        result['error'] = error = child.get('startup_error') or failure
    if status not in ('ok', 'blocked'):
        try:
            result['traceback_tail'] = (directory / 'worker.log').read_text(encoding='utf-8', errors='replace')[-8000:]
        except OSError as exc:
            result['log_read_error'] = str(exc)
    return status, result, error


def shutdown_children(active, store, group):
    """Commit recovery before cleanup; one late exit cannot skip other jobs."""
    try:
        for key, child in active.items():
            if not child.get('terminal_saved'):
                store.connection.execute("UPDATE jobs SET status='pending',error='Interrupted by coordinator; last phase retained' WHERE id=?", (key,))
        store.connection.commit()
    finally:
        try:
            group.close()  # Kill-on-close applies only to this test's children.
        finally:
            for key, child in active.items():
                if not stop_child(child):
                    with contextlib.suppress(subprocess.TimeoutExpired, OSError, KeyboardInterrupt):
                        child['process'].wait(timeout=.1)
                    stop_child(child)
    for key, child in active.items():
        if child.get('terminal_saved'):
            row = store.connection.execute('SELECT result FROM jobs WHERE id=?', (key,)).fetchone()
            result = read_json_text(row['result']) or {}
            result['worker_cleanup'] = cleanup_details(child)
            store.connection.execute('UPDATE jobs SET result=? WHERE id=?', (json.dumps(result), key))
    store.connection.commit()
    return sum(bool(child.get('cleanup_pending')) for child in active.values())


def bootstrap_catalog(root, directory, limits=None):
    limits = limits or {}
    group = ChildGroup(memory_mb=limits.get('memory_mb', 768), workers=1,
                       cpu_percent=limits.get('cpu_percent'))
    try:
        failures = []
        for attempt in range(2):
            target = directory / f'attempt-{attempt + 1}'
            child = start_child(root, {'kind': 'catalog', 'timeout': 15}, target, group)
            try:
                child['process'].wait(timeout=15)
            except subprocess.TimeoutExpired:
                stop_child(child)
                raise RuntimeError('Roster discovery timed out; see ' + str(target)) from None
            child['log'].close()
            result = read_json(target / 'result.json', {})
            if result.get('status') == 'ok':
                result['startup_failures'] = failures
                return result
            failure = {'exit': child['process'].returncode, 'result': result, 'directory': str(target)}
            atomic_json(target / 'failure.json', failure)
            failures.append(failure)
            if result or child['process'].returncode in (0, 1) or attempt:
                raise RuntimeError(f'Roster discovery failed (exit {child["process"].returncode}); see worker.log / stacks.log in ' + str(target))
            print('Roster import process crashed; saved its stack and retrying once in a fresh process.', flush=True)
    finally:
        group.close()


def write_report(run, store, revision):
    from wujiang.tools.ai_stress_repair import effective_coverage
    rows = store.rows(revision)
    revision_row = store.connection.execute('SELECT * FROM revisions WHERE id=?', (revision,)).fetchone()
    catalog = read_json_text(revision_row['catalog']) if revision_row else {}
    hero_names, skill_names = {}, {}
    for row in rows:
        result = read_json_text(row['result']) or {}
        if row['kind'] == 'inventory':
            hero_names[row['hero']] = result.get('name', row['hero'])
            for skill in result.get('skills', []):
                skill_names[row['hero'], skill['code']] = skill.get('name', skill['code'])
    counts = {}
    for row in rows:
        counts[row['status']] = counts.get(row['status'], 0) + 1
    timed, skills, problems, coverage, running, profiles = [], [], [], [], [], []
    for row in rows:
        result = json.loads(row['result']) if row['result'] else {}
        item = {k: row[k] for k in ('id', 'hero', 'skill', 'scenario', 'seed', 'kind', 'status')}
        item.update(hero_name=hero_names.get(row['hero'], row['hero']),
                    skill_name=skill_names.get((row['hero'], row['skill']), row['skill']))
        item.update({k: result.get(k) for k in ('median_ms', 'max_ms', 'cpu_ms', 'candidate_count', 'artifact', 'reason', 'skills', 'stages', 'measured_scope', 'resource_limits', 'cpu_percent_limit', 'diagnostic_instrumented') if k in result})
        if result.get('carried_from'):
            item['carried_from'] = result['carried_from']
        if row['status'] == 'running':
            running.append(item | {'progress': read_json_text(row['progress'])})
        if row['status'] in ('error', 'timeout', 'memory_limit', 'log_limit'):
            problems.append(item | {'error': row['error'], 'progress': read_json_text(row['progress'])})
        if row['kind'] == 'inventory':
            coverage.append(item | {'skills': result.get('skills', []), 'traits': result.get('traits', [])})
        if row['kind'] == 'profile':
            profiles.append(item | {'profile': result.get('profile')})
        if (row['status'] in ('ok', 'blocked') and not result.get('diagnostic_instrumented')
                and isinstance(result.get('median_ms'), (float, int))):
            (skills if row['kind'] == 'skill' else timed if row['kind'] in ('full', 'after_skill') else []).append(item)
    timed.sort(key=lambda r: r['median_ms'], reverse=True)
    skills.sort(key=lambda r: r['median_ms'], reverse=True)
    blocked = [dict(id=r['id'], hero=r['hero'], skill=r['skill'], scenario=r['scenario'],
                    reason=(read_json_text(r['result']) or {}).get('reason', 'unavailable'))
               for r in rows if r['status'] == 'blocked']
    phase_counts = {}
    for item in problems:
        phase = (item.get('progress') or {}).get('phase', 'unknown')
        phase_counts[phase] = phase_counts.get(phase, 0) + 1
    problems.sort(key=lambda r: (r['status'] in ('timeout', 'memory_limit'),
        str((r.get('progress') or {}).get('phase', '')).startswith(('trace.', 'skill.', 'measure'))), reverse=True)
    summary = dict(schema=VERSION, revision=revision, counts=counts, total=len(rows), running=running,
        config=read_json_text(revision_row['config']) if revision_row else {},
        build=catalog.get('build', {}), public_heroes=len(catalog.get('heroes', [])),
        catalog_startup_failures=catalog.get('startup_failures', []),
        slow_full=timed[:30], slow_skills=skills[:50], problems=problems[:100],
        profiles=profiles,
        effective_coverage=effective_coverage(rows),
        problem_count=len(problems), blocked_count=len(blocked),
        problem_counts_by_phase=phase_counts,
        diagnostic_instrumented_jobs=sum(bool((read_json_text(r['result']) or {}).get('diagnostic_instrumented'))
                                         for r in rows),
        files={'database': 'progress.sqlite3', 'coverage': 'coverage.json', 'source': f's/{revision}',
               'resource_logs': 'resource-logs/'},
        limits='Synthetic stress coverage; blocked does not mean cheap. Timing tables exclude freeze-debug instrumented requests, setup, tracing and profiles. Worker/CPU limits are recorded; differently limited runs are not direct speed comparisons.')
    atomic_json(run / 'summary.json', summary)
    atomic_json(run / 'coverage.json', {'inventory': coverage, 'blocked': blocked,
        'effective': summary['effective_coverage'],
        'note': 'All public registered heroes are scheduled automatically. Conditional unexercised skills are gaps, not zero cost.'})
    lines = ['# Full AI pressure audit', '', f'Revision: `{revision}`', f'Jobs: {len(rows)}; states: `{json.dumps(counts)}`', '',
        'Screen timings are unprofiled, measured with concurrent worker contention. Setup/trace/profile time is separate.',
        'Blocked/unexercised skills are coverage gaps, never zero-cost passes. This is not AI correctness or four-board UI acceptance.', '']
    lines += [f"Freeze-debug instrumented jobs (excluded from timing tables): {summary['diagnostic_instrumented_jobs']}.", '']
    effective = summary['effective_coverage']
    lines += [f"Effective full-decision coverage: {effective['full_decision_heroes']}/{effective['inventory_heroes']} heroes; "
              f"nonempty declared skill pipelines: {effective['measured_declared_skills']}/{effective['declared_skills']}.",
              f"Carried prior-source successes (not executed again): {counts.get('carried', 0)}. "
              'Their original source is recorded in coverage.json; current timing tables exclude them.', '']
    for title, values in (('Slow full decisions', timed[:20]), ('Slow isolated skills', skills[:25])):
        lines += ['## ' + title, '', '| Hero | Skill | Scenario | Median ms | Candidates | Scope | Job |', '| --- | --- | --- | ---: | ---: | --- | --- |']
        for r in values:
            lines.append(f"| {r['hero_name']} ({r['hero']}) | {r['skill_name'] or '(whole decision)'} | {r['scenario']} | {r['median_ms']:.2f} | {r.get('candidate_count', '')} | {r.get('measured_scope','')} | `{r['id']}` |")
        lines.append('')
    lines += ['## Interrupted / failed / missing coverage', '',
        f'{len(problems)} failures/timeouts/resource limits; {len(blocked)} blocked skill cases. See summary.json and coverage.json; all rows remain in SQLite.',
        'Rerun the same command to resume pending work. `--report-only` regenerates this report. `--replay JOB_ID` replays one job with a separate profile.', '',
        'Create STOP in this directory to finish active jobs and checkpoint. Ctrl+C immediately checkpoints and stops only this test\'s children.', '']
    lines += ['| Hero | Skill | Scenario | Status | Last phase | Active owner hint | Job |', '| --- | --- | --- | --- | --- | --- | --- |']
    for problem in problems[:25]:
        phase = (problem.get('progress') or {}).get('phase', '')
        active = (problem.get('progress') or {}).get('active_hero', '')
        lines.append(f"| {problem['hero_name']} | {problem['skill_name']} | {problem['scenario']} | {problem['status']} | {phase} | {active} | `{problem['id']}` |")
    lines += ['', '## Isolated follow-up profiles', '',
              f'{len(profiles)} profiling jobs. Their JSON/pstats and source/input snapshots are linked by artifact paths in summary.json.', '']
    temporary = run / 'report.md.tmp'
    temporary.write_text('\n'.join(lines), encoding='utf-8')
    os.replace(temporary, run / 'report.md')
    return summary


def read_json_text(value):
    return json.loads(value) if value else None


def prune_inputs(run, store, revision, keep):
    rows = store.rows(revision)
    ranked = sorted((r for r in rows if r['status'] in ('ok', 'blocked')),
        key=lambda r: (read_json_text(r['result']) or {}).get('median_ms', -1), reverse=True)
    retained = {r['id'] for r in ranked[:keep]}
    for row in rows:
        if row['status'] in ('pending', 'running'):
            spec = read_json_text(row['spec']) or {}
            for name in ('prepared_from_job', 'original_job'):
                if spec.get(name):
                    retained.add(spec[name])
    for row in rows:
        if row['status'] not in ('ok', 'blocked') or row['id'] in retained:
            continue
        result = read_json_text(row['result']) or {}
        directory = run / result.get('artifact', 'missing')
        if not directory.resolve().is_relative_to((run / 'artifacts').resolve()):
            continue
        if row['kind'] == 'profile':
            continue
        for name in ('input.pkl.gz', 'worker.log', 'stacks.log', 'result.json', 'fixture.json'):
            (directory / name).unlink(missing_ok=True)


def execute(run, store, revision, source, config, replay=None):
    from wujiang.tools.ai_stress_resources import ResourceRecorder, minimal_checkpoint
    group = ChildGroup(memory_mb=config['memory_mb'], workers=config['workers'],
                       cpu_percent=config.get('cpu_percent'))
    active = {}
    resources = ResourceRecorder(run, config | {'coordinator_version': COORDINATOR_VERSION}, active)
    deadline = time.monotonic() + config['hours'] * 3600
    completed = 0
    last_report = time.monotonic()
    reason = 'complete'
    if replay:
        original = store.connection.execute('SELECT * FROM jobs WHERE id=? AND revision=?', (replay, revision)).fetchone()
        if original is None:
            raise ValueError('Replay job not found in current revision')
        spec = json.loads(original['spec'])
        key = store.add(revision, 'profile', spec['hero'], spec['scenario'], spec['seed'], spec.get('skill', ''),
                        original_kind=spec.get('original_kind', spec['kind']),
                        original_job=spec.get('original_job', replay), replay_serial=time.time_ns())
        store.connection.commit()
        replay = key
    try:
        if os.name == 'nt' and getattr(group, 'limits_required', False) and not group.handle:
            raise RuntimeError('Cannot configure Windows worker resource limits; no jobs started')
        atomic_json(resources.path.with_suffix('.meta.json'),
            dict(revision=revision, source=str(source), coordinator=COORDINATOR_VERSION,
                 python=sys.version, logical_cpus=os.cpu_count(),
                 debug_bootstrap_sha256=hashlib.sha256(Path(__file__).with_name('ai_stress_debug.py').read_bytes()).hexdigest()
                     if config.get('debug_freeze') else None,
                 config=config, limits=getattr(group, 'limits', None)))
        resources.start()
        resources.mark('run.begin', revision=revision, config=config)
        while True:
            resources.phase = 'dispatch'
            if resources.trip_reason:
                reason = 'resource_pressure'
                break
            stop = time.monotonic() >= deadline or (run / 'STOP').exists()
            if stop:
                reason = 'time_budget' if time.monotonic() >= deadline else 'stop_file'
            limit = 1 if replay or any(c['request']['kind'] == 'profile' for c in active.values()) else config['workers']
            while not stop and len(active) < limit:
                if resources.trip_reason:
                    break
                peek = store.connection.execute("SELECT kind FROM jobs WHERE revision=? AND status='pending' ORDER BY priority,seed,scenario,hero,skill LIMIT 1", (revision,)).fetchone()
                if not replay and peek is not None and peek['kind'] == 'profile' and active:
                    break
                if replay:
                    row = store.connection.execute('SELECT * FROM jobs WHERE id=?', (replay,)).fetchone()
                    if row['status'] != 'pending':
                        break
                    store.connection.execute("UPDATE jobs SET status='running',attempt=attempt+1,started=? WHERE id=?", (time.time(), replay))
                    store.connection.commit()
                    row = dict(store.connection.execute('SELECT * FROM jobs WHERE id=?', (replay,)).fetchone())
                else:
                    row = store.claim(revision)
                if row is None:
                    break
                spec = json.loads(row['spec'])
                resources.mark('worker.start.begin', job=row['id'], hero=spec['hero'], skill=spec.get('skill'))
                request = config | spec | {'job_id': row['id'], 'attempt': row['attempt'], 'timeout': config['job_seconds'], 'source': str(source)}
                if spec['kind'] == 'profile':
                    original = store.connection.execute('SELECT result,spec FROM jobs WHERE id=?', (spec['original_job'],)).fetchone()
                    data = read_json_text(original['result']) or {} if original else {}
                    original_spec = read_json_text(original['spec']) if original else {}
                    for name in ('prime_skill', 'prepared_from_job', 'skill_class'):
                        if name in original_spec:
                            request[name] = original_spec[name]
                    request['original_input_sha256'] = data.get('input_sha256')
                    inherited = bool(data.get('carried_from'))
                    if not inherited:
                        request['original_witness'] = data.get('witness')
                        for name in ('fixture_variant', 'fixture_start_ids'):
                            if data.get(name) is not None:
                                request[name] = data[name]
                    retained = run / data.get('artifact', 'missing') / 'input.pkl.gz'
                    if retained.is_file() and not inherited:
                        request['input_file'] = str(retained)
                if spec.get('prepared_from_job'):
                    original = store.connection.execute('SELECT result FROM jobs WHERE id=?', (spec['prepared_from_job'],)).fetchone()
                    data = (read_json_text(original['result']) or {}) if original else {}
                    retained = run / data.get('artifact', 'missing') / 'input.pkl.gz'
                    request['original_input_sha256'] = data.get('input_sha256')
                    if retained.is_file() and not data.get('carried_from'):
                        request['input_file'] = str(retained)
                directory = run / 'artifacts' / row['id'] / f"attempt-{row['attempt']}"
                active[row['id']] = start_child(source, request, directory, group)
                resources.mark('worker.start.end', job=row['id'], pid=getattr(active[row['id']]['process'], 'pid', None))
                print(f"START {row['id']} {row['hero']} {row['skill'] or row['kind']} {row['scenario']}", flush=True)
                if spec['kind'] == 'profile':
                    break
            for key, child in list(active.items()):
                process, directory = child['process'], child['directory']
                progress_file = directory / 'progress.json'
                try:
                    modified = progress_file.stat().st_mtime_ns
                    if modified != child['progress_mtime']:
                        progress = read_json(progress_file)
                        if progress:
                            child['last_progress'] = progress
                            store.connection.execute('UPDATE jobs SET progress=? WHERE id=?', (json.dumps(progress), key))
                            store.connection.commit(); child['progress_mtime'] = modified
                except OSError:
                    pass
                rss = process_rss(process)
                child['peak_rss'] = max(child['peak_rss'], rss)
                failure = child.get('stop_reason')
                if not failure and getattr(group, 'memory_exceeded', lambda p: False)(process):
                    failure = 'memory_limit'
                elif not failure and time.monotonic() - child['started'] > config['job_seconds']:
                    failure = 'timeout'
                elif not failure and rss > config['memory_mb'] * 1024 * 1024:
                    failure = 'memory_limit'
                elif not failure and any(p.exists() and p.stat().st_size > 2 * 1024 * 1024 for p in (directory / 'worker.log', directory / 'stacks.log')):
                    failure = 'log_limit'
                if not failure and process.poll() is None:
                    continue
                reaped = stop_child(child)
                if not reaped:
                    child['stop_reason'] = failure = failure or 'error'
                    if child.get('terminal_saved'):
                        continue
                status, result, error = child_result(run, child, config, failure)
                store.complete(key, status, result, error)
                resources.mark('worker.result.saved', job=key, status=status, last_progress=child.get('last_progress'))
                if not child.get('terminal_saved'):
                    child['terminal_saved'] = True
                    completed += 1
                if config.get('max_jobs') and completed >= config['max_jobs']:
                    deadline = time.monotonic(); reason = 'job_budget'; stop = True
                if not reaped:
                    print(f"CLEANUP {key}: result saved as {status}; waiting for owned worker exit, slot retained.", flush=True)
                    continue
                if result.get('skills') and status in ('ok', 'blocked') and child['request']['kind'] in ('inventory', 'full'):
                    expand_skills(store, revision, child['request']['hero'], result['skills'],
                                  config['scenarios'], config['seeds'][0])
                    store.connection.commit()
                if result.get('skills') and status in ('ok', 'blocked') and child['request']['kind'] == 'after_skill':
                    inventory = store.connection.execute("SELECT result FROM jobs WHERE revision=? AND hero=? AND kind='inventory' AND status='ok' LIMIT 1",
                                                         (revision, child['request']['hero'])).fetchone()
                    known = {(s['code'], s.get('class')) for s in (read_json_text(inventory['result']) or {}).get('skills', [])} if inventory else set()
                    for skill in result['skills']:
                        if (skill['code'], skill.get('class')) not in known and skill.get('timing') in ('active', 'instant'):
                            store.add(revision, 'skill', child['request']['hero'], child['request']['scenario'],
                                child['request']['seed'], skill['code'], prepared_from_job=key,
                                prime_skill=child['request']['skill'], skill_class=skill.get('class'))
                    store.connection.commit()
                print(f"DONE  {key} {status} {result.get('median_ms', '')}", flush=True)
                del active[key]
            if active and all(child.get('terminal_saved') and child.get('cleanup_pending')
                              and time.monotonic() - child['stop_started'] >= CLEANUP_GRACE_SECONDS
                              for child in active.values()):
                reason = 'cleanup_stalled'
                break  # No free slots: checkpoint instead of growing live workers.
            if time.monotonic() - last_report >= 30 or not active:
                if resources.trip_reason:
                    reason = 'resource_pressure'
                    break
                resources.phase = 'report'
                resources.mark('report.begin')
                write_report(run, store, revision)
                resources.mark('report.end')
                resources.phase = 'prune'
                if not resources.trip_reason:
                    resources.mark('prune.begin')
                    prune_inputs(run, store, revision, config['keep_inputs'])
                    resources.mark('prune.end')
                last_report = time.monotonic()
            if not active:
                pending = store.connection.execute("SELECT count(*) FROM jobs WHERE revision=? AND status='pending'", (revision,)).fetchone()[0]
                if not stop and not replay and not pending and config['profile_top']:
                    schedule_profiles(store, revision, config['profile_top'])
                    pending = store.connection.execute("SELECT count(*) FROM jobs WHERE revision=? AND status='pending'", (revision,)).fetchone()[0]
                if stop or replay or not pending:
                    break
            time.sleep(.2)
    except KeyboardInterrupt:
        reason = 'keyboard_interrupt'
    except Exception:
        reason = 'coordinator_error'
        raise
    finally:
        resources.phase = 'cleanup'
        try:
            resources.mark('cleanup.begin', reason=reason)
            cleanup_pending = shutdown_children(active, store, group)
            resources.mark('cleanup.end', pending=cleanup_pending)
            if not resources.trip_reason:
                resources.phase = 'final_report'
                resources.mark('final_report.begin')
                summary = write_report(run, store, revision)
                resources.mark('final_report.end')
                if not resources.trip_reason:
                    resources.phase = 'prune'
                    resources.mark('prune.begin')
                    prune_inputs(run, store, revision, config['keep_inputs'])
                    resources.mark('prune.end')
            if resources.trip_reason:
                reason = 'resource_pressure'
                summary = minimal_checkpoint(run, store, revision, resources)
                print(f'Resource guard: {resources.trip_reason}; log: {resources.path}', flush=True)
            resources.mark('run.end', reason=reason)
        finally:
            resources.stop()
        report = run / ('resource-stop.json' if resources.trip_reason else 'report.md')
        print(f"Stopped: {reason}; {summary['counts']}; report: {report}", flush=True)
        if cleanup_pending:
            print(f'{cleanup_pending} owned worker exits are still pending; recovery is saved and no replacements were started in their slots.', flush=True)
    if reason == 'keyboard_interrupt':
        return 130
    if reason in ('cleanup_stalled', 'resource_pressure') or (reason == 'complete' and not replay and summary['problem_count']):
        return 2
    return 0


def resume_frozen(run, store, args, provided):
    """Finish the pinned revision even if the live checkout changes overnight."""
    if args.new or args.refresh:
        return None
    metadata = read_json(run / 'run.json', {})
    revision = metadata.get('revision')
    row = store.connection.execute('SELECT * FROM revisions WHERE id=?', (revision,)).fetchone()
    if row is None:
        return None
    saved_config = json.loads(row['config'])
    if getattr(args, 'repair_gaps', False) and not saved_config.get('repair_from'):
        return None  # Explicitly migrate old work to the current repaired tool.
    unfinished = store.connection.execute("SELECT count(*) FROM jobs WHERE revision=? AND status IN ('pending','running')", (revision,)).fetchone()[0]
    if not unfinished and not args.retry_failed and not (getattr(args, 'repair_gaps', False) and saved_config.get('repair_from')):
        return None
    config = json.loads(row['config'])
    requested = {'heroes': args.heroes.split(',') if args.heroes else None,
        'scenarios': args.scenarios.split(','), 'seeds': [int(s) for s in args.seeds.split(',')],
        'units': args.units, 'samples': args.samples, 'workers': args.workers,
        'cpu_percent': getattr(args, 'cpu_percent', None)}
    if any('--' + key.replace('_', '-') in provided and config.get(key) != value for key, value in requested.items()):
        return None  # a different measurement plan gets its own revision
    for key in ('workers', 'hours', 'job_seconds', 'memory_mb', 'keep_inputs', 'profile_top'):
        if '--' + key.replace('_', '-') in provided:
            config[key] = getattr(args, key)
    config['max_jobs'] = args.max_jobs
    config['debug_freeze'] = getattr(args, 'debug_freeze', False)
    source = run / 's' / revision
    manifest = read_json(source / 'stress-source.json', {})
    if not manifest or any(not (source / name).is_file() or hashlib.sha256((source / name).read_bytes()).hexdigest() != value
                           for name, value in manifest['files'].items()):
        raise RuntimeError('Frozen source is missing/modified; preserve it or use --refresh')
    if args.retry_failed:
        store.connection.execute("UPDATE jobs SET status='pending' WHERE revision=? AND status IN ('error','timeout','memory_limit','log_limit')", (revision,))
    for job in store.rows(revision):
        if job['kind'] in ('inventory', 'full') and job['status'] in ('ok', 'blocked'):
            expand_skills(store, revision, job['hero'], (read_json_text(job['result']) or {}).get('skills', []),
                          config['scenarios'], config['seeds'][0])
    store.connection.commit()
    recovered = store.recover(revision)
    atomic_json(run / 'run.json', metadata | {'config': config, 'recovered': recovered})
    if not args.no_latest:
        atomic_json(ROOT / 'reports/full-ai-stress/latest.json', {'run': str(run)})
    print(f'Resuming frozen revision {revision}; recovered {len(recovered)} interrupted jobs. Use --refresh for newer live code.', flush=True)
    for job in recovered[:10]:
        print('RESUME ' + json.dumps(job, ensure_ascii=True), flush=True)
    return execute(run, store, revision, source, config)


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    provided = {item.split('=')[0] for item in arguments if item.startswith('--')}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path)
    parser.add_argument('--new', action='store_true')
    parser.add_argument('--refresh', action='store_true', help='Use current code/roster instead of finishing an unfinished frozen revision')
    parser.add_argument('--report-only', action='store_true')
    parser.add_argument('--replay')
    parser.add_argument('--retry-failed', action='store_true')
    parser.add_argument('--repair-gaps', action='store_true',
        help='Freeze current fixes; carry prior successes and retry only failed/blocked/unfinished jobs')
    parser.add_argument('--heroes', help='Optional comma-separated subset; default all public registered heroes')
    parser.add_argument('--scenarios', default=','.join(SCENARIOS))
    parser.add_argument('--seeds', default='17,53')
    parser.add_argument('--workers', type=int, default=min(4, max(1, (os.cpu_count() or 2) - 1)))
    parser.add_argument('--hours', type=float, default=8)
    parser.add_argument('--job-seconds', type=float, default=45)
    parser.add_argument('--memory-mb', type=int, default=768)
    parser.add_argument('--cpu-percent', type=int, help='Optional hard CPU percentage for the whole worker group (Windows)')
    parser.add_argument('--debug-freeze', action='store_true',
        help='Durable cooperative skill breadcrumbs and CPU process evidence; excluded from clean timing tables')
    parser.add_argument('--samples', type=int, default=3)
    parser.add_argument('--units', type=int, default=32)
    parser.add_argument('--keep-inputs', type=int, default=128)
    parser.add_argument('--profile-top', type=int, default=24)
    parser.add_argument('--max-jobs', type=int, help='Short smoke limit; not a coverage pass')
    parser.add_argument('--no-latest', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(arguments)
    print(f'Coordinator: {COORDINATOR_VERSION}; cleanup=poll; file={Path(__file__).resolve()}', flush=True)
    if (not 1 <= args.workers <= 4 or args.hours <= 0 or args.job_seconds <= 0 or not 1 <= args.samples <= 10
            or not 2 <= args.units <= 64 or args.memory_mb < 128 or args.keep_inputs < 0
            or not 0 <= args.profile_top <= 100 or args.max_jobs is not None and args.max_jobs < 1
            or args.cpu_percent is not None and not 1 <= args.cpu_percent <= 100):
        parser.error('Invalid resource/measurement limits')
    if args.cpu_percent is not None and os.name != 'nt':
        parser.error('--cpu-percent requires Windows Job Object rate control')
    if args.debug_freeze and not hasattr(sys, 'monitoring'):
        parser.error('--debug-freeze requires Python 3.12 or newer')
    scenarios = args.scenarios.split(',')
    if not scenarios or set(scenarios) - set(SCENARIOS):
        parser.error('Unknown scenario')
    try:
        seeds = [int(s) for s in args.seeds.split(',')]
    except ValueError:
        parser.error('--seeds needs comma-separated integers')
    latest = ROOT / 'reports/full-ai-stress/latest.json'
    previous = read_json(latest, {})
    run = args.run or (Path(previous['run']) if previous.get('run') and not args.new else
        ROOT / 'reports/full-ai-stress' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    run = run.resolve(); run.mkdir(parents=True, exist_ok=True)
    with RunLock(run / 'coordinator.lock'):
        print(f'Report directory: {run}', flush=True)
        store = Store(run / 'progress.sqlite3')
        if args.report_only:
            metadata = read_json(run / 'run.json', {})
            if not metadata.get('revision'):
                parser.error('No previous revision in this report')
            write_report(run, store, metadata['revision']); print(run / 'report.md'); return 0
        if args.replay:
            matches = list(store.connection.execute('SELECT * FROM jobs WHERE id LIKE ?', (args.replay + '%',)))
            if len(matches) != 1:
                parser.error('--replay must uniquely match an existing job ID')
            row = matches[0]
            if row['kind'] == 'inventory':
                parser.error('Choose a measured full/skill/after-skill job ID, not an inventory job')
            revision = row['revision']
            saved = store.connection.execute('SELECT * FROM revisions WHERE id=?', (revision,)).fetchone()
            config = json.loads(saved['config'])
            config.update(workers=1, hours=args.hours, job_seconds=args.job_seconds, max_jobs=None)
            config['debug_freeze'] = args.debug_freeze
            if '--cpu-percent' in provided:
                config['cpu_percent'] = args.cpu_percent
            source = run / 's' / revision
            store.recover(revision)
            return execute(run, store, revision, source, config, replay=row['id'])
        resumed = resume_frozen(run, store, args, provided)
        if resumed is not None:
            return resumed
        identity, hashes = source_identity(ROOT)
        previous_metadata = read_json(run / 'run.json', {})
        previous_revision = previous_metadata.get('revision') if args.repair_gaps else None
        previous_row = store.connection.execute('SELECT * FROM revisions WHERE id=?', (previous_revision,)).fetchone()
        if args.repair_gaps and previous_row is None:
            parser.error('--repair-gaps needs an existing report; use --run to select it')
        config = dict(schema=VERSION, heroes=args.heroes.split(',') if args.heroes else None,
            scenarios=scenarios, seeds=seeds, units=args.units, samples=args.samples,
            workers=args.workers, hours=args.hours, job_seconds=args.job_seconds,
            memory_mb=args.memory_mb, keep_inputs=args.keep_inputs, max_jobs=args.max_jobs)
        config['cpu_percent'] = args.cpu_percent
        config['debug_freeze'] = args.debug_freeze
        config['profile_top'] = args.profile_top
        if args.repair_gaps:
            # Preserve the user's original measurement plan. Only operational
            # limits can change for a repair; no silent from-scratch expansion.
            prior_config = json.loads(previous_row['config'])
            for key in ('heroes', 'scenarios', 'seeds', 'units', 'samples'):
                flag = '--' + key.replace('_', '-')
                if flag in provided and config[key] != prior_config.get(key):
                    parser.error('--repair-gaps preserves the original ' + key)
                config[key] = prior_config.get(key)
            config.update(repair_from=previous_revision, fixture_variants=3)
            seeds, scenarios = config['seeds'], config['scenarios']
        stable = {k: config[k] for k in ('schema', 'heroes', 'scenarios', 'seeds', 'units', 'samples', 'workers')}
        if config.get('cpu_percent') is not None:
            stable['cpu_percent'] = config['cpu_percent']
        if args.repair_gaps:
            stable['repair_from'] = previous_revision
        revision = hashlib.sha256((identity + json.dumps(stable, sort_keys=True)).encode()).hexdigest()[:20]
        source = run / 's' / revision
        existing = store.connection.execute('SELECT * FROM revisions WHERE id=?', (revision,)).fetchone()
        if existing is None:
            print('Capturing frozen source/data/native artifacts before roster discovery...', flush=True)
            # Freeze before game imports. Otherwise unrelated active hero edits
            # during catalog imports can race both code and roster discovery.
            for attempt in range(3):
                try:
                    freeze_source(ROOT, source, identity, hashes, native_binaries(ROOT))
                    break
                except RuntimeError:
                    if attempt == 2:
                        raise
                    print('Source changed during capture; retrying a consistent snapshot.', flush=True)
                    identity, hashes = source_identity(ROOT)
                    revision = hashlib.sha256((identity + json.dumps(stable, sort_keys=True)).encode()).hexdigest()[:20]
                    source = run / 's' / revision
            catalog = bootstrap_catalog(source, run / 'catalog' / revision, limits=config)
            if config['heroes'] and set(config['heroes']) - set(catalog['heroes']):
                parser.error('Unknown/unpublished heroes: ' + str(set(config['heroes']) - set(catalog['heroes'])))
            store.connection.execute('INSERT OR IGNORE INTO revisions VALUES(?,?,?)', (revision, json.dumps(config), json.dumps(catalog)))
            store.connection.commit()
        else:
            catalog = json.loads(existing['catalog'])
            saved_hashes = read_json(source / 'stress-source.json', {})
            if not saved_hashes or any(not (source / name).is_file() or hashlib.sha256((source / name).read_bytes()).hexdigest() != value
                                     for name, value in saved_hashes['files'].items()):
                raise RuntimeError('Frozen source is missing/modified; keep it intact or use --new')
        selected = config['heroes'] or catalog['heroes']
        repair_plan = None
        if args.repair_gaps:
            from wujiang.tools.ai_stress_repair import archive_report, seed_repair
            archive_report(run, previous_revision)
            repair_plan = seed_repair(store, previous_revision, revision, config, catalog)
            print(f"Gap-only repair: kept {repair_plan['carried']} prior successes; "
                  f"retrying {repair_plan['retrying']} failed/blocked/unfinished tasks. "
                  'Original rows and source snapshots are preserved.', flush=True)
        else:
            for hero in selected:
                store.add(revision, 'inventory', hero)
                for seed in seeds:
                    for scenario in scenarios:
                        store.add(revision, 'full', hero, scenario, seed)
        for row in store.rows(revision):
            if row['kind'] in ('inventory', 'full') and row['status'] == 'ok':
                expand_skills(store, revision, row['hero'], (read_json_text(row['result']) or {}).get('skills', []), scenarios, seeds[0])
        if args.retry_failed:
            store.connection.execute("UPDATE jobs SET status='pending' WHERE revision=? AND status IN ('error','timeout','memory_limit','log_limit')", (revision,))
        store.connection.commit()
        recovered = store.recover(revision)
        atomic_json(run / 'run.json', dict(revision=revision, source_identity=identity, config=config,
            public_heroes=len(catalog['heroes']), selected_heroes=len(selected), recovered=recovered,
            repair_plan=repair_plan))
        if not args.no_latest:
            atomic_json(latest, {'run': str(run)})
        print(f'Report directory: {run}\nRevision: {revision}; heroes: {len(selected)}; recovered: {len(recovered)}; workers: {args.workers}', flush=True)
        for row in recovered[:10]:
            print('RESUME ' + json.dumps(row, ensure_ascii=True), flush=True)
        return execute(run, store, revision, source, config, replay=args.replay)


if __name__ == '__main__':
    raise SystemExit(main())
