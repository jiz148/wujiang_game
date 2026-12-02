"""A manual third-cell finish and standard AI on the same initial position."""
import gzip
from pathlib import Path
import random

from hero_audit_contract_choice import ContractChoice
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json
from wujiang.tools import ai_stress_state as snapshots


class WhirlwindChoice(ContractChoice):
    def finish_third_cell(self):
        battle, demon, _, enemy = self.contact_board(core.Position(7, 4))
        enemy.current_hp, enemy.current_mana = 0.25, 0
        self.save_board(battle, demon, '敌将居旋风第三格、无魔且剩四分之一血，直线无友军', target=enemy.unit_id)
        manual = dict(type='skill', unit_id=demon.unit_id, skill_code='contract_whirlwind',
                      cells=[core.Position(x, 4).to_dict() for x in (7, 6, 5)])
        battle.perform_action(manual)
        self.settle(battle)
        self.assertFalse(enemy.alive)

        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        battle, uid, setup, rng, ids = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        self.assertTrue(battle.get_unit(setup['target']).alive)
        self.assertEqual(battle.current_turn_unit().unit_id, uid)
        chosen, _ = ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
        atomic_json(Path('whirlwind-choice.json'), dict(manual=manual, manual_kill=True, standard_choice=chosen))
        self.assertEqual(chosen.get('skill_code'), 'contract_whirlwind')
        enemy = battle.get_unit(setup['target'])
        battle.perform_action(chosen)
        self.settle(battle)
        atomic_json(Path('whirlwind-choice.json'), dict(manual=manual, manual_kill=True,
                                                       standard_choice=chosen, standard_kill=not enemy.alive))
        self.assertFalse(enemy.alive)
