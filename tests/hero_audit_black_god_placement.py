"""R164 placement preview must leave real entity IDs and randomness alone."""

from random import getstate
from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BlackGodPlacementAudit(GreatGodChoices):
    def preview_preserves_global_ids_until_actual_summon(self):
        actor = create_hero('excel_r164', 1)
        enemy = create_hero('bard', 2)
        battle = core.Battle(width=12, height=10)
        battle.add_unit(actor, core.Position(5, 5))
        battle.add_unit(enemy, core.Position(10, 5))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_battle()
        initial_ids = base._unit_counter.peek(), core._id_counter.peek()
        initial_rng = getstate()
        board_units = set(battle.units)
        previews = [next(entry['preview'] for entry in battle.action_snapshot_for(actor)['actions']
                         if entry.get('code') == 'black_god_split') for _ in range(2)]
        after_preview = base._unit_counter.peek(), core._id_counter.peek()
        atomic_json(Path('outcome.json'), dict(initial_ids=initial_ids, after_preview=after_preview))
        self.assertEqual(previews[0], previews[1])
        self.assertEqual(previews[0]['selection']['required_cells'], 6)
        self.assertEqual((getstate(), set(battle.units)), (initial_rng, board_units))
        self.assertEqual(after_preview, initial_ids)

        cast = dict(type='skill', unit_id=actor.unit_id, skill_code='black_god_split', cells=previews[0]['cells'][:6])
        battle.perform_action(cast)
        self.settle(battle)
        actual = set(battle.units) - board_units
        self.assertEqual(len(actual), 6)
        self.assertTrue(all(battle.units[uid].summoner_id == actor.unit_id for uid in actual))
        self.assertEqual(base._unit_counter.peek(), initial_ids[0] + 6)
        atomic_json(Path('outcome.json'), dict(initial_ids=initial_ids, after_preview=after_preview,
                                               real_unit_ids=sorted(actual), final_unit_counter=base._unit_counter.peek()))
