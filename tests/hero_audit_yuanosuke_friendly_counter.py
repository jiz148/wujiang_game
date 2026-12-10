"""R214 never receives a second BladeCadence credit for its ally's formal counter."""

from hero_audit_yuanosuke_common_choices import YuanosukeCommonChoices, create_hero
from wujiang.tactical.heroes.yuanosuke_blades import BladeCadence


class YuanosukeFriendlyCounter(YuanosukeCommonChoices):
    def enemy_guard_earns_credit_but_friendly_crow_cut_does_not(self):
        actor, crow, defender, reserve = (create_hero(code, side) for code, side in (
            ('excel_r214', 1), ('excel_r074', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(actor, 5, 5), (crow, 10, 3), (defender, 6, 5), (reserve, 14, 10)],
                           (actor, defender, crow, reserve), total=4)
        actor.current_mana, defender.current_mana, defender.current_hp = 0, 1, 8
        defender.base_stats.defense = 4
        board.perform_action(self.skill(actor, 'rose_cut'))
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), defender.unit_id)
        board.perform_action(dict(type='chain_react', unit_id=defender.unit_id,
                                  action_code='protection', target_unit_ids=[defender.unit_id]))
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), crow.unit_id)
        self.assertTrue(board.pending_chain.passive_counter_phase)
        cut = next(option for option in board.reaction_snapshot_for(crow)['actions']
                   if option['action_code'] == 'crow_cut')
        self.assertIn(defender.unit_id, cut['preview']['target_unit_ids'])
        self.play(board, dict(type='chain_react', unit_id=crow.unit_id, action_code='crow_cut',
                              target_unit_id=defender.unit_id))
        cadence = next(trait for trait in actor.traits if isinstance(trait, BladeCadence))
        self.assertEqual((defender.current_hp, defender.current_mana, defender.total_shields()), (7.75, 0, 0))
        self.assertEqual(crow.get_skill('crow_cut').cooldown_remaining, 3)
        self.assertEqual((cadence.pending_evades, cadence.evades_this_turn), (1, 0))
        self.advance(board, actor)
        self.assertEqual((cadence.pending_evades, cadence.evades_this_turn), (0, 1))
        self.evidence(enemy_protection_paid_then_cancelled=True, friendly_crow_cut_cooldown=3,
                      actual_damage=0.25, saved_credit_only_for_enemy_guard=1)
