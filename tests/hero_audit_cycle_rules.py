"""Formal R198 movement resources and nested summon choices."""

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import PassiveEvasionSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.temple_archangel import HolySongSkill


class CycleRuleTests(GreatGodChoices):
    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def walk(self, battle, actor, x, y):
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=x, y=y))
        self.assertEqual(actor.position, core.Position(x, y))

    def attack(self, actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def summon(self, actor, kind, x, y):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=f'summon_{kind}', x=x, y=y)

    def children(self, battle, actor, kind):
        return [unit for unit in battle.all_units()
                if unit.summoner_id == actor.unit_id and unit.hero_code == f'{kind}_rider']

    def test_tricycle_earns_one_move_per_completed_attack_and_expires_on_its_next_turn(self):
        rider, foe, witness = (create_hero(code, side) for code, side in (
            ('excel_r198', 1), ('bard', 2), ('bard', 2)))
        foe.skills.append(PassiveEvasionSkill().bind(foe))
        battle = self.make_board([(rider, 1, 3), (foe, 7, 3), (witness, 6, 5)],
                                 (rider, foe, witness))
        rider.base_attack_actions_per_turn = 2
        rider.current_mana, foe.current_mana, witness.current_mana = 3, 1, 0
        foe.max_health = foe.current_hp = witness.max_health = witness.current_hp = 10
        foe.shields = 1
        self.assertEqual((rider.level, rider.attribute, rider.race, rider.role), (5, '雷', '机甲', '剑士'))
        self.assertEqual((rider.stat('attack'), rider.stat('defense'), rider.stat('speed'),
                          rider.targeting_range(), rider.max_mana()), (3, 4, 5, 1, 3))
        self.assertEqual(rider.normal_move_actions_per_turn(), 1)
        self.walk(battle, rider, 6, 3)
        self.assertEqual((rider.normal_move_actions_used, rider.normal_move_steps_used), (1, 5))
        self.assertEqual(rider.remaining_normal_move_distance(battle), 0)

        pierce = dict(type='skill', unit_id=rider.unit_id, skill_code='pierce',
                      cells=[dict(x=6, y=4), dict(x=6, y=5)])
        self.play(battle, pierce)
        self.assertLess(witness.current_hp, 10)
        self.assertEqual((rider.current_mana, rider.attacks_used, rider.normal_move_actions_per_turn()),
                         (1.5, 0, 1))
        self.assertEqual(rider.remaining_normal_move_distance(battle), 0)

        self.play(battle, self.attack(rider, foe))
        self.assertEqual((foe.current_hp, foe.total_shields()), (10, 0))
        self.assertEqual((rider.attacks_used, rider.normal_move_actions_per_turn(),
                          rider.normal_move_actions_used, rider.remaining_normal_move_distance(battle)),
                         (1, 2, 1, 5))
        self.walk(battle, rider, 6, 4)
        self.assertEqual(rider.remaining_normal_move_distance(battle), 0)

        battle.perform_action(self.attack(rider, foe))
        self.assertEqual(battle.pending_chain.current_unit_id(), foe.unit_id)
        self.assertEqual(rider.normal_move_actions_per_turn(), 2)
        self.play(battle, dict(type='chain_react', unit_id=foe.unit_id,
                               action_code='evasion', x=8, y=3))
        self.assertEqual((foe.position, foe.current_hp, foe.current_mana), (core.Position(8, 3), 10, 0.5))
        self.assertEqual((rider.attacks_used, rider.normal_move_actions_per_turn(),
                          rider.normal_move_actions_used, rider.remaining_normal_move_distance(battle)),
                         (2, 3, 2, 5))
        self.assertEqual((rider.get_skill('pierce').uses_this_turn, rider.current_mana), (1, 1.5))
        self.walk(battle, rider, 1, 4)
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=rider.unit_id, x=2, y=4))
        self.advance(battle, rider)
        self.assertEqual((rider.attacks_used, rider.normal_move_actions_per_turn(),
                          rider.normal_move_actions_used, rider.normal_move_steps_used),
                         (0, 1, 0, 0))

    def test_cycle_summons_use_legal_cells_independent_quotas_and_direct_lineage(self):
        rider, blocker, foe = (create_hero(code, side) for code, side in (
            ('excel_r198', 1), ('bard', 1), ('elite_soldier', 2)))
        battle = self.make_board([(rider, 5, 5), (blocker, 4, 5), (foe, 10, 5)], (rider, foe))
        rider.current_mana = 0
        battle.blocked_cells.add((5, 4))
        bike_skill = rider.get_skill('summon_bicycle')
        main = self.summon(rider, 'bicycle', 6, 5)
        later = self.summon(rider, 'bicycle', 5, 6)
        for x, y in ((5, 4), (4, 5), (7, 5)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.summon(rider, 'bicycle', x, y))
        self.assertEqual((bike_skill.uses_this_battle, bike_skill.cooldown_remaining, rider.current_mana),
                         (0, 0, 0))
        self.play(battle, main)
        first, = self.children(battle, rider, 'bicycle')
        self.assertEqual((first.player_id, first.position, first.turn_ready,
                          battle.unit_turn_slot_id(first)),
                         (1, core.Position(6, 5), False, rider.unit_id))
        self.assertEqual((first.stat('attack'), first.stat('defense'), first.stat('speed'),
                          first.targeting_range(), first.max_mana(), bike_skill.cooldown_remaining),
                         (3, 3, 5, 1, 0, 2))
        first_summon = self.summon(first, 'unicycle', 7, 5)
        with self.assertRaises(core.ActionError):
            battle.perform_action(first_summon)
        with self.assertRaises(core.ActionError):
            battle.perform_action(later)

        self.advance(battle, rider)
        self.assertTrue(first.turn_ready)
        self.assertEqual(bike_skill.cooldown_remaining, 1)
        with self.assertRaises(core.ActionError):
            battle.perform_action(later)
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.summon(first, 'unicycle', 8, 5))
        self.play(battle, first_summon)
        first_leaf, = self.children(battle, first, 'unicycle')
        self.assertEqual((first_leaf.player_id, first_leaf.position, first_leaf.turn_ready,
                          first_leaf.stat('attack'), first_leaf.stat('defense'), first_leaf.stat('speed'),
                          first_leaf.targeting_range(), first_leaf.max_mana(), first_leaf.skill_map(),
                          battle.unit_turn_slot_id(first_leaf)),
                         (1, core.Position(7, 5), False, 2, 3, 5, 1, 0, {}, rider.unit_id))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=first_leaf.unit_id, x=8, y=5))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.summon(first, 'unicycle', 6, 4))

        self.advance(battle, rider)
        self.assertEqual(bike_skill.cooldown_remaining, 0)
        self.assertTrue(first_leaf.turn_ready)
        self.play(battle, later)
        second, = [unit for unit in self.children(battle, rider, 'bicycle') if unit is not first]
        self.assertFalse(second.turn_ready)
        self.advance(battle, rider)
        self.assertTrue(second.turn_ready)
        first_skill = first.get_skill('summon_unicycle')
        second_skill = second.get_skill('summon_unicycle')
        self.play(battle, self.summon(first, 'unicycle', 6, 4))
        self.assertEqual((first_skill.uses_this_turn, second_skill.uses_this_turn), (1, 0))
        self.play(battle, self.summon(second, 'unicycle', 5, 7))
        second_leaf, = self.children(battle, second, 'unicycle')
        doomed = [unit.unit_id for unit in self.children(battle, first, 'unicycle')]
        self.assertEqual((len(doomed), first_skill.uses_this_turn, second_skill.uses_this_turn), (2, 1, 1))

        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), foe)
        foe.base_stats.attack = 10
        foe.base_stats.speed = 5
        foe.base_attack_actions_per_turn = 2
        self.walk(battle, foe, 6, 6)
        self.play(battle, self.attack(foe, first))
        self.assertNotIn(first.unit_id, battle.units)
        self.assertTrue(all(unit_id not in battle.units for unit_id in doomed))
        self.assertIn(second.unit_id, battle.units)
        self.assertIn(second_leaf.unit_id, battle.units)
        self.play(battle, self.attack(foe, rider))
        self.assertNotIn(rider.unit_id, battle.units)
        self.assertNotIn(second.unit_id, battle.units)
        self.assertNotIn(second_leaf.unit_id, battle.units)

    def test_bicycle_and_unicycle_reset_spent_moves_but_keep_other_usage(self):
        rider, first_foe, second_foe = (create_hero(code, side) for code, side in (
            ('excel_r198', 1), ('bard', 2), ('bard', 2)))
        battle = self.make_board([(rider, 2, 3), (first_foe, 9, 3), (second_foe, 9, 5)],
                                 (rider, first_foe, second_foe))
        rider.current_mana = 0
        self.play(battle, self.summon(rider, 'bicycle', 3, 3))
        bicycle, = self.children(battle, rider, 'bicycle')
        self.advance(battle, rider)
        self.play(battle, self.summon(bicycle, 'unicycle', 3, 4))
        unicycle, = self.children(battle, bicycle, 'unicycle')
        first_foe.max_health = first_foe.current_hp = 10
        first_foe.shields = 1

        self.walk(battle, bicycle, 8, 3)
        self.assertEqual((bicycle.normal_move_actions_used, bicycle.normal_move_steps_used,
                          bicycle.remaining_normal_move_distance(battle)), (1, 5, 0))
        self.play(battle, self.attack(bicycle, first_foe))
        self.assertEqual((first_foe.current_hp, first_foe.total_shields()), (10, 0))
        self.assertEqual((bicycle.move_used, bicycle.normal_move_actions_used,
                          bicycle.normal_move_steps_used, bicycle.remaining_normal_move_distance(battle),
                          bicycle.attacks_used, bicycle.get_skill('summon_unicycle').uses_this_turn),
                         (False, 0, 0, 5, 1, 1))
        self.walk(battle, bicycle, 3, 3)

        self.advance(battle, rider)
        self.assertTrue(unicycle.turn_ready)
        second_foe.max_health = second_foe.current_hp = 10
        self.walk(battle, unicycle, 8, 4)
        self.assertEqual((unicycle.normal_move_actions_used, unicycle.normal_move_steps_used,
                          unicycle.remaining_normal_move_distance(battle)), (1, 5, 0))
        self.play(battle, self.attack(unicycle, second_foe))
        self.assertLess(second_foe.current_hp, 10)
        self.assertEqual((unicycle.move_used, unicycle.normal_move_actions_used,
                          unicycle.normal_move_steps_used, unicycle.remaining_normal_move_distance(battle),
                          unicycle.attacks_used), (False, 0, 0, 5, 1))
        self.walk(battle, unicycle, 3, 4)
        self.assertEqual(unicycle.remaining_normal_move_distance(battle), 0)

    def test_free_independent_basic_attack_earns_the_same_extra_move(self):
        rider, kiku, attacker, witness = (create_hero(code, side) for code, side in (
            ('excel_r198', 1), ('excel_r379', 1), ('elite_soldier', 2), ('bard', 2)))
        battle = self.make_board([(rider, 1, 3), (kiku, 7, 4), (attacker, 7, 3), (witness, 12, 6)],
                                 (attacker, rider, kiku, witness))
        kiku.current_hp = 0.25
        kiku.current_mana = attacker.current_mana = 0
        attacker.base_stats.attack, attacker.base_stats.defense = 10, 2
        attacker.max_health = attacker.current_hp = 10
        self.assertIs(battle.current_turn_unit(), attacker)
        self.assertIsNone(rider.get_status('菊之遗击'))
        self.play(battle, self.attack(attacker, kiku))
        self.assertNotIn(kiku.unit_id, battle.units)
        self.assertIsNotNone(rider.get_status('菊之遗击'))
        self.assertIn(witness.unit_id, battle.units)

        self.advance(battle, rider)
        attacker.current_mana = 0
        self.walk(battle, rider, 6, 3)
        self.assertEqual((rider.attacks_used, rider.normal_move_actions_used,
                          rider.normal_move_actions_per_turn(), rider.remaining_normal_move_distance(battle)),
                         (0, 1, 1, 0))
        legacy = dict(self.attack(rider, attacker), attack_variant='kiku_legacy')
        self.assertEqual(battle.build_queued_action(legacy).payload['attack_cost'], 0)
        self.play(battle, legacy)
        self.assertEqual(attacker.current_hp, 9)
        self.assertEqual(rider.attacks_used, 0)
        self.assertEqual((rider.normal_move_actions_used, rider.normal_move_actions_per_turn(),
                          rider.remaining_normal_move_distance(battle)), (1, 2, 5))
        self.walk(battle, rider, 6, 4)
        self.assertEqual(rider.remaining_normal_move_distance(battle), 0)
        self.play(battle, self.attack(rider, attacker))
        self.assertEqual((attacker.current_hp, rider.attacks_used, rider.normal_move_actions_per_turn(),
                          rider.remaining_normal_move_distance(battle)), (8, 1, 3, 5))
        self.walk(battle, rider, 1, 4)

    def test_both_children_attacking_before_moving_keep_exactly_one_move(self):
        rider, near, lower = (create_hero(code, side) for code, side in (
            ('excel_r198', 1), ('bard', 2), ('bard', 2)))
        battle = self.make_board([(rider, 4, 4), (near, 6, 4), (lower, 6, 5)], (rider, near, lower))
        self.play(battle, self.summon(rider, 'bicycle', 5, 4))
        bicycle, = self.children(battle, rider, 'bicycle')
        self.advance(battle, rider)
        self.play(battle, self.summon(bicycle, 'unicycle', 5, 5))
        unicycle, = self.children(battle, bicycle, 'unicycle')
        self.advance(battle, rider)

        for child, target, landing, further in (
            (bicycle, near, (10, 1), (11, 1)),
            (unicycle, lower, (10, 7), (11, 7)),
        ):
            with self.subTest(child=child.hero_code):
                target.current_hp = target.max_health = 10
                target.current_mana = 0
                self.assertEqual((child.normal_move_actions_used, child.normal_move_steps_used,
                                  child.normal_move_actions_per_turn()), (0, 0, 1))
                self.play(battle, self.attack(child, target))
                self.assertLess(target.current_hp, 10)
                self.assertEqual((child.attacks_used, child.normal_move_actions_used, child.normal_move_steps_used,
                                  child.normal_move_actions_per_turn(), child.remaining_normal_move_distance(battle)),
                                 (1, 0, 0, 1, 5))
                self.walk(battle, child, *landing)
                self.assertEqual((child.normal_move_actions_used, child.normal_move_steps_used,
                                  child.remaining_normal_move_distance(battle)), (1, 5, 0))
                with self.assertRaises(core.ActionError):
                    battle.perform_action(dict(type='move', unit_id=child.unit_id, x=further[0], y=further[1]))

    def test_refreshing_attacks_does_not_consume_earned_movement(self):
        rider, enemy = create_hero('excel_r198', 1), create_hero('bard', 2)
        rider.skills.append(HolySongSkill().bind(rider))
        battle = self.make_board([(rider, 2, 5), (enemy, 4, 5)], (rider, enemy))
        enemy.current_hp = enemy.max_health = 10
        enemy.current_mana = 0
        self.walk(battle, rider, 3, 5)
        self.play(battle, self.attack(rider, enemy))
        self.assertEqual((rider.attacks_used, rider.normal_move_actions_per_turn(),
                          rider.normal_move_actions_used), (1, 2, 1))
        # The fixture grants a real skill so the quota can be refreshed during
        # the rider's own turn without starting a different unit's turn.
        self.play(battle, dict(type='skill', unit_id=rider.unit_id, skill_code='holy_song',
                               target_unit_id=rider.unit_id))
        self.assertEqual((rider.attacks_used, rider.normal_move_actions_per_turn(),
                          rider.normal_move_actions_used), (0, 2, 1))
        self.play(battle, self.attack(rider, enemy))
        self.assertEqual((rider.attacks_used, rider.normal_move_actions_per_turn(),
                          rider.normal_move_actions_used), (1, 3, 1))
        self.walk(battle, rider, 3, 4)
        self.walk(battle, rider, 3, 3)
