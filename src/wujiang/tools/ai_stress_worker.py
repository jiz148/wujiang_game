"""One disposable pressure job. Never connects to or starts the game server."""
from __future__ import annotations

import cProfile
import faulthandler
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import pstats
import random
import statistics
import sys
import threading
import time
import traceback

from wujiang.tools.ai_stress import atomic_json, read_json
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress_fixtures import FixtureBlocked


class Blocked(FixtureBlocked):
    pass


def exact(value):
    if isinstance(value, float):
        return ['float', value.hex()]
    if isinstance(value, dict):
        return [[str(k), exact(v)] for k, v in value.items()]
    if isinstance(value, (list, tuple)):
        return [exact(v) for v in value]
    if hasattr(value, 'payload') and hasattr(value, 'score'):
        return [exact(value.payload), exact(value.score), value.summary]
    if hasattr(value, 'unit_id'):
        return value.unit_id
    return value if type(value) in (str, int, bool, type(None)) else type(value).__qualname__


def witness(value):
    return hashlib.sha256(json.dumps(exact(value), ensure_ascii=True).encode()).hexdigest()


class StageTrace:
    """Only a few production boundary codes, not a global per-function trace."""
    def __init__(self, progress):
        from wujiang.tactical.rooms import ai
        from wujiang.tactical.rooms.ai_skill_candidates import SkillCandidateBuilder
        from wujiang.tactical.rooms.ai_reaction_candidates import ReactionCandidateBuilder
        self.progress, self.codes, self.stack, self.rows = progress, {}, [], {}
        entries = [('candidates', SkillCandidateBuilder.build_skill_candidates),
                   ('reaction_candidates', ReactionCandidateBuilder.build_reaction_candidates),
                   ('payload_generation', ai.skill_payloads_for_action),
                   ('enemy_impact_gate', ai.skill_payload_has_effective_enemy_impact),
                   ('score', ai.score_skill_payload)]
        for phase, function in entries:
            function = getattr(function, '__func__', function)
            while hasattr(function, '__wrapped__'):
                function = function.__wrapped__
            self.codes[function.__code__] = phase
        self.last_progress = 0
        self.enabled = hasattr(sys, 'monitoring')

    def enter(self, code, offset):
        frame = sys._getframe(1)
        values = frame.f_locals
        actor = values.get('actor')
        if actor is None:
            actor = values.get('reactor')
        action = values.get('action') or values.get('option') or {}
        skill = values.get('skill')
        code_name = (getattr(skill, 'code', '') if skill is not None else '') or action.get('code', '') or action.get('action_code', '')
        key = (getattr(actor, 'hero_code', ''), str(code_name), self.codes[code])
        now = time.perf_counter()
        self.stack.append([code, key, now, 0.0])
        if key[2] in ('candidates', 'reaction_candidates') or now - self.last_progress >= 1:
            self.progress('trace.' + key[2], active_hero=key[0], active_skill=key[1],
                          file=code.co_filename, line=code.co_firstlineno)
            self.last_progress = now

    def leave(self, code, offset, value):
        if code not in self.codes:
            return
        entry = self.stack.pop()
        if entry[0] is not code:
            raise RuntimeError('Diagnostic boundary stack mismatch')
        elapsed = time.perf_counter() - entry[2]
        row = self.rows.setdefault(entry[1], [0, 0.0, 0.0, 0])
        row[0] += 1; row[1] += elapsed; row[2] += elapsed - entry[3]
        if isinstance(value, list):
            row[3] += len(value)
        if self.stack:
            self.stack[-1][3] += elapsed

    def __enter__(self):
        if self.enabled:
            m = sys.monitoring
            m.use_tool_id(5, 'ai_stress_boundaries')
            m.register_callback(5, m.events.PY_START, self.enter)
            m.register_callback(5, m.events.PY_RETURN, self.leave)
            m.register_callback(5, m.events.PY_UNWIND, self.leave)
            m.set_events(5, m.events.PY_UNWIND)
            for code in self.codes:
                m.set_local_events(5, code, m.events.PY_START | m.events.PY_RETURN)
        return self

    def __exit__(self, *_):
        if self.enabled:
            m = sys.monitoring
            for code in self.codes:
                m.set_local_events(5, code, 0)
            m.set_events(5, 0); m.free_tool_id(5)

    def summary(self):
        result = [dict(hero=k[0], skill=k[1], phase=k[2], calls=v[0], inclusive_ms=v[1] * 1000,
                       exclusive_boundary_ms=v[2] * 1000, returned_items=v[3]) for k, v in self.rows.items()]
        return sorted(result, key=lambda r: r['inclusive_ms'], reverse=True)[:60]


