"""Separate enemy skill damage from attached effects and attack completion."""

from pathlib import Path
from types import SimpleNamespace

from hero_audit_mana_guard import ManaGuardAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class ManaMessengerInteractions(ManaGuardAudit):
    def only_damage_applies_from_mixed_spears(self):
        actor = create_hero('excel_r150', 1)
        enemy = create_hero('excel_r151', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 6, 5)], (enemy, actor))
        actor.current_hp = actor.max_health = 12
        actor.current_mana = 3
        actor.shields = 1
        enemy.base_stats.attack = 5
        payload = dict(type='skill', unit_id=enemy.unit_id, target_unit_id=actor.unit_id)
        battle.perform_action(payload | {'skill_code': 'red_spear'})
        self.settle(battle)
        after_red = (actor.current_hp, actor.current_mana)
        actor.shields = 0
        battle.perform_action(payload | {'skill_code': 'cursed_gold_spear'})
        self.settle(battle)
        reported_heal_lock = any('被金枪命中，不能回血' in line for line in battle.logs)
        atomic_json(Path('outcome.json'), dict(red_hp=after_red[0], red_mana=after_red[1],
            gold_hp=actor.current_hp, gold_prevents_healing=actor.cannot_heal,
            incorrectly_reported_gold_lock=reported_heal_lock))
        self.assertEqual(after_red, (11, 3))
        self.assertEqual(actor.current_hp, 10)
        self.assertFalse(actor.cannot_heal)
        self.assertFalse(reported_heal_lock)

    def evaded_hostile_attempt_recovers_up_to_the_mana_cap(self):
        actor = create_hero('excel_r150', 1)
        enemy = create_hero('excel_r145', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 6, 5)], (actor, enemy))
        actor.current_mana = actor.max_mana() - 0.5
        before = enemy.current_hp
        battle.perform_action(self.strike(actor, enemy))
        self.assertEqual(battle.pending_chain.current_unit_id(), enemy.unit_id)
        battle.perform_action(dict(type='chain_react', unit_id=enemy.unit_id, action_code='evasion', x=6, y=6))
        self.settle(battle)
        self.assertEqual((enemy.position, enemy.current_hp), (core.Position(6, 6), before))
        self.assertEqual(actor.current_mana, actor.max_mana())
        self.assertEqual(actor.attacks_used, 1)

    def shared_pierce_fires_when_native_skill_is_unaffordable(self):
        actor = create_hero('excel_r150', 1)
        first, second, decoy = (create_hero('elite_soldier', 2) for _ in range(3))
        swords = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        battle = self.make_board([(actor, 5, 5), (first, 6, 5), (second, 7, 5), (decoy, 4, 5),
                                 *((unit, 2 + index * 3, 9) for index, unit in enumerate(swords))],
                                 (actor, first, second, decoy, *swords))
        roster = [SimpleNamespace(code=unit.hero_code) for unit in swords]
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                for unit in swords}
        inactive, active = (
            next(entry for entry in synergy_counts(group, tags)
                 if (entry['category'], entry['name']) == ('role', '剑士'))
            for group in (roster[:2], roster))
        self.assertEqual((inactive['tier'], active['tier']), (0, 1))
        code = 'chess_synergy_pierce'
        self.assertNotIn(code, actor.skill_map())
        self.assertNotEqual(actor.role, '剑士')
        field = SynergyField({1: [active]})
        battle.add_field_effect(field)
        field.apply_initial(battle)
        self.assertIn(code, actor.skill_map())
        self.assertNotIn(code, first.skill_map())
        decoy.current_hp = decoy.max_health = 12
        actor.current_mana = 0
        battle.perform_action(self.strike(actor, decoy))
        self.settle(battle)
        self.assertEqual((actor.current_mana, actor.attacks_used), (1, 1))
        self.assertFalse(actor.get_skill('large_pierce').can_use(battle, actor)[0])
        for enemy in (first, second):
            enemy.current_hp = 0.25
            enemy.base_stats.defense = 1
        control = dict(type='skill', unit_id=actor.unit_id, skill_code=code,
                       cells=[first.position.to_dict(), second.position.to_dict()])

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            skill = source.get_skill(code)
            board.perform_action(action)
            self.settle(board)
            self.assertNotIn(first.unit_id, board.units)
            self.assertNotIn(second.unit_id, board.units)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1, 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            board.perform_action({'type': 'end_turn'})
            self.advance(board, source)
            self.assertTrue(skill.can_use(board, source, control)[0])
            return dict(kills=2, mana=source.current_mana)

        self.compare(battle, actor, '大穿刺魔量不足，剑士羁绊的免费穿刺可以击破两敌', control, play)

    def spear_followups_work_on_an_ordinary_recipient(self):
        guard = create_hero('excel_r150', 1)
        ally = create_hero('bard', 1)
        enemy = create_hero('excel_r151', 2)
        battle = self.make_board([(guard, 5, 5), (ally, 6, 6), (enemy, 6, 5)], (enemy, guard, ally))
        enemy.base_stats.attack = 5
        for unit in (guard, ally):
            unit.current_hp, unit.max_health = 10, 12
            unit.current_mana = 3
            unit.base_stats.defense = 4
        for code in ('red_spear', 'cursed_gold_spear'):
            action = next(option for option in battle.action_snapshot_for(enemy)['actions'] if option.get('code') == code)
            candidates = ai.build_skill_candidates(battle, enemy, action, ai.difficulty_profile('standard'),
                                                   instant_only=False)
            values = {candidate.payload['target_unit_id']: candidate.score for candidate in candidates}
            self.assertGreater(values[ally.unit_id], values[guard.unit_id])
        ally.shields = 1
        cast = dict(type='skill', unit_id=enemy.unit_id, target_unit_id=ally.unit_id)
        battle.perform_action(cast | {'skill_code': 'red_spear'})
        self.settle(battle)
        self.assertEqual((ally.current_hp, ally.current_mana, ally.total_shields()), (9, 0, 0))
        ally.dodge_charges = 1
        battle.perform_action(cast | {'skill_code': 'cursed_gold_spear'})
        self.settle(battle)
        self.assertEqual((ally.current_hp, ally.dodge_charges), (8, 1))
        self.assertTrue(ally.cannot_heal)
