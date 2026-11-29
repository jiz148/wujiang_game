"""Low-cost, persistent resource evidence for the coordinator (no game imports)."""
import ctypes
from datetime import datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import threading
import time
from types import SimpleNamespace

MIB = 1024 * 1024


@lru_cache(maxsize=1)
def _windows():
    from ctypes import wintypes as w
    class Memory(ctypes.Structure):
        _fields_ = [('cb', w.DWORD), ('faults', w.DWORD)] + [
            (name, ctypes.c_size_t) for name in
            ('peak_rss', 'rss', 'peak_paged', 'paged', 'peak_nonpaged', 'nonpaged',
             'pagefile', 'peak_commit', 'private')]
    class Performance(ctypes.Structure):
        _fields_ = [('cb', w.DWORD)] + [(name, ctypes.c_size_t) for name in
            ('commit', 'commit_limit', 'commit_peak', 'physical', 'available',
             'cache', 'kernel', 'paged', 'nonpaged', 'page_size')] + [
            ('handles', w.DWORD), ('processes', w.DWORD), ('threads', w.DWORD)]
    class IO(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in
                    ('read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes')]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    psapi = ctypes.WinDLL('psapi', use_last_error=True)
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.GetProcessIoCounters.argtypes = [w.HANDLE, ctypes.POINTER(IO)]
    kernel.GetProcessIoCounters.restype = w.BOOL
    kernel.GetSystemTimes.argtypes = [ctypes.POINTER(w.FILETIME)] * 3
    kernel.GetSystemTimes.restype = w.BOOL
    kernel.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
    kernel.GetProcessTimes.restype = w.BOOL
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = w.BOOL
    psapi.EnumProcesses.argtypes = [ctypes.POINTER(w.DWORD), w.DWORD, ctypes.POINTER(w.DWORD)]
    psapi.EnumProcesses.restype = w.BOOL
    psapi.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.POINTER(Memory), w.DWORD]
    psapi.GetProcessMemoryInfo.restype = w.BOOL
    psapi.GetPerformanceInfo.argtypes = [ctypes.POINTER(Performance), w.DWORD]
    psapi.GetPerformanceInfo.restype = w.BOOL
    return SimpleNamespace(kernel=kernel, psapi=psapi, Memory=Memory,
                           Performance=Performance, IO=IO, FILETIME=w.FILETIME)


def process_memory(process=None):
    if os.name != 'nt':
        return {}
    api = _windows()
    handle = api.kernel.GetCurrentProcess() if process is None else getattr(process, '_handle', None)
    if handle is None:
        return {}  # Test doubles have no native handle.
    value = api.Memory(); value.cb = ctypes.sizeof(value)
    if not api.psapi.GetProcessMemoryInfo(int(handle), ctypes.byref(value), value.cb):
        if process is None:
            raise ctypes.WinError(ctypes.get_last_error())
        return {}  # An exited owned worker may already be unqueryable.
    return dict(rss_bytes=value.rss, private_bytes=value.private,
                peak_rss_bytes=value.peak_rss, peak_private_bytes=value.peak_commit,
                **process_cpu(int(handle)))


def process_cpu(handle):
    api = _windows()
    counters = [api.FILETIME() for _ in range(4)]
    if not api.kernel.GetProcessTimes(handle, *(ctypes.byref(v) for v in counters)):
        return {}
    ticks = [(v.dwHighDateTime << 32) | v.dwLowDateTime for v in counters]
    return dict(created_ticks=ticks[0], kernel_seconds=ticks[2] / 1e7,
                user_seconds=ticks[3] / 1e7, cpu_seconds=(ticks[2] + ticks[3]) / 1e7)


def process_inventory():
    """Read-only CPU counters/names. No command lines, stacks, or control."""
    if os.name != 'nt':
        return []
    from ctypes import wintypes as w
    api = _windows()
    parents = process_parents()
    pids, used = (w.DWORD * 8192)(), w.DWORD()
    if not api.psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(used)):
        raise ctypes.WinError(ctypes.get_last_error())
    if used.value >= ctypes.sizeof(pids):
        raise OSError('Process inventory buffer full')
    rows = []
    for pid in pids[:used.value // ctypes.sizeof(w.DWORD)]:
        handle = api.kernel.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not handle:
            continue  # Protected or already exited system processes are expected.
        try:
            row = process_cpu(handle)
            if not row:
                continue
            name, length = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
            if api.kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(length)):
                row['name'] = name.value.replace('\\', '/').rsplit('/', 1)[-1]
            row['pid'] = pid
            info = parents.get(pid, {})
            row.setdefault('name', info.get('name', ''))
            row['parent_pid'] = info.get('parent_pid')
            row['parent_name'] = parents.get(info.get('parent_pid'), {}).get('name')
            rows.append(row)
        finally:
            api.kernel.CloseHandle(handle)
    return rows