def execute_request(battle, actor, spec, progress):
    from wujiang.tactical.rooms import ai
    from wujiang.tools.ai_stress_fixtures import isolated_skill_action
    kind = spec.get('original_kind', spec['kind'])
    if kind in ('full', 'after_skill'):
        if battle.pending_damage_choice is not None:
            if battle.pending_damage_choice.get('unit_id') != actor.unit_id:
                raise Blocked('Pending choice belongs to another hero')
            choices = battle.pending_damage_choice.get('options') or battle.pending_damage_choice.get('stats') or []
            return ai.choose_damage_choice_action(battle), len(choices)
        if spec['scenario'] == 'mixed-reaction':
            if battle.pending_chain is None:
                raise Blocked('No legal incoming attack reaction window')
            options = battle.reaction_snapshot_for(actor)['actions']
            if not options:
                raise Blocked('No reaction opportunity for this hero against the incoming attack')
            return ai.choose_chain_reaction(battle, actor, options, 'standard'), len(options)
        bundle = list(battle.current_turn_bundle_units())
        if (battle.current_turn_unit() is not actor and battle.current_turn_slot_unit_id() != actor.unit_id
                and not any(unit is actor for unit in bundle)):
            raise Blocked('Fixture start did not leave the focus hero as current turn unit')
        if getattr(battle, 'pending_optional_choice', None) is not None:
            raise Blocked('Turn-start optional choice must be resolved before a normal decision')
        units = [unit for unit in bundle if unit.player_id == battle.active_player]
        if not units:
            raise Blocked('No legal live turn-bundle units for the current controller')
        return ai.choose_turn_bundle_action(battle, units, 'standard'), None
    if kind != 'skill':
        raise ValueError('Unsupported measurement kind: ' + str(kind))
    with ai.ai_enemy_view(battle, actor.player_id):
        selected = next((s for s in actor.action_skills() if s.code == spec['skill']), None)
        if selected is None:
            raise Blocked('Conditional/provided skill absent in this fixture state')
        if spec['scenario'] == 'mixed-reaction':
            if battle.pending_chain is None:
                raise Blocked('No incoming reaction window')
            options = [row for row in battle.reaction_snapshot_for(actor)['actions']
                       if row.get('code', row.get('action_code')) == spec['skill']]
            if not options:
                raise Blocked('Skill has no legal reaction option against this incoming attack')
            candidates = []
            for option in options:
                candidates.extend(ai._AI_REACTIONCANDIDATEBUILDER.build_reaction_candidates(
                    battle, actor, battle.pending_chain.queued_action, option, ai.difficulty_profile('standard')))
        else:
            progress('skill.preview', active_skill=selected.code)
            action, reason = isolated_skill_action(battle, actor, selected)
            if not action.get('available'):
                action = ai.available_hidden_target_skill_action(battle, actor, selected.code) or action
            if not action.get('available'):
                return {'__stress_blocked__': reason or 'Skill unavailable in this pressure state',
                        'scope': 'availability_and_preview_only'}, 0
            progress('skill.candidates', active_skill=selected.code)
            candidates = ai.build_skill_candidates(battle, actor, action, ai.difficulty_profile('standard'),
                                                  instant_only=selected.timing == 'instant')
        if not candidates:
            return {'__stress_blocked__': 'Candidate pipeline produced no accepted payload',
                    'scope': 'candidate_pipeline_no_accepted_payload'}, 0
        return candidates, len(candidates)


