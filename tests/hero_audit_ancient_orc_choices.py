"""R201 complete standard and formal manual choices on signed 30-unit boards."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.ancient_orc import AncientOrcRoarField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json

Position = core.Position


class AncientOrcChoices(MirrorCommonAudit):
    def board(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.chess_rng = random.Random(seed)
        battle.fast_ai_simulation = False
        battle.record_live_visual_events = False
        for unit, x, y in pieces:
            battle.add_unit(unit, Position(x, y))
        for index in range(30 - len(battle.all_units())):
            battle.add_unit(create_hero('bard', 1), Position(1 + index % 13, 12 + index // 13))
        battle.configure_turn_order([unit.unit_id for unit in order])
        battle.start_battle()
        self.assertEqual(len(battle.all_units()), 30)
        return battle

    @staticmethod
    def choice(world):
        action, _ = ai.choose_turn_bundle_action(world, world.current_turn_bundle_units(), 'standard')
        return action

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(actor, cell):
        return dict(type='move', unit_id=actor.unit_id, **cell.to_dict())

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    def assert_cast(self, payload, actor, code):
        self.assertEqual((payload.get('type'), payload.get('unit_id'), payload.get('skill_code')),
                         ('skill', actor.unit_id, code))

    def fire_preserves_an_ally_without_sacrificing_two_enemy_kills(self):
        owner, shielded, durable, ally, distant = (create_hero(code, side) for code, side in (
            ('excel_r201', 1), ('bard', 2), ('bard', 2), ('bard', 1), ('bard', 2)))
        board = self.board([(owner, 4, 4), (shielded, 5, 4), (durable, 6, 4), (ally, 5, 3), (distant, 11, 8)],
                           (owner, shielded, durable, ally, distant))
        owner.current_mana = 1.5
        for target in (shielded, durable, ally, distant):
            target.current_mana, target.base_stats.defense = 0, 2
        shielded.current_hp, shielded.shields = 2, 1
        durable.current_hp = 2.5
        ally.current_hp = ally.max_health = 9
        code = 'ancient_orc_fenghuo'
        safe = self.skill(owner, code, cells=[dict(x=x, y=y) for x in (5, 6) for y in (4, 5)])
        harmful = self.skill(owner, code, cells=[dict(x=x, y=y) for x in (5, 6) for y in (3, 4)])
        self.assertTrue(owner.get_skill(code).can_use(board, owner, safe)[0])
        self.assertTrue(owner.get_skill(code).can_use(board, owner, harmful)[0])
        self.assertTrue(board.action_snapshot_for(owner)['can_move'])
        self.assertIsNotNone(board.build_queued_action(self.attack(owner, shielded)))
        self.save_board(board, owner, '同一对敌将在上下两个合法2×2都能被三段击破。上区夹友军，下区没有友军。')

        def finish(world, command):
            source, friend = world.get_unit(owner.unit_id), world.get_unit(ally.unit_id)
            self.assert_cast(command, source, code)
            declared = world.build_queued_action(command)
            self.assertTrue({shielded.unit_id, durable.unit_id} <= set(declared.target_unit_ids))
            self.play(world, command)
            self.assertTrue(all(target.unit_id not in world.units for target in (shielded, durable)))
            self.assertEqual((source.current_mana, source.attacks_used, source.get_skill(code).cooldown_remaining),
                             (1.5, 0, 2))
            return dict(action=command, damage_to_ally=9 - friend.current_hp, targets=declared.target_unit_ids,
                        destroyed=[shielded.unit_id, durable.unit_id])

        expected = finish(board, safe)
        injury = finish(self.restore(), harmful)
        trial = self.restore()
        picked = self.choice(trial)
        self.evidence(manual_safe=expected, manual_harmful=injury, standard_first=picked)
        actual = finish(trial, picked)
        self.evidence(manual_safe=expected, manual_harmful=injury, standard=actual)
        self.assertEqual((expected['damage_to_ally'], injury['damage_to_ally'], actual['damage_to_ally']), (0, 3, 0))
        self.assertIn(ally.unit_id, injury['targets'])
        self.assertNotIn(ally.unit_id, actual['targets'])

    def growth_enables_an_actual_five_step_strike_and_kill(self):
        owner, foe, reserve = (create_hero(code, side) for code, side in (
            ('excel_r201', 1), ('bard', 2), ('bard', 2)))
        origin, usable = Position(4, 4), Position(9, 6)
        board = self.board([(owner, origin.x, origin.y), (foe, 10, 6), (reserve, 13, 11)],
                           (owner, foe, reserve))
        owner.current_mana = foe.current_mana = reserve.current_mana = 0
        foe.current_hp, foe.base_stats.defense = 0.75, 4
        fire = self.skill(owner, 'ancient_orc_fenghuo', cells=[dict(x=x, y=y) for x in (3, 4) for y in (2, 3)])
        self.play(board, fire)
        self.assertFalse(owner.get_skill('ancient_orc_fenghuo').can_use(board, owner)[0])
        self.assertEqual((owner.stat('speed'), owner.stat('attack'), board.distance_between_units(owner, foe)), (4, 4, 6))
        self.assertNotIn(usable, board.reachable_positions(owner, max_distance=4, use_movement_cost=True))
        code = 'ancient_orc_growth'
        hand = self.skill(owner, code)
        self.save_board(board, owner, '烽火实战已用，0魔。原速4至少差一格，膨胀后五步接敌、攻5击破守4的0.75血目标。')

        def finish(world, command):
            source, victim = world.get_unit(owner.unit_id), world.get_unit(foe.unit_id)
            self.assert_cast(command, source, code)
            before = tuple(source.stat(key) for key in ('attack', 'defense', 'speed'))
            self.play(world, command)
            self.assertEqual(tuple(source.stat(key) for key in ('attack', 'defense', 'speed')),
                             tuple(value + 1 for value in before))
            self.play(world, self.move(source, usable))
            self.assertEqual((source.position, source.normal_move_steps_used), (usable, 5))
            self.play(world, self.attack(source, victim))
            self.assertNotIn(victim.unit_id, world.units)
            return dict(kill=victim.unit_id, landing=source.position.to_dict(), move_steps=5,
                        growth=source.get_skill(code).uses_this_battle)

        expected = finish(board, hand)
        skipped = self.restore()
        source, victim = skipped.get_unit(owner.unit_id), skipped.get_unit(foe.unit_id)
        with self.assertRaises(core.ActionError):
            skipped.perform_action(self.move(source, usable))
        self.play(skipped, self.move(source, Position(8, 6)))
        with self.assertRaises(core.ActionError):
            skipped.perform_action(self.attack(source, victim))
        self.assertEqual(victim.current_hp, 0.75)
        trial = self.restore()
        chosen = self.choice(trial)
        self.evidence(manual=expected, unbuffed_enemy_hp=victim.current_hp, standard_first=chosen)
        actual = finish(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual=expected, unbuffed_enemy_hp=victim.current_hp, standard=chosen, standard_result=actual)

    def roar_stops_an_inside_lethal_attack_but_is_spent_in_vain_outside(self):
        owner, foe, reserve = (create_hero(code, side) for code, side in (
            ('excel_r201', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 4, 4), (foe, 6, 4), (reserve, 14, 8)], (owner, foe, reserve))
        self.play(board, self.skill(owner, 'ancient_orc_growth'))
        owner.current_hp, owner.current_mana, foe.current_mana = 0.125, 0, 0
        foe.current_hp = foe.max_health = 10
        foe.base_stats.attack, foe.base_stats.defense, foe.base_stats.attack_range = 8, 12, 2
        self.assertFalse(owner.get_skill('ancient_orc_growth').can_use(board, owner)[0])
        code = 'ancient_orc_roar'
        hand = self.skill(owner, code)
        incoming = self.attack(foe, owner)
        self.save_board(board, owner, '先膨胀。三格禁区内的攻8敌人下一动可击破0.125血本体，范2迫使其离区后打不到。')

        def finish(world, command):
            source, hostile = world.get_unit(owner.unit_id), world.get_unit(foe.unit_id)
            self.assert_cast(command, source, code)
            self.play(world, command)
            self.assertEqual(source.get_skill(code).cooldown_remaining, 4)
            field = next(item for item in world.field_effects if isinstance(item, AncientOrcRoarField))
            self.assertTrue(field.inside(world, hostile))
            self.advance(world, hostile)
            self.assertTrue(field.locked(world, hostile))
            with self.assertRaises(core.ActionError):
                world.perform_action(incoming)
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(hostile, 'great_holy_light'))
            self.play(world, self.move(hostile, Position(8, 4)))
            self.assertFalse(field.locked(world, hostile))
            self.assertFalse(world.unit_target_in_range_and_line(hostile, source, hostile.targeting_range()))
            self.play(world, self.skill(hostile, 'great_holy_light'))
            self.assertEqual(source.get_skill(code).cooldown_remaining, 3)
            self.assertEqual(source.current_hp, 0.125)
            return dict(owner_hp=source.current_hp, forced_to=hostile.position.to_dict(),
                        actual_attack_blocked=True, skill_available_after_exit=True)

        expected = finish(board, hand)
        skipped = self.restore()
        self.advance(skipped, skipped.get_unit(foe.unit_id))
        self.play(skipped, incoming)
        self.assertNotIn(owner.unit_id, skipped.units)
        trial = self.restore()
        selected = self.choice(trial)
        self.evidence(manual=expected, without_roar_owner_defeated=True, standard_first=selected)
        actual = finish(trial, selected)
        self.assertEqual(actual, expected)

        def outside(world):
            enemy = world.get_unit(foe.unit_id)
            enemy.position = Position(8, 4)
            enemy.base_stats.attack_range = 4
            return enemy

        waste = self.restore()
        outsider = outside(waste)
        self.play(waste, hand)
        field = next(item for item in waste.field_effects if isinstance(item, AncientOrcRoarField))
        self.assertFalse(field.inside(waste, outsider))
        self.advance(waste, outsider)
        self.assertFalse(field.locked(waste, outsider))
        self.play(waste, incoming)
        self.assertNotIn(owner.unit_id, waste.units)
        hold = self.restore()
        outside(hold)
        avoided = self.choice(hold)
        self.evidence(manual=expected, standard=selected, standard_result=actual,
                      without_roar_owner_defeated=True, outside_manual_roar_owner_defeated=True,
                      outside_standard=avoided)
        self.assertNotEqual(avoided.get('skill_code'), code)
        self.play(hold, avoided)
        self.assertEqual(hold.get_unit(owner.unit_id).get_skill(code).cooldown_remaining, 0)

    def growth_status_triggers_during_formal_cast(self):
        from time import perf_counter, process_time

        owner, foe = create_hero('excel_r201', 1), create_hero('bard', 2)
        board = self.board([(owner, 4, 4), (foe, 10, 6)], (owner, foe))
        names = ('attack', 'defense', 'speed')
        before = tuple(owner.stat(name) for name in names)
        self.assertIsNone(owner.get_status('膨胀成长'))
        actual_units = len(board.all_units())
        self.assertEqual(actual_units, 30)
        cast = self.skill(owner, 'ancient_orc_growth')
        wall, cpu = perf_counter(), process_time()
        self.play(board, cast)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual(owner.get_status('膨胀成长').stacks, 1)
        self.assertEqual(tuple(owner.stat(name) for name in names), tuple(value + 1 for value in before))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], choice=cast, samples_wall_cpu_ms=[sample],
                    verified_components=['AncientOrcGrowthStatus'],
                    selection='正式施放膨胀，实际形成持久状态并令攻守速各加1'))