def process_parents():
    """Read process names/parents only; no module, memory or thread snapshot."""
    if os.name != 'nt':
        return {}
    from ctypes import wintypes as w
    api = _windows().kernel
    class Entry(ctypes.Structure):
        _fields_ = [('size', w.DWORD), ('usage', w.DWORD), ('pid', w.DWORD),
                    ('heap', ctypes.c_size_t), ('module', w.DWORD), ('threads', w.DWORD),
                    ('parent', w.DWORD), ('priority', w.LONG), ('flags', w.DWORD), ('name', w.WCHAR * 260)]
    api.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    api.CreateToolhelp32Snapshot.restype = w.HANDLE
    for name in ('Process32FirstW', 'Process32NextW'):
        function = getattr(api, name)
        function.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
        function.restype = w.BOOL
    handle = api.CreateToolhelp32Snapshot(2, 0)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry = Entry(); entry.size = ctypes.sizeof(entry)
        more = api.Process32FirstW(handle, ctypes.byref(entry))
        rows = {}
        while more:
            rows[entry.pid] = dict(name=entry.name, parent_pid=entry.parent)
            more = api.Process32NextW(handle, ctypes.byref(entry))
        if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise ctypes.WinError(ctypes.get_last_error())
        return rows
    finally:
        api.CloseHandle(handle)


def top_cpu_processes(previous, current, elapsed, cores, since_ticks=None):
    old = {(r['pid'], r['created_ticks']): r for r in previous}
    result = []
    for row in current:
        before = old.get((row['pid'], row['created_ticks']))
        born = before is None and since_ticks is not None and row['created_ticks'] >= since_ticks
        if (before is not None or born) and elapsed > 0:
            delta = max(0, row['cpu_seconds'] - (before['cpu_seconds'] if before else 0))
            result.append(dict(row, cpu_percent=round(100 * delta / elapsed / cores, 2)))
    return sorted(result, key=lambda r: r['cpu_percent'], reverse=True)[:8]


def cpu_usage(previous, current):
    if not previous or not current:
        return {}
    idle, kernel, user = (b - a for a, b in zip(previous, current))
    total = kernel + user
    if total <= 0 or min(idle, kernel, user) < 0:
        return {}
    return dict(cpu_percent=round(100 * max(0, total - idle) / total, 2),
                kernel_busy_percent=round(100 * max(0, kernel - idle) / total, 2),
                user_percent=round(100 * user / total, 2))


