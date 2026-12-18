"""R152 real casts and cross-skill rule checks."""

from hero_audit_mind_suppression import MindSuppressionAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class MindRules(MindSuppressionAudit):
    def all_suppression_sizes(self):
        for size in range(1, 10):
            with self.subTest(size=size):
                actor, victim = create_hero('excel_r152', 1), create_hero('bard', 2)
                battle = self.make_board([(actor, 5, 6), (victim, 5 + size, 6)], (actor, victim))
                cast = self.cast_at(battle, actor, victim.position, size)
                self.assertEqual(len(cast['cells']), size * size)
                if size == 4:
                    directions = (core.Position(9, 6), core.Position(1, 6), core.Position(5, 10), core.Position(5, 2))
                    patterns = actor.get_skill('mind_suppress').patterns(battle, actor, size)
                    self.assertEqual(len(patterns), 4)
                    self.assertTrue(all(sum(cell in pattern for pattern in patterns) == 1 for cell in directions))
                actor.current_mana = size - 0.5
                with self.assertRaises(core.ActionError):
                    battle.perform_action(cast)
                self.assertEqual(actor.current_mana, size - 0.5)
                self.assertFalse(victim.has_status('精神压制'))
                actor.current_mana = size
                before_hp = victim.current_hp
                battle.perform_action(cast)
                self.settle(battle)
                self.assertEqual(actor.current_mana, 0)
                self.assertTrue(victim.has_status('精神压制'))
                self.assertEqual(victim.current_hp, before_hp)

    def burst_hits_both_sides_while_hyper_expires(self):
        actor = create_hero('excel_r152', 1)
        friend, victim, witness = (create_hero('bard', side) for side in (1, 2, 2))
        battle = self.make_board([(actor, 5, 5), (friend, 7, 5), (victim, 7, 6), (witness, 5, 8)],
                                 (actor, witness, friend, victim))
        battle.perform_action({'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'hyper_perception'})
        self.settle(battle)
        for _ in range(2):
            battle.perform_action({'type': 'end_turn'})
            self.settle(battle)
            self.advance(battle, actor)
        self.assertEqual(actor.get_status('超感知').duration, 1)
        actor.current_mana = 3
        for unit in (friend, victim, witness):
            unit.max_health = unit.current_hp = 8
        battle.perform_action(self.cast_at(battle, actor, victim.position, 3))
        self.settle(battle)
        self.assertTrue(friend.has_status('精神压制') and victim.has_status('精神压制'))
        self.assertFalse(witness.has_status('精神压制'))
        battle.perform_action({'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'mental_burst'})
        self.settle(battle)
        self.assertEqual((friend.current_hp, victim.current_hp, witness.current_hp), (7.5, 7.5, 8))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), witness)
        self.assertNotIn('mind_suppress_instant', actor.skill_map())
        self.assertTrue(friend.has_status('精神压制') and victim.has_status('精神压制'))
