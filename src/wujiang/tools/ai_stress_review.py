"""Read-only, incremental evidence review. Never imports game AI or runs jobs."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import uuid

from wujiang.tools.ai_stress import RunLock, atomic_json

REVIEW_VERSION = 1
TERMINAL = {'ok', 'carried', 'blocked', 'error', 'timeout', 'memory_limit', 'log_limit'}
GROUPS = {
    'component_queries': '组件、属性与资格查询反复执行',
    'empty_hook_dispatch': '无效果投影和空钩子仍有调用成本',
    'spatial_queries': '占格、身体面积和移动合法性查询密集',
    'checkpoint_fallback': '检查点发现与回退路径仍昂贵',
    'exact_key_fallback': '完整图键支持记录（需先确认后端适用性）',
    'geometry_generation': '几何图案或候选派生存在重算线索',
    'scoring_work': '评分内部工作量占追踪边界的大头',
    'impact_gate_work': '有效影响检查成本显著',
    'conditional_gap': '场景条件不足，不能算性能通过',
    'timeout_unresolved': '请求超时但缺少完整成本归因',
    'copied_dependency': '复制技能依赖原生特性或组件',
    'fixture_occupancy': '入场派生单位与场景占格契约冲突',
    'other_error': '其他异常待定位',
}


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True, sort_keys=True).encode()).hexdigest()


def profile_functions(data):
    unique = {}
    profile = data.get('profile') or {}
    for item in profile.get('self_top', []) + profile.get('cumulative_top', []):
        key = (item['file'], item['line'], item['function'])
        unique[key] = item  # Same function in two rankings is one observation.
    return list(unique.values())


def classify(row, data):
    if row['status'] not in TERMINAL:
        return []
    tags = set()
    status = row['status']
    if status == 'blocked':
        tags.add('conditional_gap')
    if status == 'timeout':
        tags.add('timeout_unresolved')
    error = (row.get('error') or '') + '\n' + str(data.get('traceback', '')) + str(data.get('traceback_tail', ''))
    if status == 'error':
        copied = any(token in error.lower() for token in ('mimic', 'copied', 'copy_skill', 'clone_skill'))
        missing = any(token in error for token in ('StopIteration', 'AttributeError', 'KeyError'))
        dependency = any(token in error for token in ('trait', 'component', 'owner'))
        if copied and missing and dependency:
            tags.add('copied_dependency')
        elif 'on_enter_battle' in error and 'add_unit' in error:
            tags.add('fixture_occupancy')
        else:
            tags.add('other_error')
    stats = data.get('prediction_statistics') or {}
    if max(stats.get('direct_numeric_queries', 0), stats.get('direct_component_snapshots', 0)) >= 100:
        tags.add('component_queries')
    if sum(v for k, v in stats.items() if k.startswith('direct_empty_') and type(v) in (int, float)) >= 100:
        tags.add('empty_hook_dispatch')
    if stats.get('direct_placement_cells', 0) >= 1000:
        tags.add('spatial_queries')
    if max(stats.get('direct_checkpoint_fallbacks', 0), stats.get('direct_checkpoint_discovery_scans', 0)) >= 10:
        tags.add('checkpoint_fallback')
    if any(k.startswith('graph_key_opaque_fallback:') and v for k, v in stats.items()):
        tags.add('exact_key_fallback')
    stages = Counter()
    for item in data.get('stages', []):
        stages[item['phase']] += max(0, item['exclusive_boundary_ms'])
    total = sum(stages.values())
    if total >= 100:
        if stages['score'] >= total * .5:
            tags.add('scoring_work')
        if stages['enemy_impact_gate'] >= total * .15:
            tags.add('impact_gate_work')
    for function in profile_functions(data):
        name, calls = function['function'], function['calls']
        if name in {'iter_components', 'innate_traits_suppressed'} and calls >= 1000:
            tags.add('component_queries')
        if name in {'units_at', 'unit_occupies', 'can_place_unit', 'footprint_cells_at'} and calls >= 1000:
            tags.add('spatial_queries')
        if ('patterns' in name or name == 'dedupe_positions') and calls >= 50:
            tags.add('geometry_generation')
    return sorted(tags)


def source_context(revision, data, configurations):
    source = (data.get('carried_from') or {}).get('revision', revision)
    config = configurations.get(source, {})
    context = dict(source_revision=source,
        workers=data.get('concurrent_workers', config.get('workers')),
        cpu_percent=data.get('cpu_percent_limit', config.get('cpu_percent')),
        diagnostic=bool(data.get('diagnostic_instrumented')))
    return context


def change_kind(previous, current):
    if previous is None:
        return 'new_task'
    if previous['fingerprint'] == current['fingerprint']:
        if previous.get('groups') != current.get('groups'):
            return 'classification_updated'
        return 'unchanged'
    if previous['status'] not in TERMINAL and current['status'] in TERMINAL:
        return 'new_result'
    if previous['status'] in TERMINAL and current['status'] not in TERMINAL:
        return 'requeued'
    return 'updated_observation'


def review(run, output=None):
    run = Path(run).resolve()
    output = Path(output).resolve() if output else run / 'mechanism-review'
    output.mkdir(parents=True, exist_ok=True)
    with RunLock(output / 'review.lock'):
        return _review(run, output)


def _review(run, output):
    now = datetime.now(timezone.utc).isoformat()
    before = (run / 'run.json').read_bytes()
    revision = json.loads(before)['revision']
    latest_file = output / 'latest.json'
    previous_manifest = json.loads(latest_file.read_text()) if latest_file.exists() else {}
    previous = {}
    if previous_manifest:
        ledger = output / previous_manifest['wave'] / 'ledger.jsonl'
        raw_ledger = ledger.read_bytes()
        if hashlib.sha256(raw_ledger).hexdigest() != previous_manifest['ledger_sha256']:
            raise RuntimeError('Previous completed ledger checksum mismatch; refusing partial merge')
        for line in raw_ledger.decode('utf-8').splitlines():
            item = json.loads(line)
            previous[item['logical_key']] = item
    index = previous_manifest.get('wave_number', 0) + 1
    wave_name = f'wave-{index:04d}-{uuid.uuid4().hex[:8]}'
    wave = output / wave_name
    wave.mkdir()
    progress_path = output / 'progress.json'
    atomic_json(progress_path, dict(state='scanning', wave=wave_name, revision=revision,
                                  started_utc=now, previous_complete_wave=previous_manifest.get('wave')))
    c = sqlite3.connect((run / 'progress.sqlite3').as_uri() + '?mode=ro', uri=True)
    c.row_factory = sqlite3.Row
    c.execute('BEGIN')  # Stable read snapshot even if the user starts a run.
    configurations = {r['id']: json.loads(r['config']) for r in c.execute('SELECT id,config FROM revisions')}
    try:
        lineage = dict(c.execute('SELECT id,previous_id FROM job_origins'))
    except sqlite3.OperationalError:
        lineage = {}
    def root(key):
        seen = set()
        while key in lineage:
            if key in seen:
                raise ValueError('Cyclic job provenance; refusing ambiguous merge')
            seen.add(key)
            key = lineage[key]
        return key
    names, skills, declared = {}, {}, set()
    skill_rows = defaultdict(lambda: dict(statuses=Counter(), scenarios=defaultdict(Counter),
                                          groups=set(), jobs=0, measured=0, last_job=''))
    inventory = c.execute('SELECT hero,result FROM jobs WHERE revision=? AND kind=? AND status IN (?,?)',
                          (revision, 'inventory', 'ok', 'carried'))
    for row in inventory:
        data = json.loads(row['result'] or '{}')
        names[row['hero']] = data.get('name', row['hero'])
        for item in data.get('skills', []):
            key = row['hero'], item['code']
            declared.add(key)
            skills[key] = item.get('name', item['code'])
            skill_rows[key]  # Include inventory-only/unmeasured entries.
    categories = {k: dict(jobs=0, heroes=set(), skills=set(), evidence=[], logical_requests=set()) for k in GROUPS}
    counts, delta, contexts, scenarios, counters, counter_jobs, phases = Counter(), Counter(), {}, {}, Counter(), Counter(), Counter()
    profile_evidence, state_keys, logical_keys = [], [], set()
    measured_skills, full_heroes, stage_jobs = set(), set(), 0
    executable_cursor, ordinal = None, 0
    ledger_path = wave / 'ledger.jsonl'
    try:
        with ledger_path.open('w', encoding='utf-8', newline='\n') as ledger:
            rows = c.execute('SELECT * FROM jobs WHERE revision=? ORDER BY hero,skill,kind,scenario,seed,id', (revision,))
            for raw in rows:
                row = dict(raw)
                data, spec = json.loads(row['result'] or '{}'), json.loads(row['spec'])
                normalized = dict(spec)
                for key in ('original_job', 'prepared_from_job'):
                    if key in normalized:
                        normalized[key] = root(normalized[key])
                # Provenance, not merely equal payloads, establishes identity.
                # Separate replays/profile measurements remain separate rows.
                logical_key = digest([root(row['id']), normalized])
                if logical_key in logical_keys:
                    raise ValueError('Duplicate logical jobs; refusing silent overwrite')
                logical_keys.add(logical_key)
                terminal = row['status'] in TERMINAL
                tags = classify(row, data)
                context = source_context(revision, data, configurations)
                item = dict(job=row['id'], revision=revision, logical_key=logical_key,
                    hero=row['hero'], skill=row['skill'], kind=row['kind'], scenario=row['scenario'], seed=row['seed'],
                    status=row['status'], attempt=row['attempt'], context=context, groups=tags,
                    review_state='evidence_classified' if terminal else 'awaiting_result',
                    artifact=data.get('artifact'), source_job=(data.get('carried_from') or {}).get('job', row['id']),
                    fingerprint=digest([revision, row['status'], row['attempt'], row['result'], row['error'], row['progress']]))
                delta[change_kind(previous.get(logical_key), item)] += 1
                counts[row['status']] += 1
                ordinal += 1
                ledger.write(json.dumps(item, ensure_ascii=True, separators=(',', ':')) + '\n')
                state_keys.append((row['id'], item['fingerprint']))
                if row['started'] and (executable_cursor is None or row['started'] > executable_cursor['started']):
                    executable_cursor = {k: row[k] for k in ('id', 'hero', 'skill', 'scenario', 'kind', 'status', 'started')}
                    executable_cursor['progress'] = json.loads(row['progress'] or '{}')
                if ordinal % 512 == 0:
                    ledger.flush()
                    os.fsync(ledger.fileno())
                    atomic_json(progress_path, dict(state='scanning', wave=wave_name, revision=revision,
                        scanned=ordinal, last_job=row['id'], hero=row['hero'], skill=row['skill']))
                key = row['hero'], row['skill']
                if row['skill'] and row['kind'] in {'skill', 'after_skill'}:
                    target = skill_rows[key]
                    target['jobs'] += 1
                    target['statuses'][row['status']] += 1
                    target['scenarios'][row['scenario']][row['status']] += 1
                    target['groups'].update(tags)
                    if terminal:
                        target['last_job'] = row['id']
                    measured = (row['kind'] == 'skill' and row['status'] in {'ok', 'carried'}
                                and data.get('candidate_count', 0) > 0
                                and data.get('measured_scope') == 'full_candidate_pipeline')
                    target['measured'] += int(measured)
                    if measured:
                        measured_skills.add(key)
                if row['kind'] == 'full' and row['status'] in {'ok', 'carried'}:
                    full_heroes.add(row['hero'])
                for tag in tags:
                    group = categories[tag]
                    group['jobs'] += 1
                    group['logical_requests'].add(root(spec.get('original_job', row['id'])))
                    group['heroes'].add(row['hero'])
                    if row['skill']:
                        group['skills'].add(key)
                    if len(group['evidence']) < 10:
                        group['evidence'].append(item['job'])
                if row['kind'] == 'profile' and terminal and data.get('profile'):
                    profile_evidence.append(dict(job=row['id'], context=context, artifact=data.get('artifact'),
                        source_job=item['source_job'], functions=profile_functions(data)))
                # Profiles duplicate input observations; queued/retrying old data
                # are not new measurement evidence. Debug traces are separate.
                if not terminal or row['kind'] in {'inventory', 'profile'}:
                    continue
                context_id = digest(context)[:16]
                group = contexts.setdefault(context_id, dict(context=context, jobs=0, timed=0, max_ms=None))
                group['jobs'] += 1
                scope = data.get('measured_scope')
                clean = (row['status'] in {'ok', 'carried'} and not context['diagnostic']
                         and scope == 'full_candidate_pipeline' and data.get('candidate_count', 0) > 0)
                if clean and isinstance(data.get('median_ms'), (float, int)):
                    group['timed'] += 1
                    group['max_ms'] = max(group['max_ms'] or 0, data['median_ms'])
                scenario = scenarios.setdefault(row['scenario'], dict(jobs=0, statuses=Counter(), clean_measured=0))
                scenario['jobs'] += 1
                scenario['statuses'][row['status']] += 1
                scenario['clean_measured'] += int(clean)
                if context['diagnostic']:
                    continue
                for name, value in (data.get('prediction_statistics') or {}).items():
                    if type(value) in (int, float):
                        counters[name] += value
                        counter_jobs[name] += bool(value)
                if data.get('stages'):
                    stage_jobs += 1
                for stage in data.get('stages', []):
                    phases[stage['phase']] += max(0, stage['exclusive_boundary_ms'])
            ledger.flush()
            os.fsync(ledger.fileno())
        if (run / 'run.json').read_bytes() != before:
            raise RuntimeError('Run metadata changed during review; no completed wave published')
    finally:
        c.close()
    for group in categories.values():
        group['hero_count'], group['skill_count'] = len(group.pop('heroes')), len(group.pop('skills'))
        group['logical_request_count'] = len(group.pop('logical_requests'))
    csv_path = wave / 'skill-progress.csv'
    with csv_path.open('w', encoding='utf-8-sig', newline='') as stream:
        fields = ['hero', 'hero_name', 'skill', 'skill_name', 'declared', 'tasks', 'classified_terminal',
                  'measured_pipeline', 'pending', 'running', 'blocked', 'error', 'timeout',
                  'groups', 'last_classified_job', 'scenario_progress']
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for key, value in sorted(skill_rows.items()):
            statuses = value['statuses']
            writer.writerow(dict(hero=key[0], hero_name=names.get(key[0], key[0]), skill=key[1],
                skill_name=skills.get(key, key[1]), declared=key in declared, tasks=value['jobs'],
                classified_terminal=sum(v for s,v in statuses.items() if s in TERMINAL),
                measured_pipeline=value['measured'], pending=statuses['pending'], running=statuses['running'],
                blocked=statuses['blocked'], error=statuses['error'], timeout=statuses['timeout'],
                groups='|'.join(sorted(value['groups'])), last_classified_job=value['last_job'],
                scenario_progress=json.dumps(value['scenarios'], ensure_ascii=True, sort_keys=True)))
        stream.flush()
        os.fsync(stream.fileno())
    summary = dict(review_version=REVIEW_VERSION, wave=wave_name, wave_number=index, revision=revision,
        snapshot_started_utc=now, state='complete', original_db_readonly=True, total=ordinal,
        counts=dict(counts), delta=dict(delta), previous_wave=previous_manifest.get('wave'),
        removed_logical_tasks=len(set(previous) - logical_keys), state_digest=digest(state_keys),
        evidence_classified=sum(v for k,v in counts.items() if k in TERMINAL), awaiting_result=counts['pending']+counts['running'],
        declared_skills=len(declared), declared_skills_measured=len(declared & measured_skills),
        all_skill_entries=len(skill_rows),
        declared_entries_with_terminal_evidence=sum(bool(v['last_job']) for k,v in skill_rows.items() if k in declared),
        full_decision_heroes=len(full_heroes), inventory_heroes=len(names),
        skill_entries_with_any_terminal_evidence=sum(bool(v['last_job']) for v in skill_rows.values()),
        last_skill_in_inventory_order=list(sorted(skill_rows)[-1]) if skill_rows else None,
        execution_cursor=executable_cursor, categories=categories, contexts=contexts, scenarios=scenarios,
        counters={k:dict(total=v, requests=counter_jobs[k]) for k,v in counters.items()},
        stages=dict(phases), stage_requests=stage_jobs, profiles=profile_evidence,
        limitations=['Classification is evidence triage, not manual review of every skill implementation.',
            'Thresholds flag repeated work; counters alone do not prove avoidable work or CPU attribution.',
            'No speed comparisons across source, worker/CPU limits, debug modes or instrumentation.',
            'Boundary exclusive times cover selected boundaries only; profiles are supplementary older-source references.',
            'Conditions, timeouts and system freezes are not zero-cost successes.'])
    if previous_manifest:
        old = json.loads((output / previous_manifest['wave'] / 'summary.json').read_text(encoding='utf-8'))
        summary['coverage_delta'] = {k: summary[k] - old[k] for k in
            ('declared_skills', 'declared_skills_measured', 'full_decision_heroes', 'evidence_classified')}
    else:
        summary['coverage_delta'] = None
    atomic_json(wave / 'summary.json', summary)
    lines = ['# 完整AI共性问题：证据归类', '', f'波次{index}；冻结版本`{revision}`；快照UTC {now}。', '',
        f"任务{ordinal}；已归类终态{summary['evidence_classified']}；待结果{summary['awaiting_result']}。",
        '这是已有数据的机制归类，不等于逐技能源码已经人工审完。', '',
        '| 共性问题线索 | 请求记录 | 涉及入口武将 | 独立技能条目 |', '| --- | ---: | ---: | ---: |']
    for tag, title in GROUPS.items():
        g = categories[tag]
        lines.append(f"| {title} | {g['jobs']} | {g['hero_count']} | {g['skill_count']} |")
    lines += ['', '同一请求可以属于多类，计数不能相加。完整计数/上下文/证据编号在summary.json，逐技能进度在skill-progress.csv。',
        '执行队列断点与分析断点不同：本次已扫描当前快照所有记录，pending/running只登记为待结果，不声称已测。',
        f"增量：`{json.dumps(summary['delta'], ensure_ascii=False)}`。", '',
        '诊断耗时不进入正常测量；旧来源/profile仅作补充证据，不作当前服务器速度结论。']
    with (wave / 'report.md').open('w', encoding='utf-8') as stream:
        stream.write('\n'.join(lines) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    # Publish pointer last: interrupted waves cannot become the merge baseline.
    atomic_json(latest_file, dict(wave=wave_name, wave_number=index, revision=revision,
        state_digest=summary['state_digest'], ledger_sha256=hashlib.sha256(ledger_path.read_bytes()).hexdigest(),
        completed_utc=datetime.now(timezone.utc).isoformat()))
    atomic_json(progress_path, dict(state='complete', wave=wave_name, revision=revision, scanned=ordinal,
        last_skill_in_inventory_order=summary['last_skill_in_inventory_order'], execution_cursor=executable_cursor,
        awaiting_result=summary['awaiting_result'], files=['ledger.jsonl', 'skill-progress.csv', 'summary.json', 'report.md']))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    result = review(args.run, args.output)
    print(json.dumps({k: result[k] for k in ('wave', 'revision', 'total', 'evidence_classified', 'awaiting_result', 'delta')}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
