"""R165 native abilities on signed thirty-unit standard-AI opportunities."""

import gzip
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MirrorCommonAudit(GreatGodChoices):
    @staticmethod
    def skill(actor, code, **payload):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code, **payload)

    def play(self, board, action):
        board.perform_action(action)
        self.settle(board)

    @staticmethod
    def restore():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    def remote_breath_hits_two_enemies_beyond_direct_range(self):
        actor = create_hero('excel_r165', 1)
        north, south, outside = (create_hero('elite_soldier', 2) for _ in range(3))
        actor.cannot_move = True
        battle = self.make_board([(actor, 5, 5), (north, 10, 5), (south, 10, 6), (outside, 11, 5)], (actor, outside))
        for victim in (north, south):
            victim.current_hp = 0.25
        self.assertEqual(set(actor.skill_map()), {'light_wall', 'remote_dragon_breath', 'mirror_reaction',
                                                 'shensu', 'mirror_movement'})
        self.assertFalse(battle.unit_target_in_range_and_line(actor, north, actor.targeting_range()))
        control = self.skill(actor, 'remote_dragon_breath', cells=[dict(x=x, y=y) for x in (9, 10) for y in (5, 6)])

        def settle(board, action):
            source, witness = board.get_unit(actor.unit_id), board.get_unit(outside.unit_id)
            before = witness.current_hp
            queued = board.build_queued_action(action)
            self.assertCountEqual(queued.target_unit_ids, (north.unit_id, south.unit_id))
            self.play(board, action)
            self.assertTrue(all(unit.unit_id not in board.units for unit in (north, south)))
            self.assertEqual((source.current_mana, witness.current_hp), (3, before))
            return dict(mana=source.current_mana, alive_outside=witness.unit_id, outside_hp=before)

        self.compare(battle, actor, '五格外双目标，完整2×2有一格在实际范4内，外侧见证存活', control, settle)

    def shensu_reaches_a_secondwise_unreachable_attack_cell(self):
        actor, enemy = create_hero('excel_r165', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 4, 5), (enemy, 13, 5)], (actor, enemy))
        actor.current_mana, enemy.current_hp = 1, 0.25
        self.play(battle, self.skill(actor, 'mirror_movement', target_unit_id=actor.unit_id))
        landing = core.Position(9, 5)
        self.assertNotIn(landing, battle.reachable_positions(actor, max_distance=actor.normal_move_distance()))
        haste = self.skill(actor, 'shensu')

        def settle(board, action):
            source, victim = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            self.play(board, action)
            self.assertEqual((source.position, source.current_mana, source.normal_move_distance()),
                             (core.Position(4, 5), 0, 6))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                board.perform_action(haste)
            self.play(board, dict(type='move', unit_id=source.unit_id, **landing.to_dict()))
            self.assertEqual((source.position, source.normal_move_distance(), source.normal_move_actions_used),
                             (landing, 3, 1))
            self.play(board, dict(type='attack', unit_id=source.unit_id, target_unit_id=victim.unit_id))
            self.assertNotIn(victim.unit_id, board.units)
            return dict(landing=landing.to_dict(), target=victim.unit_id)

        self.compare(battle, actor, '九格外残血敌将，神速允许实际走五格进入普攻范', haste, settle)

    def standard_shields_a_friendly_unit_in_a_real_attack_window(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in
                            (('excel_r165', 1), ('elite_soldier', 1), ('bard', 2)))
        board = self.make_board([(actor, 4, 5), (ally, 7, 5), (enemy, 7, 4)], (enemy, actor, ally))
        actor.current_mana, ally.current_hp, enemy.base_stats.attack = 2, 0.25, 10
        incoming = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual(actor.get_skill('light_wall').chain_speed, 2)
        self.save_board(board, actor, '三格直线队友受致命普攻，银座可正式响应光墙')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(ally.unit_id, skipped.units)

        def play(world, action):
            source, victim = world.get_unit(actor.unit_id), world.get_unit(ally.unit_id)
            self.assertEqual(action['action_code'], 'light_wall')
            self.assertEqual(action['target_unit_ids'], [victim.unit_id])
            self.play(world, action)
            result = (source.current_mana, victim.current_hp, victim.total_shields())
            self.assertEqual(result, (1, 0.25, 0))
            return result

        control = dict(type='chain_react', unit_id=actor.unit_id, action_code='light_wall', target_unit_ids=[ally.unit_id])
        expected = play(board, control)
        standard = self.restore()
        source = standard.get_unit(actor.unit_id)
        options = standard.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_chain_reaction(standard, source, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(manual=control, standard=choice, manual_result=expected))
        self.assertIsNotNone(choice)
        actual = play(standard, choice)
        self.assertEqual(actual, expected)
        atomic_json(Path('outcome.json'), dict(manual=control, standard=choice, result=actual))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()),
                    candidates=len(options), seed=self.audit_spec['seed'], verified_components=['light_wall'],
                    choice=choice, samples_wall_cpu_ms=[elapsed], selection='实际保友军的光墙响应'))

    def standard_links_enemy_into_an_allied_attack_line(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in
                            (('excel_r165', 1), ('bard', 1), ('elite_soldier', 2)))
        battle = self.make_board([(actor, 4, 4), (ally, 12, 7), (enemy, 10, 4)], (actor, ally, enemy))
        for unit in battle.enemy_units(actor.player_id):
            unit.magic_immunity = unit is not enemy
        actor.current_mana, ally.base_stats.attack, enemy.current_hp = 0, 10, 0.25
        self.assertFalse(battle.unit_target_in_range_and_line(ally, enemy, ally.targeting_range()))
        manual = self.skill(actor, 'mirror_movement', target_unit_id=enemy.unit_id)

        def settle(board, action):
            source, target, helper = (board.get_unit(unit.unit_id) for unit in (actor, enemy, ally))
            self.assertEqual(action['target_unit_id'], target.unit_id)
            self.play(board, action)
            self.assertEqual((source.current_mana, source.get_status('镜面移动').target_id), (0, target.unit_id))
            self.play(board, dict(type='move', unit_id=source.unit_id, x=4, y=5))
            self.assertEqual((target.position, target.current_hp, target.normal_move_actions_used),
                             (core.Position(10, 5), 0.25, 0))
            self.advance(board, helper)
            self.assertTrue(board.unit_target_in_range_and_line(helper, target, helper.targeting_range()))
            self.play(board, dict(type='attack', unit_id=helper.unit_id, target_unit_id=target.unit_id))
            self.assertNotIn(target.unit_id, board.units)
            return dict(target=target.unit_id, follow_to=dict(x=10, y=5), cleanup_by=helper.unit_id)

        self.compare(battle, actor, '银座零魔，唯一可绑定的敌方经同向位移进入下一己方实际普攻线', manual, settle)