def system_resources():
    if os.name != 'nt':
        return {'available': False}
    api = _windows()
    value = api.Performance(); value.cb = ctypes.sizeof(value)
    if not api.psapi.GetPerformanceInfo(ctypes.byref(value), value.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    page = value.page_size
    result = dict(available=True, physical_bytes=value.physical * page,
        physical_available_bytes=value.available * page, commit_bytes=value.commit * page,
        commit_limit_bytes=value.commit_limit * page, commit_peak_bytes=value.commit_peak * page,
        kernel_paged_bytes=value.paged * page, kernel_nonpaged_bytes=value.nonpaged * page,
        process_count=value.processes, thread_count=value.threads, handle_count=value.handles)
    counters = [api.FILETIME() for _ in range(3)]
    if api.kernel.GetSystemTimes(*(ctypes.byref(v) for v in counters)):
        result['_cpu_ticks'] = [(v.dwHighDateTime << 32) | v.dwLowDateTime for v in counters]
    return result


def coordinator_io():
    if os.name != 'nt':
        return {}
    api = _windows(); value = api.IO()
    if not api.kernel.GetProcessIoCounters(api.kernel.GetCurrentProcess(), ctypes.byref(value)):
        return {}
    return {name: getattr(value, name) for name in ('read_ops', 'write_ops', 'read_bytes', 'write_bytes')}


def pressure_reason(snapshot, config):
    if snapshot.get('error'):
        return 'resource_probe_failed'
    system = snapshot.get('system') or {}
    if system.get('available'):
        if any(system.get(key) is None for key in
               ('physical_available_bytes', 'commit_bytes', 'commit_limit_bytes')):
            return 'resource_probe_failed'
        if system['physical_available_bytes'] < config.get('min_available_mb', 2048) * MIB:
            return 'physical_memory_low'
        limit = system.get('commit_limit_bytes', 0)
        if limit and system['commit_bytes'] >= limit * .90:
            return 'system_commit_high'
    if snapshot.get('coordinator', {}).get('private_bytes', 0) >= config.get('coordinator_memory_mb', 1024) * MIB:
        return 'coordinator_memory_high'
    return None


class ResourceRecorder:
    """No stack walking, GPU polling, SQLite access, or foreign-process control."""
    def __init__(self, run, config, active, interval=1.0, max_bytes=4 * MIB):
        self.config, self.active = config, active
        root = Path(run) / 'resource-logs'
        root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        self.path = root / f'{stamp}-{os.getpid()}.jsonl'
        self.interval, self.max_bytes = interval, max_bytes
        self.phase, self.trip_reason, self.last_snapshot = 'startup', None, None
        self.stopped, self.thread = threading.Event(), None
        self.previous_cpu = None
        self.operation, self.operation_started = 'startup', time.monotonic()
        self.previous_processes, self.inventory_time = [], None
        self.inventory_ticks, self.inventory_wall_ticks = None, None
        from wujiang.tools.ai_stress_debug import DurableJournal
        self.journal = DurableJournal(self.path.with_suffix('.events.jsonl'), max_bytes=1024 * 1024)

    def mark(self, operation, **details):
        self.operation, self.operation_started = operation, time.monotonic()
        if self.config.get('debug_freeze'):
            try:
                self.journal.write(operation, **details)
            except OSError:
                self.trip_reason = self.trip_reason or 'resource_log_failed'

    def sample(self):
        snapshot = dict(time_utc=datetime.now(timezone.utc).isoformat(),
                        monotonic=time.monotonic(), phase=self.phase, version=self.config.get('coordinator_version'), coordinator=process_memory(),
                        coordinator_io=coordinator_io(), system=system_resources(), workers=[])
        snapshot.update(operation=self.operation,
                        operation_age_seconds=round(time.monotonic() - self.operation_started, 3))
        ticks = snapshot['system'].pop('_cpu_ticks', None)
        snapshot['system'].update(cpu_usage(self.previous_cpu, ticks))
        if ticks:
            self.previous_cpu = ticks
        for key, child in tuple(self.active.items()):
            memory = process_memory(child['process'])
            snapshot['workers'].append(dict(job=key, pid=getattr(child['process'], 'pid', None),
                hero=child['request'].get('hero'), skill=child['request'].get('skill'),
                kind=child['request'].get('kind'), elapsed_seconds=round(time.monotonic() - child['started'], 3),
                progress=child.get('last_progress'),
                **memory))
        now = time.monotonic()
        inventory_interval = 1 if snapshot['system'].get('cpu_percent', 0) >= 40 else 5
        if self.config.get('debug_freeze') and (self.inventory_time is None or now - self.inventory_time >= inventory_interval):
            try:
                inventory_wall_ticks = int((time.time() + 11644473600) * 1e7)
                current = process_inventory()
                if self.inventory_time is not None:
                    snapshot['process_cpu_window_seconds'] = round(now - self.inventory_time, 3)
                    snapshot['process_window_system_cpu'] = cpu_usage(self.inventory_ticks, ticks)
                    snapshot['top_cpu_processes'] = top_cpu_processes(self.previous_processes, current,
                        now - self.inventory_time, max(1, os.cpu_count() or 1), self.inventory_wall_ticks)
                    known = {(r['pid'], r['created_ticks']) for r in self.previous_processes}
                    snapshot['new_processes'] = [r for r in current
                        if (r['pid'], r['created_ticks']) not in known][:20]
                self.previous_processes, self.inventory_time = current, now
                self.inventory_ticks = ticks
                self.inventory_wall_ticks = inventory_wall_ticks
            except OSError as exc:
                snapshot['process_inventory_error'] = str(exc)
        return snapshot

    def record(self):
        try:
            snapshot = self.sample()
        except Exception as exc:
            snapshot = dict(time_utc=datetime.now(timezone.utc).isoformat(), phase=self.phase,
                            error=type(exc).__name__ + ': ' + str(exc))
        reason = pressure_reason(snapshot, self.config)
        if reason and self.trip_reason is None:
            self.trip_reason = reason
        snapshot['guard_reason'] = self.trip_reason
        self.last_snapshot = snapshot
        try:
            if self.path.exists() and self.path.stat().st_size >= self.max_bytes:
                self.path.replace(self.path.with_suffix('.previous.jsonl'))
            with self.path.open('a', encoding='utf-8', newline='\n') as stream:
                stream.write(json.dumps(snapshot, ensure_ascii=True, separators=(',', ':')) + '\n')
                stream.flush(); os.fsync(stream.fileno())
        except OSError as exc:
            self.trip_reason = self.trip_reason or 'resource_log_failed'
            snapshot['log_error'] = str(exc)

    def _run(self):
        while not self.stopped.wait(self.interval):
            self.record()

    def start(self):
        self.record()
        if not self.trip_reason:
            self.thread = threading.Thread(target=self._run, name='ai-resource-recorder', daemon=True)
            self.thread.start()

    def stop(self):
        self.stopped.set()
        if self.thread:
            self.thread.join(timeout=.5)


def minimal_checkpoint(run, store, revision, recorder):
    # Avoid another full report allocation while already under memory pressure.
    counts = dict(store.connection.execute('SELECT status,count(*) FROM jobs WHERE revision=? GROUP BY status', (revision,)))
    summary = dict(revision=revision, counts=counts, stop_reason='resource_pressure',
                   resource_reason=recorder.trip_reason, last_snapshot=recorder.last_snapshot,
                   resource_log=str(recorder.path), problem_count=sum(counts.get(s, 0) for s in
                   ('error', 'timeout', 'memory_limit', 'log_limit')))
    from wujiang.tools.ai_stress import atomic_json
    atomic_json(Path(run) / 'resource-stop.json', summary)
    return summary
