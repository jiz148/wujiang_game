"""Formal R165 linked movement, opposing defenses, and owner-turn clock."""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MirrorMovementAudit(GreatGodChoices):
    @staticmethod
    def cast(mage, target):
        return dict(type='skill', unit_id=mage.unit_id, skill_code='mirror_movement',
                    target_unit_id=target.unit_id)

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def move(self, battle, unit, *steps):
        action = dict(type='move', unit_id=unit.unit_id, path=[dict(x=x, y=y) for x, y in steps])
        self.play(battle, action)

    def end(self, battle, unit):
        self.assertIs(battle.current_turn_unit(), unit)
        self.play(battle, {'type': 'end_turn'})

    def geometry_board(self):
        mage = create_hero('excel_r165', 1)
        recipient = create_hero('elite_soldier', 2)
        witness, recipient_block, mage_block = (create_hero('elite_soldier', 1) for _ in range(3))
        battle = self.make_board([(mage, 3, 3), (recipient, 8, 5), (witness, 3, 8),
                                  (recipient_block, 10, 5), (mage_block, 7, 3)],
                                 (mage, recipient, witness))
        return battle, mage, recipient, witness

    def movement_geometry_and_defenses(self):
        battle, mage, recipient, witness = self.geometry_board()
        recipient.shields = 2
        hp = recipient.current_hp
        self.assertGreater(battle.distance_between_units(mage, recipient), mage.targeting_range())
        cast = self.cast(mage, recipient)
        self.play(battle, cast)
        self.assertEqual((recipient.total_shields(), recipient.current_hp), (1, hp))
        self.assertEqual(mage.get_status('镜面移动').target_id, recipient.unit_id)
        self.assertEqual(recipient.position, core.Position(8, 5))
        mana = mage.current_mana, recipient.current_mana

        self.move(battle, mage, (4, 3), (5, 3), (6, 3))
        self.assertEqual((mage.position, recipient.position), (core.Position(6, 3), core.Position(9, 5)))
        self.assertEqual((recipient.normal_move_actions_used, recipient.normal_move_steps_used,
                          recipient.total_shields(), recipient.current_hp), (0, 0, 1, hp))
        self.assertEqual((mage.current_mana, recipient.current_mana), mana)
        first_end = recipient.position.to_dict()

        self.end(battle, mage)
        self.end(battle, recipient)
        self.move(battle, witness, (4, 8))
        self.assertEqual((witness.position, recipient.position), (core.Position(4, 8), core.Position(9, 5)))
        self.end(battle, witness)
        with self.assertRaises(core.ActionError):
            self.move(battle, mage, (7, 3))
        self.assertEqual((mage.position, recipient.position), (core.Position(6, 3), core.Position(9, 5)))
        mana = mage.current_mana, recipient.current_mana
        # The mirrored path preserves the diagonal step followed by a straight step.
        self.move(battle, mage, (7, 4), (7, 5))
        self.assertEqual((mage.position, recipient.position), (core.Position(7, 5), core.Position(10, 7)))
        self.assertEqual((recipient.normal_move_actions_used, recipient.normal_move_steps_used), (0, 0))
        self.assertEqual((mage.current_mana, recipient.current_mana), mana)

        defended, caster, immune, _ = self.geometry_board()
        immune.magic_immunity = True
        immune.shields = 1
        hp = immune.current_hp
        self.play(defended, self.cast(caster, immune))
        self.assertEqual(caster.get_skill('mirror_movement').uses_this_battle, 1)
        self.assertIsNone(caster.get_status('镜面移动'))
        self.assertEqual((immune.total_shields(), immune.current_hp), (1, hp))
        self.move(defended, caster, (4, 3))
        self.assertEqual(immune.position, core.Position(8, 5))
        atomic_json(Path('outcome.json'), dict(action=cast, actual_units=len(battle.all_units()),
            straight_stopped=first_end, mixed_direction=recipient.position.to_dict(),
            untouched_shields=immune.total_shields(), magic_immune_bound=False))

    def movement_owner_cycle(self):
        mage, ally = (create_hero(code, 1) for code in ('excel_r165', 'elite_soldier'))
        other = create_hero('elite_soldier', 2)
        battle = self.make_board([(mage, 4, 4), (other, 9, 4), (ally, 4, 8)], (mage, other, ally))
        cast = self.cast(mage, ally)
        skill = mage.get_skill('mirror_movement')

        def clock():
            status = mage.get_status('镜面移动')
            return skill.cooldown_remaining, status.duration if status else 0

        self.play(battle, cast)
        self.assertEqual(clock(), (4, 4))
        self.assertEqual(mage.get_status('镜面移动').target_id, ally.unit_id)
        history = []
        for remaining in (3, 2, 1, 0):
            self.end(battle, mage)
            self.assertEqual(clock(), (remaining, remaining))
            self.end(battle, other)
            self.assertEqual(clock(), (remaining, remaining))
            self.end(battle, ally)
            self.assertEqual(clock(), (remaining, remaining))
            self.assertIs(battle.current_turn_unit(), mage)
            history.append(clock())
            if remaining:
                with self.assertRaises(core.ActionError):
                    self.play(battle, cast)
                self.assertEqual(clock(), (remaining, remaining))
                self.assertEqual(skill.uses_this_battle, 1)
            if remaining == 1:
                self.move(battle, mage, (5, 4))
                self.assertEqual(ally.position, core.Position(5, 8))

        self.assertIsNone(mage.get_status('镜面移动'))
        self.move(battle, mage, (6, 4))
        self.assertEqual((mage.position, ally.position), (core.Position(6, 4), core.Position(5, 8)))
        self.play(battle, cast)
        self.assertEqual((clock(), skill.uses_this_battle), ((4, 4), 2))
        self.assertEqual(mage.get_status('镜面移动').target_id, ally.unit_id)
        atomic_json(Path('outcome.json'), dict(action=cast, actual_units=len(battle.all_units()),
            cooldown_and_link_by_owner_turn=history, after_expiry=ally.position.to_dict(),
            recast=clock(), skill_uses=skill.uses_this_battle))
