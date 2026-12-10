"""Formal direct targeting and defense boundaries for R165 mirror movement."""

from pathlib import Path

from hero_audit_mirror_movement import MirrorMovementAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StealthSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MirrorTargetingAudit(MirrorMovementAudit):
    def hidden_enemy_is_rejected_without_spending_the_link(self):
        mage = create_hero('excel_r165', 1)
        hidden, visible = (create_hero('elite_soldier', 2) for _ in range(2))
        hidden.skills.append(StealthSkill().bind(hidden))
        battle = self.make_board([(mage, 3, 3), (hidden, 9, 5), (visible, 11, 5)],
                                 (hidden, mage, visible))
        hidden.current_mana = 2
        self.play(battle, dict(type='skill', unit_id=hidden.unit_id, skill_code='stealth'))
        self.assertTrue(hidden.is_stealthed())
        self.end(battle, hidden)

        link = mage.get_skill('mirror_movement')
        preview_targets = link.preview(battle, mage)['target_unit_ids']
        self.assertNotIn(hidden.unit_id, preview_targets)
        self.assertIn(visible.unit_id, preview_targets)
        hidden_before = (hidden.position, hidden.current_hp, hidden.total_shields())
        mage_mana = mage.current_mana
        rejected = self.cast(mage, hidden)
        with self.assertRaises(core.ActionError):
            battle.perform_action(rejected)
        self.assertIsNone(battle.pending_chain)
        self.assertIsNone(mage.get_status('镜面移动'))
        self.assertEqual((link.uses_this_battle, link.cooldown_remaining, mage.current_mana),
                         (0, 0, mage_mana))

        accepted = self.cast(mage, visible)
        self.play(battle, accepted)
        self.assertEqual(mage.get_status('镜面移动').target_id, visible.unit_id)
        self.assertEqual((link.uses_this_battle, link.cooldown_remaining), (1, 4))
        self.move(battle, mage, (4, 3))
        self.assertEqual(visible.position, core.Position(12, 5))
        self.assertTrue(hidden.is_stealthed())
        self.assertEqual((hidden.position, hidden.current_hp, hidden.total_shields()), hidden_before)
        atomic_json(Path('outcome.json'), dict(rejected_hidden=rejected, accepted_visible=accepted,
                    hidden=hidden.position.to_dict(), visible=visible.position.to_dict(),
                    cooldown=link.cooldown_remaining, uses=link.uses_this_battle))

    def piercing_bind_and_later_pull_have_real_defense_windows(self):
        def prepare():
            mage = create_hero('excel_r165', 1)
            recipient = create_hero('excel_r164', 2)
            battle = self.make_board([(mage, 3, 3), (recipient, 8, 5)], (mage, recipient))
            battle.blocked_cells.add((9, 4))
            recipient.shields, recipient.current_mana = 2, 1
            hp = recipient.current_hp
            cast = self.cast(mage, recipient)
            battle.perform_action(cast)
            initial = battle.pending_chain
            self.assertIsNotNone(initial)
            self.assertEqual(initial.queued_action.payload.get('skill_code'), 'mirror_movement')
            self.assertEqual(initial.current_unit_id(), recipient.unit_id)
            self.assertIn('evasion', [item.action_code for item in initial.options_by_unit[recipient.unit_id]])
            self.assertEqual((recipient.current_hp, recipient.total_shields()), (hp, 2))
            self.assertIsNone(mage.get_status('镜面移动'))
            self.settle(battle)
            self.assertEqual((recipient.current_hp, recipient.total_shields()), (hp, 1))
            self.assertEqual(mage.get_status('镜面移动').target_id, recipient.unit_id)

            movement = dict(type='move', unit_id=mage.unit_id, path=[dict(x=4, y=3)])
            battle.perform_action(movement)
            follow = battle.pending_chain
            self.assertIsNotNone(follow)
            self.assertEqual(follow.queued_action.payload.get('effect_code'), 'mirror_movement_follow')
            self.assertEqual(follow.current_unit_id(), recipient.unit_id)
            self.assertIn('evasion', [item.action_code for item in follow.options_by_unit[recipient.unit_id]])
            self.assertEqual((mage.position, recipient.position), (core.Position(4, 3), core.Position(8, 5)))
            return battle, mage, recipient, hp, cast, movement

        skipped, _, pulled, hp, cast, movement = prepare()
        self.settle(skipped)
        self.assertEqual((pulled.position, pulled.current_hp, pulled.current_mana, pulled.total_shields()),
                         (core.Position(9, 5), hp, 1, 1))
        self.assertEqual(pulled.normal_move_actions_used, 0)

        defended, mage, recipient, hp, _, _ = prepare()
        evade = dict(type='chain_react', unit_id=recipient.unit_id, action_code='evasion', x=8, y=4)
        self.play(defended, evade)
        self.assertEqual((recipient.position, recipient.current_hp, recipient.current_mana,
                          recipient.total_shields(), recipient.get_skill('evasion').uses_this_battle),
                         (core.Position(8, 4), hp, 0.5, 1, 1))
        self.assertEqual(recipient.normal_move_actions_used, 0)
        self.assertEqual(mage.get_status('镜面移动').target_id, recipient.unit_id)
        self.assertIsNone(defended.pending_chain)
        self.assertFalse(defended.pending_followup_actions)
        atomic_json(Path('outcome.json'), dict(cast=cast, movement=movement, evasion=evade,
                    skip_landing=pulled.position.to_dict(), evasion_landing=recipient.position.to_dict(),
                    shield_after=recipient.total_shields(), hp_after=recipient.current_hp))
