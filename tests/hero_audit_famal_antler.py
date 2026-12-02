"""法玛尔鹿角的正式结算与标准 AI 对照。"""

import random
from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


ANTLER = 'famal_antler'


class FamalAntlerAudit(GreatGodChoices):
    @staticmethod
    def square(left, top):
        return tuple((x, y) for y in (top, top + 1) for x in (left, left + 1))

    @staticmethod
    def cast(actor, cells):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=ANTLER,
                    cells=[dict(x=x, y=y) for x, y in cells])

    def use(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def allocate(self, battle, actor, option='5,3,4'):
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('required_option_selection', actor.unit_id))
        self.assertIn(option, prompt['options'])
        self.use(battle, dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=option))
        self.assertIs(battle.current_turn_unit(), actor)

    def small_board(self, pieces):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=10, height=8)
        battle.record_live_visual_events = False
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit, _, _ in pieces])
        battle.start_battle()
        actor = pieces[0][0]
        self.allocate(battle, actor)
        actor.max_health, actor.current_hp, actor.current_mana = 5, 1, 0
        return battle

    def profitable_cast_with_standard_ai(self):
        actor = create_hero('excel_r163', 1)
        ally = create_hero('elite_soldier', 1)
        enemies = [create_hero('bard', 2) for _ in range(4)]
        area = self.square(9, 5)
        pieces = [(actor, 5, 5), (ally, 8, 4),
                  *((unit, x, y) for unit, (x, y) in zip(enemies, area))]
        battle = self.make_board(pieces, (actor, *enemies))
        self.allocate(battle, actor)
        self.assertEqual(len(battle.all_units()), 30)
        actor.max_health, actor.current_hp, actor.current_mana = 5, 1, 0
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        for enemy in enemies:
            enemy.current_hp = 0.25
            enemy.base_stats.defense = 4
        enemies[0].shields = 1
        ally_hp = ally.current_hp
        outside = next(unit for unit in battle.enemy_units(1) if unit not in enemies)
        outside_hp = outside.current_hp

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            covered = {(cell['x'], cell['y']) for cell in action['cells']}
            self.assertEqual(covered, set(area))
            self.use(board, action)
            self.assertTrue(all(enemy.unit_id not in board.units for enemy in enemies))
            self.assertEqual(board.get_unit(ally.unit_id).current_hp, ally_hp)
            self.assertEqual(board.get_unit(outside.unit_id).current_hp, outside_hp)
            skill = source.get_skill(ANTLER)
            self.assertEqual((source.current_hp, source.current_mana, skill.uses_this_battle,
                              skill.cooldown_remaining), (2, 0, 1, 4))
            return dict(hit_count=len(enemies), healed=source.current_hp - 1, mana=source.current_mana,
                        cooldown=skill.cooldown_remaining, ally_hp=ally_hp, outside_hp=outside_hp)

        self.compare(battle, actor, '零魔、四名残血敌军同处远程2×2，另一方向会覆盖友军',
                     self.cast(actor, area), play)

    def range_defenses_and_four_owner_turns(self):
        actor = create_hero('excel_r163', 1)
        shielded, immune, outsider = (create_hero('bard', 2) for _ in range(3))
        ally = create_hero('elite_soldier', 1)
        battle = self.small_board([(actor, 2, 3), (shielded, 6, 3), (ally, 7, 3),
                                   (immune, 7, 4), (outsider, 8, 4)])
        self.assertEqual((actor.stat('attack'), actor.targeting_range()), (5, 4))
        for unit in (shielded, immune, ally, outsider):
            unit.max_health = unit.current_hp = 6
            unit.base_stats.defense = 4
        shielded.base_stats.defense = 5
        shielded.shields = immune.shields = 1
        immune.magic_immunity = True
        area = self.square(6, 3)
        action = self.cast(actor, area)
        self.assertEqual(battle.unit_distance_to_cell(actor, core.Position(6, 3)), 4)
        self.assertEqual(battle.unit_distance_to_cell(actor, core.Position(7, 3)), 5)
        for wrong in (self.square(7, 3), area[:3], (area[0], area[0], *area[2:])):
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.cast(actor, wrong))
        skill = actor.get_skill(ANTLER)
        self.assertEqual((actor.current_mana, skill.uses_this_battle, skill.cooldown_remaining), (0, 0, 0))
        self.use(battle, action)
        self.assertEqual((shielded.current_hp, shielded.total_shields()), (5.5, 0))
        self.assertEqual((immune.current_hp, immune.total_shields()), (6, 1))
        self.assertEqual((ally.current_hp, outsider.current_hp, actor.current_hp), (5, 6, 1.5))
        self.assertEqual((actor.current_mana, skill.uses_this_battle, skill.cooldown_remaining), (0, 1, 4))
        with self.assertRaisesRegex(core.ActionError, '冷却'):
            battle.perform_action(action)

        cooldowns = []
        for remaining in (3, 2, 1, 0):
            for next_unit in (shielded, ally, immune, outsider):
                self.use(battle, {'type': 'end_turn'})
                self.assertIs(battle.current_turn_unit(), next_unit)
                self.assertEqual(skill.cooldown_remaining, remaining)
            battle.perform_action({'type': 'end_turn'})
            self.allocate(battle, actor)
            self.assertEqual(skill.cooldown_remaining, remaining)
            cooldowns.append(remaining)
            if remaining:
                with self.assertRaisesRegex(core.ActionError, '冷却'):
                    battle.perform_action(action)
        before = shielded.current_hp, ally.current_hp, immune.current_hp, actor.current_hp
        self.use(battle, action)
        self.assertEqual((skill.uses_this_battle, skill.cooldown_remaining, actor.current_mana), (2, 4, 0))
        self.assertEqual((shielded.current_hp, ally.current_hp, immune.current_hp, actor.current_hp),
                         (before[0] - 0.5, before[1] - 1, before[2], before[3] + 0.5))
        atomic_json(Path('outcome.json'), dict(after_owner_turns=cooldowns, actual_recast=action,
                    spell_uses=skill.uses_this_battle, ally_hp=ally.current_hp, immune_hp=immune.current_hp,
                    shielded_hp=shielded.current_hp, original_outsider_hp=outsider.current_hp))

    def target_can_evade_the_original_area(self):
        actor, evader, witness = (create_hero('excel_r163', 1), create_hero('excel_r162', 2), create_hero('bard', 2))
        battle = self.small_board([(actor, 2, 3), (evader, 6, 3), (witness, 7, 4)])
        for unit in (evader, witness):
            unit.max_health = unit.current_hp = 5
            unit.base_stats.defense = 4
        evader.current_mana = 1
        action = self.cast(actor, self.square(6, 3))
        battle.perform_action(action)
        for _ in range(8):
            window = battle.pending_chain
            if window is None or window.current_unit_id() == evader.unit_id:
                break
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), evader.unit_id)
        queued = battle.pending_chain.queued_action
        self.assertEqual((queued.action_type, queued.payload.get('effect_code'), queued.target_unit_ids),
                         ('skill_effect', 'famal_antler_hit', [evader.unit_id]))
        self.assertEqual(evader.current_hp, 5)
        leave = dict(type='chain_react', action_code='evasion', unit_id=evader.unit_id, x=6, y=2)
        self.use(battle, leave)
        self.assertEqual((evader.position, evader.current_mana), (core.Position(6, 2), 0.5))
        atomic_json(Path('outcome.json'), dict(action=action, reaction=leave,
                    evader_hp=evader.current_hp, witness_hp=witness.current_hp, famal_hp=actor.current_hp))
        self.assertEqual((evader.current_hp, witness.current_hp, actor.current_hp), (5, 4, 1.25))

    def multi_cell_recipient_increases_damage_but_heals_once(self):
        actor = create_hero('excel_r163', 1)
        large, single = (create_hero('bard', 2) for _ in range(2))
        large.set_footprint_offsets(((0, 0), (1, 0)))
        battle = self.small_board([(actor, 2, 3), (large, 6, 3), (single, 6, 4)])
        for unit in (large, single):
            unit.max_health = unit.current_hp = 5
            unit.base_stats.defense = 5
        cells = self.square(6, 3)
        positions = [core.Position(x, y) for x, y in cells]
        self.assertEqual(tuple(battle.unit_hit_count_for_cells(unit, positions) for unit in (large, single)), (2, 1))
        action = self.cast(actor, cells)
        self.use(battle, action)
        atomic_json(Path('outcome.json'), dict(action=action, large_hp=large.current_hp,
                    single_hp=single.current_hp, famal_hp=actor.current_hp))
        self.assertEqual((large.current_hp, single.current_hp, actor.current_hp), (4, 4.5, 1.5))

    def only_board_edge_can_clip_the_rectangle(self):
        actor, target, outside = create_hero('excel_r163', 1), create_hero('bard', 2), create_hero('elite_soldier', 2)
        battle = self.small_board([(actor, 2, 3), (target, 0, 3), (outside, 1, 4)])
        for unit in (target, outside):
            unit.max_health = unit.current_hp = 5
            unit.base_stats.defense = 4
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.cast(actor, ((1, 3), (1, 4))))
        self.assertEqual((target.current_hp, outside.current_hp, actor.current_hp), (5, 5, 1))
        action = self.cast(actor, ((0, 3), (0, 4)))
        skill = actor.get_skill(ANTLER)
        self.assertTrue(skill.can_use(battle, actor, action)[0])
        self.use(battle, action)
        self.assertEqual((target.current_hp, outside.current_hp, actor.current_hp), (4, 5, 1.25))
        atomic_json(Path('outcome.json'), dict(action=action, hit=target.unit_id, target_hp=target.current_hp,
                    excluded=outside.unit_id, outside_hp=outside.current_hp, famal_hp=actor.current_hp))
