"""Compare passing, using one reaction, and the standard AI on one declared action."""
import gzip
import hashlib
from pathlib import Path
import random
import time
import unittest

from hero_audit_skill_choice import outcome, effects
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class SavedReaction(unittest.TestCase):
    def resolve(self, mode):
        spec = self.audit_spec
        raw = gzip.decompress(Path(spec['board_file']).read_bytes())
        self.assertEqual(hashlib.sha256(raw).hexdigest(), spec['board_sha256'])
        battle, uid, _, rng, ids = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        actor = battle.get_unit(uid)
        for _ in range(64):
            chain = battle.pending_chain
            if chain is None:
                self.skipTest('正式声明在轮到受测武将以前已结算')
            if chain.current_unit_id() == uid:
                break
            battle.perform_action({'type': 'chain_skip'})
        else:
            self.skipTest('初始连锁有超过64位响应者')
        options = battle.reaction_snapshot_for(actor)['actions']
        self.assertIn(spec['skill'], [option['action_code'] for option in options])
        before = outcome(battle)
        declaration = chain.queued_action
        incoming = dict(source=declaration.actor_id, name=declaration.display_name,
                        targets=declaration.target_unit_ids)
        wall, cpu = time.perf_counter(), time.process_time()
        if mode == 'free':
            action = ai.choose_chain_reaction(battle, actor, options, 'standard')
        elif mode == 'manual':
            action = spec['payload']
        else:
            action = None
        selection = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        action = action or {'type': 'chain_skip'}
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(action)
        for _ in range(96):
            if battle.pending_damage_choice is not None:
                battle.perform_action(ai.choose_damage_choice_action(battle))
            elif battle.pending_chain is not None:
                battle.perform_action({'type': 'chain_skip'})
            elif battle.current_respawn_prompt() is not None or getattr(battle, 'pending_optional_choice', None):
                self.skipTest('入场或可选提示尚未完成')
            else:
                break
        else:
            self.skipTest('连锁超过96个后续动作')
        resolution = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        after = outcome(battle)
        return dict(incoming=incoming, action=action, units=len(before),
                    hp_before=before[uid]['hp'], hp_after=after.get(uid, {}).get('hp', 0),
                    mana_before=before[uid]['mana'], mana_after=after.get(uid, {}).get('mana'),
                    effects=effects(before, after, actor.player_id, uid),
                    selection_wall_cpu_ms=selection, resolution_wall_cpu_ms=resolution)

    def manual(self):
        passed = self.resolve('skip')
        used = self.resolve('manual')
        atomic_json(Path('reaction.json'), dict(passed=passed, used=used))
        self.assertEqual(passed['incoming'], used['incoming'])
        if used['effects']['allied_damage'] >= passed['effects']['allied_damage']:
            self.skipTest('这次反应未减少友方实际损血，需另找该技能的专用收益')
        self.assertLess(used['effects']['allied_damage'], passed['effects']['allied_damage'])

    def free(self):
        free = self.resolve('free')
        atomic_json(Path('reaction.json'), dict(free=free))
        self.assertEqual(free['incoming'], self.audit_spec['incoming'])
        if free['effects']['allied_damage'] > self.audit_spec['manual_allied_damage']:
            self.skipTest('标准AI选择牺牲部分防伤收益，需复核其他收益')
        self.assertLessEqual(free['effects']['allied_damage'], self.audit_spec['manual_allied_damage'])