def prepare_followup(battle, actor_id, spec, progress):
    """Legally cast one positive candidate, settle prompts, then benchmark again.

    Opponents pass optional reactions during preparation only. Never bypass a
    mandatory choice or edit a hero's condition flags to fabricate coverage.
    """
    from wujiang.tactical.rooms import ai
    def settle():
        for _ in range(96):
            if battle.pending_damage_choice is not None:
                battle.perform_action(ai.choose_damage_choice_action(battle))
            elif battle.current_respawn_prompt() is not None:
                prompt = battle.current_respawn_prompt()
                unit = battle.get_unit(prompt.unit_id)
                options = list(battle.respawn_options_for(unit))
                action = ai.choose_respawn_action(battle, unit, options, 'standard')
                if action is None:
                    raise Blocked('No legal respawn choice during follow-up preparation')
                battle.perform_action(action)
            elif battle.pending_chain is not None:
                battle.perform_action({'type': 'chain_skip'})
            else:
                return
        raise Blocked('Follow-up setup exceeded 96 real prompt actions')
    progress('followup.start', active_skill=spec['skill'])
    settle()
    actor = battle.get_unit(actor_id)
    candidates, _ = execute_request(battle, actor, spec | {'kind': 'skill', 'original_kind': 'skill'}, progress)
    if not isinstance(candidates, list) or not candidates:
        raise Blocked('No legal candidate to prime this skill')
    best = max(candidates, key=lambda c: c.score)
    if not math.isfinite(best.score) or best.score <= 0:
        raise Blocked('No positive candidate to prime this skill')
    progress('followup.actual_resolution', active_skill=spec['skill'])
    started = time.perf_counter()
    battle.perform_action(best.payload)
    settle()
    return dict(skill=spec['skill'], resolution_ms=(time.perf_counter() - started) * 1000,
                payload_hint=repr(best.payload)[:500], reactions='passed during fixture preparation only')


