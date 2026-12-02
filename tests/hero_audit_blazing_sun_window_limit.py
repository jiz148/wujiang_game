"""Counterexample for discussing a one-attack-window Tianhuo approximation."""

from pathlib import Path

from hero_audit_blazing_sun import BlazingSunAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BlazingSunWindowLimitAudit(BlazingSunAudit):
    def larger_direct_loss_can_hide_a_different_lethal_magic_wall_window(self):
        caster, attacker, fragile, ellie = (create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('fire_funeral', 2), ('bard', 1), ('ellie', 1)))
        order = (caster, attacker, fragile, ellie)
        board = self.make_board([(caster, 7, 5), (attacker, 8, 5), (fragile, 9, 5), (ellie, 10, 5)], order)
        caster.max_health = caster.current_hp = 4
        caster.base_stats.defense = 3
        caster.current_mana = ellie.current_mana = 1
        fragile.current_hp, fragile.base_stats.defense, fragile.current_mana = 0.015, 10, 0
        attacker.base_stats.attack, attacker.base_stats.attack_range, attacker.current_mana = 4, 1, 0
        self.assertEqual(board.turn_order_unit_ids[:4], [unit.unit_id for unit in order])
        self.assertTrue(all(board.unit_target_in_range_and_line(attacker, victim, attacker.targeting_range())
                            for victim in (caster, fragile)))
        self.assertFalse(board.unit_target_in_range_and_line(ellie, caster, ellie.targeting_range()))
        self.assertTrue(board.unit_target_in_range_and_line(ellie, fragile, ellie.targeting_range()))
        self.save_board(board, caster, '30单位，同一烈日中的第二行动位敌将，有两个真实普通攻击声明，只有低血友方能得到窗外魔墙')

        def branch(target, *, use_wall=False, caster_full_one_hp=False):
            world = self.restore()
            owner, enemy, ally, shield = (world.get_unit(unit.unit_id) for unit in order)
            if caster_full_one_hp:
                owner.max_health = owner.current_hp = 1
            victim = world.get_unit(target.unit_id)
            before = victim.current_hp
            self.cast_sun(world, owner)
            self.next_turn(world, enemy)
            self.assertEqual(self.current_weather(world)[0].duration, 2)
            hit = self.attack(enemy, victim)
            world.perform_action(hit)
            self.assertIsNotNone(world.pending_chain)
            self.assertEqual(world.pending_chain.queued_action.target_unit_ids, [victim.unit_id])
            wall = [entry for entry in world.reaction_snapshot_for(shield)['actions']
                    if entry['action_code'] == 'magic_wall']
            if target is caster:
                self.assertFalse(wall)
                self.assertIn('protection', {row['action_code'] for row in
                                             world.reaction_snapshot_for(owner)['actions']})
            else:
                self.assertEqual([entry['preview']['target_unit_ids'] for entry in wall], [[victim.unit_id]])
            if use_wall:
                while world.pending_chain is not None and world.pending_chain.current_unit_id() != shield.unit_id:
                    world.perform_action(dict(type='chain_skip'))
                self.assertIsNotNone(world.pending_chain)
                self.play(world, dict(type='chain_react', unit_id=shield.unit_id, action_code='magic_wall',
                                      target_unit_ids=[victim.unit_id]))
            else:
                self.settle(world)
            return dict(attack=hit, hp_before=before, hp_after=victim.current_hp,
                        defeated=victim.unit_id not in world.units, target_shields=victim.total_shields(),
                        wall_offered=bool(wall), helper_mana=shield.current_mana,
                        actual_loss=round(before - victim.current_hp, 4))

        high_loss = branch(caster)
        high_lethal = branch(caster, caster_full_one_hp=True)
        low_lethal = branch(fragile)
        low_protected = branch(fragile, use_wall=True)
        atomic_json(Path('outcome.json'), dict(high_loss=high_loss, high_lethal=high_lethal, low_lethal=low_lethal,
                                               low_protected=low_protected, support_slot=ellie.unit_id))
        self.assertEqual((high_loss['actual_loss'], high_loss['hp_after'], high_loss['defeated'],
                          high_loss['wall_offered'], high_loss['helper_mana']), (1, 3, False, False, 1))
        self.assertEqual((high_lethal['actual_loss'], high_lethal['defeated'], high_lethal['wall_offered']), (1, True, False))
        self.assertEqual((low_lethal['actual_loss'], low_lethal['defeated'], low_lethal['wall_offered'],
                          low_lethal['helper_mana']), (0.015, True, True, 1))
        self.assertEqual((low_protected['hp_after'], low_protected['actual_loss'], low_protected['defeated'],
                          low_protected['helper_mana'], low_protected['target_shields']), (0.015, 0, False, 0, 0))
