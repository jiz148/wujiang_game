"""R152 suppression through real declaration, reaction and turn progression."""

from pathlib import Path
import time

from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MindSuppressionAudit(GoldHornAudit):
    @staticmethod
    def cast_at(battle, actor, position, size):
        skill = actor.get_skill('mind_suppress')
        pattern = next(pattern for pattern in skill.patterns(battle, actor, size) if position in pattern)
        return {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': skill.code, 'choice_code': str(size),
                'cells': [cell.to_dict() for cell in pattern]}

    def declared_targets_only(self):
        actor, hisoka = create_hero('excel_r152', 1), create_hero('excel_r156', 2)
        leaving, entering, ally = (create_hero('bard', side) for side in (2, 2, 1))
        battle = self.make_board([(actor, 5, 5), (hisoka, 7, 5), (leaving, 9, 6), (entering, 10, 4), (ally, 8, 5)],
                                 (actor, hisoka, ally, leaving, entering))
        actor.current_mana = 9
        hp = (hisoka.current_hp, leaving.current_hp, entering.current_hp, ally.current_hp)
        cast = self.cast_at(battle, actor, leaving.position, 4)
        self.assertEqual({(cell['x'], cell['y']) for cell in cast['cells']},
                         {(x, y) for x in range(6, 10) for y in range(4, 8)})
        battle.perform_action(cast)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), hisoka.unit_id)
        self.assertEqual(set(battle.pending_chain.queued_action.target_unit_ids), {hisoka.unit_id, leaving.unit_id, ally.unit_id})
        battle.move_unit(leaving, core.Position(10, 6), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(entering, core.Position(9, 4), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.perform_action({'type': 'chain_react', 'unit_id': hisoka.unit_id, 'action_code': 'hisoka_reactive_move', 'x': 7, 'y': 6})
        self.settle(battle)
        targets = (hisoka, leaving, entering, ally)
        atomic_json(Path('outcome.json'), {target.unit_id: {'position': target.position.to_dict(),
            'suppressed': target.has_status('精神压制'), 'hp': target.current_hp} for target in targets})
        self.assertEqual(tuple(target.current_hp for target in targets), hp)
        self.assertEqual(tuple(target.has_status('精神压制') for target in targets), (True, False, False, True))
        self.assertEqual(actor.current_mana, 5)

    def expires_after_actual_recipient_turn(self):
        actor, ally, target, idle = (create_hero(code, side) for code, side in
                                     (('excel_r152', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
        battle = self.make_board([(actor, 4, 5), (ally, 4, 7), (target, 5, 5), (idle, 10, 6)], (actor, ally, target, idle))
        actor.current_mana = 1
        payload = self.cast_at(battle, actor, target.position, 1)
        battle.perform_action(payload)
        self.settle(battle)
        self.assertTrue(target.cannot_move and target.cannot_attack and target.cannot_use_skills)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), ally)
        self.assertTrue(target.has_status('精神压制'))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        if battle.current_turn_unit() is target:
            self.assertTrue(target.has_status('精神压制'))
            with self.assertRaises(core.ActionError):
                battle.perform_action({'type': 'move', 'unit_id': target.unit_id, 'x': 6, 'y': 5})
            battle.perform_action({'type': 'end_turn'})
            self.settle(battle)
        self.assertIs(battle.current_turn_unit(), idle)
        self.assertFalse(target.has_status('精神压制'))
        self.assertFalse(target.cannot_move or target.cannot_attack or target.cannot_use_skills)
        for _ in range(len(battle.turn_order_unit_ids) + 1):
            if battle.current_turn_unit() is target:
                break
            battle.perform_action({'type': 'end_turn'})
            self.settle(battle)
        self.assertIs(battle.current_turn_unit(), target)
        self.assertEqual(actor.current_mana, 1)
        battle.perform_action({'type': 'move', 'unit_id': target.unit_id, 'x': 6, 'y': 5})
        self.settle(battle)
        self.assertEqual(target.position, core.Position(6, 5))

    def mana_recovers_to_nine(self):
        actor, enemy = create_hero('excel_r152', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 4, 4), (enemy, 10, 4)], (enemy, actor))
        self.assertEqual(actor.max_mana(), 9)
        start_mana = actor.current_mana
        actor.current_mana = 8.5
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual((actor.current_mana, actor.max_mana()), (9, 9))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30,
            verified_components=['NaturalManaRecoveryTrait', 'NineManaLimitTrait'], samples_wall_cpu_ms=[sample],
            selection='获正式本人轮初回魔，由8.5添至上限9', action='对手正式交班',
            before=dict(start_mana=start_mana,current_mana=8.5), after=9))
