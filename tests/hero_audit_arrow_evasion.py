"""Test the Arrow King's normal Evasion in a genuine lethal reaction."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ArrowEvasionAudit(MirrorCommonAudit):
    def standard_evades_a_lethal_shot_at_the_board_edge(self):
        attacker, actor = (create_hero(code, side) for code, side in (('bard', 2), ('excel_r167', 1)))
        battle = self.make_board([(attacker, 3, 5), (actor, 0, 5)], (attacker, actor))
        self.assertEqual(set(actor.skill_map()), {'arrow_rain', 'rope_anchor', 'rope_return', 'binding_shot', 'evasion'})
        attacker.base_stats.attack = 8
        actor.current_hp, actor.current_mana = 0.25, 1
        attack = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=actor.unit_id)
        battle.perform_action(attack)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual(actor.get_skill('evasion').chain_speed, 2)
        self.assertEqual(battle.pending_chain.queued_action.target_cells, [core.Position(0, 5)])
        self.save_board(battle, actor, '棋盘边缘，箭王无绳索点，原格一发足以击破')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)
        manual = dict(type='chain_react', unit_id=actor.unit_id, action_code='evasion', x=0, y=4)
        for x, y in ((0, 5), (0, 3), (-1, 5)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(manual | {'x': x, 'y': y})
        self.assertEqual(actor.current_mana, 1)
        self.play(battle, manual)
        self.assertEqual((actor.current_hp, actor.current_mana, actor.position, actor.get_skill('evasion').uses_this_battle),
                         (0.25, 0.5, core.Position(0, 4), 1))

        standard = self.restore()
        unit = standard.get_unit(actor.unit_id)
        options = standard.reaction_snapshot_for(unit)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(standard, unit, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(attack=attack, manual=manual, standard=chosen, skipped_defeated=True))
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen.get('action_code'), 'evasion')
        self.play(standard, chosen)
        self.assertEqual((unit.current_hp, unit.current_mana), (0.25, 0.5))
        self.assertEqual(core.Position(0, 5).distance_to(unit.position), 1)
        atomic_json(Path('outcome.json'), dict(attack=attack, manual=manual, standard=chosen,
                    hp=unit.current_hp, mana=unit.current_mana, landing=unit.position.to_dict(), skipped_defeated=True))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()),
                    verified_components=['evasion'], samples_wall_cpu_ms=[elapsed], candidates=len(options),
                    selection='实际致命普攻的标准AI回避窗口', choice=chosen, seed=self.audit_spec['seed']))
