"""Check R152 Magic Shield's self-selection and straight-line range."""

from hero_audit_mind_shield import MindShieldAudit
from wujiang.tactical.heroes.registry import create_hero


class MindShieldTargeting(MindShieldAudit):
    def self_and_line_boundaries(self):
        for target_cell, allowed in (((5, 5), True), ((7, 7), True), ((7, 6), False), ((9, 5), False)):
            with self.subTest(target_cell=target_cell):
                actor = create_hero('excel_r152', 1)
                attacker = create_hero('excel_r102', 2)
                target = actor if target_cell == (5, 5) else create_hero('bard', 1)
                pieces = [(actor, 5, 5), (attacker, target_cell[0], target_cell[1] - 1)]
                if target is not actor:
                    pieces.append((target, *target_cell))
                battle = self.make_board(pieces, (attacker, actor) if target is actor else (attacker, actor, target))
                actor.current_mana = 1
                attacker.base_stats.attack = 8
                target.max_health = target.current_hp = 8
                battle.perform_action(dict(type='attack', unit_id=attacker.unit_id, target_unit_id=target.unit_id))
                options = battle.reaction_snapshot_for(actor)['actions']
                magic = next((option for option in options if option['action_code'] == 'magic_shield'), None)
                self.assertEqual(magic is not None, allowed)
                if allowed:
                    self.assertIn(target.unit_id, magic['preview']['target_unit_ids'])
                    self.shield_option(battle, actor)
                    battle.perform_action(self.shield(actor, target))
                    self.settle(battle)
                    self.assertEqual((target.current_hp, actor.current_mana), (8, 0))
                else:
                    self.settle(battle)
                    self.assertLess(target.current_hp, 8)
                    self.assertEqual(actor.current_mana, 1)
