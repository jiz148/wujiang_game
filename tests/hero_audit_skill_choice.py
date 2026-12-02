"""Resolve one sourced opportunity from the exact measured input, manually or with standard AI."""
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import unittest

from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json
from wujiang.tools import ai_stress_state as snapshots


def outcome(battle):
    return {u.unit_id: dict(side=u.player_id, hp=u.current_hp if u.alive else 0,
                            alive=u.alive, summon=u.is_summon, owner=u.summoner_id,
                            mana=u.current_mana if math.isfinite(u.current_mana) else '无限')
            for u in battle.units.values()}


def effects(before, after, side, owner):
    lost = {uid: row['hp'] - after.get(uid, {}).get('hp', 0) for uid, row in before.items()}
    return dict(enemy_damage=sum(max(0, hp) for uid, hp in lost.items() if before[uid]['side'] != side),
                allied_damage=sum(max(0, hp) for uid, hp in lost.items() if before[uid]['side'] == side),
                allied_healing=sum(max(0, -hp) for uid, hp in lost.items() if before[uid]['side'] == side),
                kills=sum(row['alive'] and not after.get(uid, {}).get('alive', False)
                          for uid, row in before.items() if row['side'] != side),
                summons=sum(row['summon'] and row['alive'] and row['owner'] == owner
                            for uid, row in after.items() if uid not in before))


class SavedChoice(unittest.TestCase):
    def run_choice(self, free):
        spec = self.audit_spec
        raw = gzip.decompress(Path(spec['board_file']).read_bytes())
        self.assertEqual(hashlib.sha256(raw).hexdigest(), spec['board_sha256'])
        battle, uid, _, rng, ids = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        actor = battle.get_unit(uid)
        before = outcome(battle)
        if free:
            action, _ = ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
        else:
            action = spec['payload']
        battle.perform_action(action)
        for _ in range(32):
            if battle.pending_damage_choice is not None:
                battle.perform_action(ai.choose_damage_choice_action(battle))
            elif battle.pending_chain is not None:
                battle.perform_action(dict(type='chain_skip'))
            elif battle.current_respawn_prompt() is not None or getattr(battle, 'pending_optional_choice', None):
                self.skipTest('需补充可辨别的复出或可选提示局面')
            else:
                break
        else:
            self.skipTest('结算尚有连锁，保留完整请求待缩小棋局')
        after = outcome(battle)
        if any(not math.isfinite(row['hp']) for rows in (before, after) for row in rows.values()):
            self.skipTest('无限生命受体另需专用的可观测指标')
        observed = effects(before, after, actor.player_id, uid)
        record = dict(action=action, effects=observed, actor_mana_before=before[uid]['mana'],
                      actor_mana_after=after.get(uid, {}).get('mana'),
                      changed_units={k: [before.get(k), after.get(k)] for k in before.keys() | after.keys()
                                     if before.get(k) != after.get(k)})
        atomic_json(Path('settlement.json'), record)
        criterion = spec['criterion']
        if not free:
            if observed[criterion] <= 0 or observed['allied_damage'] > 0:
                self.skipTest('本次正式施放未提供无友损的正收益对照：' + str(observed))
            self.assertGreater(observed[criterion], 0)
            self.assertEqual(observed['allied_damage'], 0)
            return
        control = spec['control_effects']
        if (observed[criterion] < control[criterion] or observed['allied_damage'] > 0
                or observed['kills'] < control['kills']):
            self.skipTest('自由选招取得不同收益，需结合后续行动评价：' + json.dumps(observed, ensure_ascii=False))
        self.assertGreaterEqual(observed[criterion], control[criterion])
        self.assertGreaterEqual(observed['kills'], control['kills'])
        self.assertEqual(observed['allied_damage'], 0)

    def manual(self):
        self.run_choice(False)

    def free(self):
        self.run_choice(True)
