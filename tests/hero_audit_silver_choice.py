"""Compare manual and free standard AI use of the unlocked silver ultimate."""
import gzip
from pathlib import Path
import random

from hero_audit_silver_rebirth import SilverRebirth
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json
from wujiang.tools import ai_stress_state as snapshots


class SilverChoice(SilverRebirth):
    def two_enemies_after_rebirth(self):
        battle, actor, stay, leave, enter = self.revived_board()
        targets = [unit.unit_id for unit in (stay, leave, enter)]
        payload = dict(type='skill', unit_id=actor.unit_id, skill_code='hell_silver_rock')
        expected = self.fire(battle, payload, targets)
        self.assertEqual(expected, [(10 - battle.damage_rule.calculate_damage(4, unit.stat('defense')), True)
                                    for unit in (stay, leave)] + [(10, False)])

        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        battle, _, _, rng, ids = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        chosen, _ = ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
        atomic_json(Path('silver-choice.json'), dict(manual=payload, expected=expected, standard_choice=chosen))
        self.assertEqual(chosen.get('skill_code'), 'hell_silver_rock')
        actual = self.fire(battle, chosen, targets)
        atomic_json(Path('silver-choice.json'), dict(manual=payload, expected=expected, standard_choice=chosen,
                                                    standard_outcome=actual))
        self.assertEqual(actual, expected)

    def fire(self, battle, payload, targets):
        battle.perform_action(payload)
        self.settle(battle)
        return [(battle.get_unit(uid).current_hp, battle.get_unit(uid).has_status("Hell's Rock")) for uid in targets]
