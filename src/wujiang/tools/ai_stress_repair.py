"""Append a gap-only revision; never reset the original jobs or rewrite inputs."""
import json
import os
from pathlib import Path


def seed_repair(store, previous, revision, config, catalog):
    store.connection.execute('''CREATE TABLE IF NOT EXISTS job_origins(
        id TEXT PRIMARY KEY, previous_id TEXT NOT NULL,
        previous_revision TEXT NOT NULL, previous_status TEXT NOT NULL)''')
    remaining = store.rows(previous)
    old_ids, mapped, carried, pending = {r['id'] for r in remaining}, {}, 0, 0
    while remaining:
        deferred = []
        for row in remaining:
            spec = json.loads(row['spec'])
            dependencies = ('original_job', 'prepared_from_job')
            if any(spec.get(k) in old_ids and spec[k] not in mapped for k in dependencies):
                deferred.append(row)
                continue
            for key in dependencies:
                if spec.get(key) in mapped:
                    spec[key] = mapped[spec[key]]
            key = store.add(revision, **spec)
            mapped[row['id']] = key
            store.connection.execute('INSERT OR IGNORE INTO job_origins VALUES(?,?,?,?)',
                (key, row['id'], previous, row['status']))
            if row['status'] in ('ok', 'carried'):
                result = json.loads(row['result'] or '{}')
                result.setdefault('carried_from', dict(job=row['id'], revision=previous))
                store.connection.execute("UPDATE jobs SET status='carried',result=? WHERE id=? AND status='pending' AND attempt=0",
                    (json.dumps(result, ensure_ascii=True), key))
                carried += 1
            else:
                pending += 1
        if len(deferred) == len(remaining):
            raise ValueError('Cyclic repair dependencies; original revision was not changed')
        remaining = deferred
    # Existing successful logical jobs have identical specs and remain carried
    # if later dynamic discovery inserts them again through Store.add.
    selected = config.get('heroes') or catalog['heroes']
    for hero in selected:
        store.add(revision, 'inventory', hero)
        for seed in config['seeds']:
            for scenario in config['scenarios']:
                store.add(revision, 'full', hero, scenario, seed)
    # Do not create every hero/skill task here: inventoried original tasks were
    # already copied. Newly discovered heroes/skills expand through normal work.
    store.connection.commit()
    return dict(previous_revision=previous, carried=carried, retrying=pending,
                note='Carried measurements retain their original source; only pending jobs execute.')


def archive_report(run, revision):
    target = Path(run) / 'revision-reports' / revision
    target.mkdir(parents=True, exist_ok=True)
    for name in ('report.md', 'summary.json', 'coverage.json', 'run.json'):
        source, dest = Path(run) / name, target / name
        if source.is_file() and not dest.exists():
            raw = source.read_bytes()
            temporary = dest.with_suffix(dest.suffix + '.tmp')
            with temporary.open('wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, dest)


def effective_coverage(rows):
    inventories, full, measured = {}, set(), set()
    for row in rows:
        if row['status'] not in ('ok', 'carried'):
            continue
        value = json.loads(row['result'] or '{}')
        if row['kind'] == 'inventory':
            inventories[row['hero']] = value.get('skills', [])
        elif row['kind'] == 'full':
            full.add(row['hero'])
        elif (row['kind'] == 'skill' and value.get('candidate_count', 0) > 0
              and value.get('measured_scope') == 'full_candidate_pipeline'):
            measured.add((row['hero'], row['skill']))
    declared = {(h, s['code']) for h, skills in inventories.items() for s in skills}
    missing = sorted(declared - measured)
    return dict(inventory_heroes=len(inventories), full_decision_heroes=len(full),
                declared_skills=len(declared), measured_declared_skills=len(declared & measured),
                missing_full_decision_heroes=sorted(set(inventories) - full),
                missing_skill_entries=[dict(hero=h, skill=s) for h, s in missing],
                note='Includes explicitly carried prior-source successes; not current-source full acceptance.')