def _run_job_once(spec, directory, progress):
    # configure_server_ai only selects the profile; importing run never starts it.
    import run
    run.configure_server_ai('direct')
    os.environ['WUJIANG_AI_WORKERS'] = '0'  # four coordinator children, no nested pool
    if spec['kind'] == 'rule_case':
        import unittest
        root = Path(__file__).resolve().parents[3]
        sys.path.insert(0, str(root / 'tests'))
        random.seed(spec['seed'])
        progress('rule_case', test=spec['test'])
        suite = unittest.defaultTestLoader.loadTestsFromName(spec['test'])
        if suite.countTestCases() != 1:
            raise ValueError('Each rule case must name exactly one test method')
        assertions = []
        if spec.get('clean_sample_only'):
            # Observe assertions on this disposable TestCase instance. Preserve
            # unittest/subTest/raises behavior and never instrument measured AI.
            case = next(iter(suite))
            while isinstance(case, unittest.TestSuite):
                case = next(iter(case))
            case.audit_spec = spec
            def observing(name, original):
                def observed(*args, **kwargs):
                    frame = sys._getframe(1)
                    filename = frame.f_code.co_filename
                    if Path(filename).parent == root / 'tests':
                        values = [v if type(v) in (bool, int, str, type(None)) else
                                  repr(v) if type(v) is float else type(v).__name__ for v in args[:2]]
                        assertions.append(dict(file=Path(filename).name, line=frame.f_lineno,
                                               operation=name, values=values))
                    return original(*args, **kwargs)
                return observed
            for name in dir(unittest.TestCase):
                if name.startswith('assert') and callable(getattr(case, name, None)):
                    setattr(case, name, observing(name, getattr(case, name)))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if result.errors or result.unexpectedSuccesses:
            status = 'error'
        elif result.failures:
            status = 'mismatch'
        elif result.skipped or result.expectedFailures or result.testsRun != 1:
            status = 'blocked'
        else:
            status = 'ok'
        modules = [Path(mod.__file__) for mod in tuple(sys.modules.values()) if getattr(mod, '__file__', None)]
        return dict(status=status, test=spec['test'], expected=spec['expected'], assertions=assertions,
                    test_modules=sorted({p.relative_to(root).as_posix() for p in modules if p.is_relative_to(root / 'tests')}),
                    diagnostics=[str(detail)[-4000:] for _, detail in
                                 result.errors + result.failures + result.skipped + result.expectedFailures])
    from wujiang.tools.ai_stress_fixtures import catalog, build_fixture, skill_inventory, location
    from wujiang.tactical.heroes.registry import create_hero
    from wujiang.tactical.engine import core
    from wujiang.tactical.heroes import base
    from wujiang.tactical import prediction
    if spec['kind'] == 'catalog':
        return catalog()
    if spec['kind'] == 'inventory':
        progress('inventory.constructor')
        actor = create_hero(spec['hero'], 1)
        return dict(status='ok', name=actor.name, skills=skill_inventory(actor),
                    traits=[dict(name=t.name, **location(t)) for t in actor.traits])
    progress('fixture.start')
    started = time.perf_counter()
    input_file = Path(spec['input_file']) if spec.get('input_file') else None
    if input_file and input_file.is_file():
        raw = gzip.decompress(input_file.read_bytes())
        battle, actor_id, metadata, rng, ids = snapshots.loads(raw)
    else:
        start_ids = spec.get('fixture_start_ids') or (core._id_counter.peek(), base._unit_counter.peek())
        spec['fixture_start_ids'] = tuple(start_ids)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = start_ids
        battle, actor_id, metadata = build_fixture(spec, progress)
        metadata['fixture_start_ids'] = tuple(start_ids)
        if spec.get('original_kind', spec['kind']) == 'after_skill' or spec.get('prime_skill'):
            primer = spec | {'skill': spec.get('prime_skill', spec['skill'])}
            metadata['followup'] = prepare_followup(battle, actor_id, primer, progress)
            actor = battle.units.get(actor_id)
            if actor is None or not actor.alive:
                raise Blocked('This legal skill left no living focus actor for a following decision')
            metadata['skills'] = skill_inventory(actor)
            metadata['actual_units'] = len(battle.units)
        rng = random.getstate()
        ids = core._id_counter.peek(), base._unit_counter.peek()
        progress('fixture.snapshot')
        packet_metadata = dict(metadata)
        if metadata.get('followup'):
            packet_metadata['followup'] = {key: value for key, value in metadata['followup'].items() if key != 'resolution_ms'}
        raw = snapshots.dumps((battle, actor_id, packet_metadata, rng, ids))
    input_path = directory / 'input.pkl.gz'
    temporary = directory / 'input.pkl.gz.tmp'
    with temporary.open('wb') as stream:
        stream.write(gzip.compress(raw, mtime=0)); stream.flush(); os.fsync(stream.fileno())
    os.replace(temporary, input_path)
    setup_ms = (time.perf_counter() - started) * 1000
    metadata['input_sha256'] = hashlib.sha256(raw).hexdigest()
    rebuilt_different = bool(spec.get('original_input_sha256') and spec['original_input_sha256'] != metadata['input_sha256'])
    if rebuilt_different and input_file and input_file.is_file():
        raise RuntimeError('Retained input SHA mismatch; do not use modified input artifacts')
    atomic_json(directory / 'fixture.json', metadata)
    samples, cpus, choices, candidate_counts, sample_stats = [], [], [], [], []
    representation_changes = []
    profile_requested = spec['kind'] == 'profile'
    trace = StageTrace(progress)

    def request(label, profiler=None):
        b, actor_id, _, rng_state, ids = snapshots.loads(raw)
        random.setstate(rng_state)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        actor = b.get_unit(actor_id)
        before = snapshots.dumps(b), random.getstate(), core._id_counter.peek(), base._unit_counter.peek()
        progress(label, sample_ms=samples, active_skill=spec.get('skill', ''))
        if profiler is not None:
            profiler.enable()
        events = []
        wall, cpu = time.perf_counter(), time.process_time()
        try:
            with prediction.prediction_observer(events.append):
                result, count = execute_request(b, actor, spec, progress if label != 'measure' else lambda *a, **k: None)
        finally:
            if profiler is not None:
                profiler.disable()
        elapsed, cpu_elapsed = (time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000
        after = snapshots.dumps(b), random.getstate(), core._id_counter.peek(), base._unit_counter.peek()
        differences = snapshots.state_differences(snapshots.loads(before[0]), b) if before[0] != after[0] else []
        if differences:
            atomic_json(directory / 'state-diff.json', dict(label=label, differences=differences))
        if differences or before[1:] != after[1:]:
            raise RuntimeError(f'AI query changed input: battle_equal={before[0] == after[0]}, '
                f'rng_equal={before[1] == after[1]}, ids_before={before[2:]}, ids_after={after[2:]}, '
                f'field_differences={differences[:3]}')
        if before[0] != after[0]:
            representation_changes.append(label)
        candidates = [row for event in events for row in event.get('candidates', [])]
        if count is None:
            count = sum(len(row.get('actions', [])) + len(row.get('moves', [])) for row in candidates)
        stats = {key: value for event in events for key, value in event.get('statistics', {}).items()}
        stats['audited_actor_ids'] = list(dict.fromkeys(row.get('actor') for row in candidates))
        audit_witness = spec.get('clean_sample_only') or (profile_requested and spec.get('original_witness'))
        chosen = result[0] if audit_witness and isinstance(result, tuple) else result
        return result, count, elapsed, cpu_elapsed, witness([chosen, candidates]), stats

    for index in range(1 if profile_requested else spec['samples']):
        value, count, elapsed, cpu, digest, stats = request('measure')
        samples.append(elapsed); cpus.append(cpu); choices.append(digest); candidate_counts.append(count); sample_stats.append(stats)
        progress('sample.completed', sample=index + 1, sample_ms=samples, candidate_count=count)
    if len(set(choices)) != 1:
        raise RuntimeError('Identical-input unprofiled requests changed candidate scores or choice')
    if spec.get('original_witness') and choices[0] != spec['original_witness']:
        raise RuntimeError('Replayed/reconstructed input changed original candidate scores or choice')
    trace_ms = None
    if not spec.get('clean_sample_only'):
        progress('diagnostic.boundaries', sample_ms=samples)
        with trace:
            value, _, trace_ms, _, digest, _ = request('trace')
        if digest != choices[0]:
            raise RuntimeError('Diagnostic tracing changed candidate scores or choice')
    profile_info = None
    if profile_requested:
        progress('diagnostic.profile', sample_ms=samples)
        profiler = cProfile.Profile()
        value, _, profile_ms, _, digest, _ = request('profile', profiler)
        if digest != choices[0]:
            raise RuntimeError('Profiling changed candidate scores or choice')
        profiler.dump_stats(str(directory / 'callgraph.pstats'))
        stats = pstats.Stats(profiler)
        def relative(filename):
            filename = filename.replace('\\', '/')
            return 'src/' + filename.split('/src/', 1)[1] if '/src/' in filename else filename
        entries = [dict(file=relative(f), line=line, function=name, calls=nc, self_ms=tt * 1000, cumulative_ms=ct * 1000)
                   for (f, line, name), (_, nc, tt, ct, _) in stats.stats.items()]
        profile_info = dict(elapsed_ms=profile_ms, self_top=sorted(entries, key=lambda r: r['self_ms'], reverse=True)[:25],
                            cumulative_top=sorted(entries, key=lambda r: r['cumulative_ms'], reverse=True)[:25])
        atomic_json(directory / 'profile.json', profile_info)
    blocked = value.get('__stress_blocked__') if isinstance(value, dict) else None
    scope = value.get('scope', 'availability_and_preview_only') if blocked else 'full_candidate_pipeline'
    if not blocked and candidate_counts[0] == 0:
        blocked, scope = 'Full decision produced no candidates', 'full_decision_no_candidate'
    aggregates = (dict(median_ms=statistics.median(samples), max_ms=max(samples),
                       cpu_ms=statistics.median(cpus))
                  if len(samples) == 3 or not spec.get('clean_sample_only') else {})
    selection = {}
    if spec.get('clean_sample_only'):
        if isinstance(value, list) and value:
            best = max(value, key=lambda candidate: candidate.score)
            selection['best_candidate'] = dict(payload=best.payload, score=best.score)
        elif isinstance(value, tuple):
            selection['chosen_action'] = value[0]
        elif isinstance(value, dict) and not blocked:
            selection['chosen_action'] = value
    return dict(status='blocked' if blocked else 'ok', reason=blocked,
                measured_scope=scope,
                candidate_count_scope='offered_choice_or_reaction_options' if spec.get('original_kind', spec['kind']) in ('full', 'after_skill')
                    and (spec['scenario'] == 'mixed-reaction' or isinstance(value, dict) and value.get('type') == 'damage_choice') else 'accepted_candidate_outputs',
                setup_ms=setup_ms, samples_ms=samples, cpu_samples_ms=cpus,
                **aggregates, **selection,
                witness=choices[0], candidate_count=candidate_counts[0],
                skills=metadata['skills'] if spec.get('original_kind', spec['kind']) in ('full', 'after_skill') else [],
                skill_definition=next((s for s in metadata['skills'] if s['code'] == spec.get('skill')), None),
                prediction_statistics=sample_stats[0], first_ms=samples[0],
                state_representation_changes=representation_changes,
                rebuilt_input_differs=rebuilt_different, original_witness_verified=bool(spec.get('original_witness')),
                actor_name=metadata['actor_name'], actual_units=metadata['actual_units'],
                fixture_variant=metadata.get('fixture_variant', 0), fixture_start_ids=metadata.get('fixture_start_ids'),
                input_sha256=metadata['input_sha256'], stages=trace.summary(), trace_ms=trace_ms,
                profile=profile_info, followup=metadata.get('followup'), output_hint=repr(exact(value))[:600])


def run_job(spec, directory, progress):
    variants = spec.get('fixture_variants', 1)
    if spec['kind'] in ('catalog', 'inventory', 'profile') or spec.get('input_file'):
        variants = 1
    attempts = []
    start_ids = spec.get('fixture_start_ids')
    for variant in range(spec.get('fixture_variant', 0), spec.get('fixture_variant', 0) + variants):
        progress('fixture.variant', fixture_variant=variant, previous_attempts=attempts)
        if attempts:
            # A later construction may fail before capture. Do not leave an
            # earlier variant's input looking like the final blocked state.
            for filename in ('input.pkl.gz', 'fixture.json'):
                (directory / filename).unlink(missing_ok=True)
        current = spec | {'fixture_variant': variant}
        if start_ids is not None:
            current['fixture_start_ids'] = start_ids
        try:
            result = _run_job_once(current, directory, progress)
        except FixtureBlocked as exc:
            result = dict(status='blocked', reason=str(exc))
        start_ids = current.get('fixture_start_ids', start_ids)
        attempts.append(dict(variant=variant, status=result['status'], reason=result.get('reason')))
        if result['status'] != 'blocked' or str(result.get('reason', '')).startswith('Not a turn/instant action'):
            break
    result['fixture_attempts'] = attempts
    # Retained input/metadata always describe the final measured variant.
    return result


def main():
    path = Path(sys.argv[1]).resolve()
    spec = read_json(path)
    directory = path.parent
    stacks = (directory / 'stacks.log').open('w', encoding='utf-8')
    faulthandler.enable(file=stacks)
    # On this Windows/Python build the asynchronous periodic stack walker
    # itself crashes inside active interpreter frames. A paired saved-input
    # repro fails with it and passes without it. Keep fatal dumps and safe
    # boundary checkpoints. Bounded requests also have an owned watchdog.
    watchdog = None
    if spec.get('uncapped_time') is not True:
        watchdog = threading.Timer(spec['timeout'] + 3, lambda: os._exit(124))
        watchdog.daemon = True
        watchdog.start()
    def progress(phase, **details):
        atomic_json(directory / 'progress.json', dict(phase=phase, monotonic=time.monotonic(),
            job_id=spec.get('job_id'), attempt=spec.get('attempt'),
            hero=spec.get('hero'), skill=spec.get('skill'), scenario=spec.get('scenario'), **details))
    try:
        progress('imports')
        result = run_job(spec, directory, progress)
    except FixtureBlocked as exc:
        result = dict(status='blocked', reason=str(exc))
    except BaseException as exc:
        traceback.print_exc()
        result = dict(status='error', error=type(exc).__name__ + ': ' + str(exc), traceback=traceback.format_exc()[-12000:])
    finally:
        if watchdog is not None:
            watchdog.cancel()
        faulthandler.cancel_dump_traceback_later()
    try:
        atomic_json(directory / 'result.json', result)
    finally:
        faulthandler.disable()
        stacks.close()
    return 0 if result['status'] in ('ok', 'blocked') else 1


if __name__ == '__main__':
    raise SystemExit(main())
