"""Formal R165 native spell defenses and payment boundaries."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MirrorNativeLimits(MirrorCommonAudit):
    def mirrored_response_requires_damage_and_enough_mana_to_copy(self):
        mage, enemy = (create_hero('excel_r165', side) for side in (1, 2))
        battle = self.make_board([(mage, 5, 5), (enemy, 8, 5)], (enemy, mage))
        mage.max_health = mage.current_hp = 8
        mage.current_mana = 1
        binding = self.skill(enemy, 'mirror_movement', target_unit_id=mage.unit_id)
        battle.perform_action(binding)
        if battle.pending_chain is not None:
            self.assertNotIn('mirror_reaction', [item.action_code for item in
                             battle.pending_chain.options_by_unit.get(mage.unit_id, [])])
        self.settle(battle)
        self.assertEqual((enemy.get_status('镜面移动').target_id, mage.current_hp), (mage.unit_id, 8))

        incoming = self.skill(enemy, 'remote_dragon_breath', cells=[dict(x=x, y=y) for x in (4, 5) for y in (4, 5)])
        battle.perform_action(incoming)
        self.assertIsNotNone(battle.pending_chain)
        options = {opt.action_code for opt in battle.pending_chain.options_by_unit[mage.unit_id]}
        self.assertIn('light_wall', options)
        self.assertNotIn('mirror_reaction', options)
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='chain_react', unit_id=mage.unit_id, action_code='mirror_reaction',
                                       copied_payload=dict(cells=[dict(x=x, y=y) for x in (8, 9) for y in (4, 5)])))
        self.settle(battle)
        self.assertLess(mage.current_hp, 8)
        self.assertEqual((mage.current_mana, mage.get_skill('mirror_reaction').uses_this_battle), (1, 0))
        atomic_json(Path('outcome.json'), dict(nondamage=binding, damaging=incoming, options=sorted(options),
                    mage_hp=mage.current_hp, mage_mana=mage.current_mana))

    def breath_respects_defenses_and_two_uses_then_resets(self):
        mage, shielded, immune, off_board = (create_hero(code, side) for code, side in
                        (('excel_r165', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        battle = self.make_board([(mage, 3, 5), (shielded, 0, 4), (immune, 0, 5), (off_board, 8, 5)],
                                 (mage, shielded))
        mage.base_stats.mana = mage.current_mana = 6
        shielded.max_health = shielded.current_hp = 8
        immune.magic_immunity = True
        shielded.shields = immune.shields = 1
        immune_hp, outside_hp = immune.current_hp, off_board.current_hp
        skill = mage.get_skill('remote_dragon_breath')
        cast = self.skill(mage, skill.code, cells=[dict(x=0, y=4), dict(x=0, y=5)])
        remote = self.skill(mage, skill.code, cells=[dict(x=x, y=y) for x in (8, 9) for y in (4, 5)])
        with self.assertRaises(core.ActionError):
            battle.perform_action(remote)
        self.assertEqual((mage.current_mana, skill.uses_this_turn), (6, 0))
        self.play(battle, cast)
        self.assertEqual((shielded.current_hp, shielded.total_shields(), mage.current_mana), (8, 0, 4))
        self.assertEqual((immune.current_hp, immune.total_shields()), (immune_hp, 1))
        loss = battle.damage_rule.calculate_damage(mage.stat('attack'), shielded.stat('defense'))
        self.assertGreater(loss, 0)
        self.play(battle, cast)
        self.assertEqual((shielded.current_hp, mage.current_mana, skill.uses_this_turn), (8 - loss, 2, 2))
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)
        self.assertEqual((shielded.current_hp, mage.current_mana, off_board.current_hp), (8 - loss, 2, outside_hp))
        self.advance(battle, mage)
        self.assertEqual(skill.uses_this_turn, 0)
        self.play(battle, cast)
        self.assertEqual((shielded.current_hp, mage.current_mana, immune.current_hp, off_board.current_hp),
                         (8 - 2 * loss, 0, immune_hp, outside_hp))
        atomic_json(Path('outcome.json'), dict(edge=cast, far_rejected=remote, damage=loss, spent=6))

    def wall_charges_one_per_actual_target_and_checks_a_valid_line(self):
        mage, first, second, enemy, extra = (create_hero(code, side) for code, side in
                          (('excel_r165', 1), ('elite_soldier', 1), ('elite_soldier', 1),
                           ('excel_r164', 2), ('elite_soldier', 1)))
        battle = self.make_board([(mage, 5, 3), (first, 5, 4), (second, 6, 4), (enemy, 7, 4), (extra, 4, 4)],
                                 (enemy, mage))
        for unit in (first, second, extra):
            unit.current_hp, unit.current_mana = 0.25, 0
        mage.current_mana = 2
        enemy.base_stats.attack = 10
        pierce = self.skill(enemy, 'pierce', cells=[dict(x=x, y=4) for x in (6, 5)])
        battle.perform_action(pierce)
        self.assertEqual(battle.pending_chain.current_unit_id(), mage.unit_id)
        control = dict(type='chain_react', unit_id=mage.unit_id, action_code='light_wall',
                       target_unit_ids=[unit.unit_id for unit in (first, second)])
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(control, target_unit_ids=[first.unit_id, extra.unit_id]))
        self.assertEqual(mage.current_mana, 2)
        self.play(battle, control)
        self.assertEqual(mage.current_mana, 0)
        self.assertEqual([(unit.current_hp, unit.total_shields()) for unit in (first, second, extra)],
                         [(0.25, 0), (0.25, 0), (0.25, 0)])
        atomic_json(Path('outcome.json'), dict(incoming=pierce, protection=control, mana_after=mage.current_mana))

    def wall_shield_expires_after_the_protected_unit_evades(self):
        mage, ally, enemy = (create_hero(code, side) for code, side in
                            (('excel_r165', 1), ('excel_r164', 1), ('excel_r165', 2)))
        battle = self.make_board([(mage, 5, 5), (ally, 7, 5), (enemy, 10, 5)], (enemy, mage, ally))
        mage.current_mana, ally.current_mana = 1, 1
        incoming = self.skill(enemy, 'remote_dragon_breath', cells=[dict(x=x, y=y) for x in (7, 8) for y in (5, 6)])
        battle.perform_action(incoming)
        self.assertEqual(battle.pending_chain.current_unit_id(), ally.unit_id)
        roll = dict(type='chain_react', unit_id=ally.unit_id, action_code='evasion', x=7, y=4)
        battle.perform_action(roll)
        self.assertEqual(battle.pending_chain.current_unit_id(), mage.unit_id)
        wall = dict(type='chain_react', unit_id=mage.unit_id, action_code='light_wall', target_unit_ids=[ally.unit_id])
        hp = ally.current_hp
        self.play(battle, wall)
        self.assertEqual((ally.position, ally.current_hp, ally.total_shields(), mage.current_mana),
                         (core.Position(7, 4), hp, 0, 0))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, evasion=roll, shield=wall, final_ally_hp=hp))
