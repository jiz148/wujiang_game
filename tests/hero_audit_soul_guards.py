"""Deny illegal control targets and retain active control after the caster falls."""

from hero_audit_soul_boundaries import SoulBoundaries
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_hero


class SoulGuards(SoulBoundaries):
    def control_respects_target_and_defenses(self):
        soul = create_hero('excel_r078', 1)
        shielded, immune, cloned, summoned, hidden, remote = (create_hero('elite_soldier', 2) for _ in range(6))
        battle = self.make_board([(soul, 5, 5), (shielded, 7, 5), (immune, 6, 6), (cloned, 5, 6),
                                  (summoned, 4, 6), (hidden, 4, 5), (remote, 10, 5)], (soul, shielded, immune))
        shielded.shields = 1
        immune.magic_immunity = True
        cloned.is_clone = summoned.is_summon = True
        hidden.add_status(InvincibleUntilActionStatus(), source=hidden)
        soul.current_mana = 4
        skill = soul.get_skill('soul_control')
        self.assertEqual(set(skill.preview(battle, soul)['target_unit_ids']), {shielded.unit_id, immune.unit_id})
        base = dict(type='skill', unit_id=soul.unit_id, skill_code=skill.code)
        for target in (cloned, summoned, hidden, remote):
            with self.assertRaises(core.ActionError):
                battle.perform_action(base | dict(target_unit_id=target.unit_id, **target.position.to_dict()))
        self.assertEqual(soul.current_mana, 4)
        for target, after_payment in ((shielded, 3), (immune, 2)):
            before = target.current_hp
            battle.perform_action(base | dict(target_unit_id=target.unit_id, **target.position.to_dict()))
            self.settle(battle)
            self.assertEqual((target.player_id, target.current_hp, soul.current_mana), (2, before, after_payment))
            self.assertFalse(target.has_status('操纵'))
        self.assertEqual(shielded.total_shields(), 0)

    def keeps_last_caster_position(self):
        soul, target = create_hero('excel_r078', 1), create_hero('excel_r031', 2)
        foe, ally = create_hero('excel_r102', 2), create_hero('elite_soldier', 1)
        battle = self.make_board([(soul, 5, 5), (target, 8, 5), (foe, 4, 5), (ally, 2, 3)], (soul, foe, target, ally))
        soul.current_hp = 0.25
        foe.base_stats.attack = 10
        battle.perform_action(dict(type='skill', unit_id=soul.unit_id, skill_code='soul_control',
                                   target_unit_id=target.unit_id, **target.position.to_dict()))
        self.settle(battle)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        battle.perform_action(dict(type='attack', unit_id=foe.unit_id, target_unit_id=soul.unit_id))
        self.settle(battle)
        self.assertFalse(soul.alive)
        self.assertEqual((target.player_id, target.get_status('操纵').duration), (1, 3))
        self.advance(battle, target)
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=target.unit_id, x=10, y=5))
        battle.perform_action(dict(type='move', unit_id=target.unit_id, x=9, y=5))
        self.settle(battle)
        self.assertEqual(target.position, core.Position(9, 5))

    def natural_mana_is_capped(self):
        soul, foe = create_hero('excel_r078', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(soul, 5, 5), (foe, 10, 5)], (foe, soul))
        cap = soul.max_mana()
        soul.current_mana = cap - 0.25
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), soul)
        self.assertEqual(soul.current_mana, cap)
