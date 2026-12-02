"""R166 common skills, genuine chain windows and 30-unit standard AI."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ElectricCommonAudit(MirrorCommonAudit):
    def haste_allows_a_real_attack_before_the_enemy_turn(self):
        actor, enemy = (create_hero(code, side) for code, side in
                        (('excel_r166', 1), ('elite_soldier', 2)))
        battle = self.make_board([(actor, 4, 5), (enemy, 12, 5)], (actor, enemy))
        actor.current_mana, enemy.current_hp = 1, 0.25
        self.assertEqual(set(actor.skill_map()), {'shensu', 'electric_wind', 'protection', 'remote_dragon_breath'})
        landing = core.Position(8, 5)
        self.assertNotIn(landing, battle.reachable_positions(actor, max_distance=actor.normal_move_distance()))
        haste = self.skill(actor, 'shensu')

        def settle(board, action):
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            self.play(board, action)
            self.assertEqual((source.current_mana, source.position, source.normal_move_distance()),
                             (0, core.Position(4, 5), 5))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                board.perform_action(haste)
            self.play(board, dict(type='move', unit_id=source.unit_id, **landing.to_dict()))
            self.assertEqual((source.position, source.normal_move_distance(), source.normal_move_actions_used),
                             (landing, 2, 1))
            self.play(board, dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id))
            self.assertNotIn(target.unit_id, board.units)
            return dict(landing=landing.to_dict(), defeated=target.unit_id)

        self.compare(battle, actor, '相距八格，神速后实走四格并普攻，电风和自动电风都够不到远端敌人', haste, settle)

    def standard_breath_hits_two_targets_outside_electric_wind(self):
        actor = create_hero('excel_r166', 1)
        first, second, outside = (create_hero('elite_soldier', 2) for _ in range(3))
        actor.cannot_move = True
        battle = self.make_board([(actor, 5, 5), (first, 10, 5), (second, 10, 6), (outside, 11, 5)], (actor, outside))
        first.current_hp = second.current_hp = 0.25
        self.assertFalse(battle.unit_target_in_range_and_line(actor, first, actor.targeting_range()))
        self.assertFalse(first.has_status('电风'))
        manual = self.skill(actor, 'remote_dragon_breath', cells=[dict(x=x, y=y) for x in (9, 10) for y in (5, 6)])

        def settle(board, action):
            source = board.get_unit(actor.unit_id)
            witness = board.get_unit(outside.unit_id)
            expected_hp = witness.current_hp
            declaration = board.build_queued_action(action)
            self.assertCountEqual(declaration.target_unit_ids, (first.unit_id, second.unit_id))
            self.play(board, action)
            self.assertTrue(all(unit.unit_id not in board.units for unit in (first, second)))
            self.assertEqual((source.current_mana, witness.current_hp, witness.has_status('电风')), (2, expected_hp, False))
            return dict(mana=2, unaffected=witness.unit_id, hit=sorted(declaration.target_unit_ids))

        self.compare(battle, actor, '30单位，外侧两个残血敌人都在电风和普攻外，可用远程龙息击破', manual, settle)

    def protection_saves_self_and_restores_on_the_next_attackers_turn(self):
        actor, first, second = (create_hero(code, side) for code, side in
                             (('excel_r166', 1), ('bard', 2), ('bard', 2)))
        battle = self.make_board([(actor, 4, 5), (first, 7, 5), (second, 4, 8)], (first, second, actor))
        actor.current_hp, actor.current_mana = 0.25, 2
        first.base_stats.attack = second.base_stats.attack = 10

        def attack(enemy):
            return dict(type='attack', unit_id=enemy.unit_id, target_unit_id=actor.unit_id)

        battle.perform_action(attack(first))
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual(actor.get_skill('protection').chain_speed, 2)
        self.save_board(battle, actor, '本人进攻轮以外，实际致命普攻下的单体保护反应')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)

        protect = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection')

        def settle(board, action):
            source = board.get_unit(actor.unit_id)
            self.assertEqual(action['action_code'], 'protection')
            self.play(board, action)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 1, 1))
            board.perform_action({'type': 'end_turn'})
            self.assertIs(board.current_turn_unit(), board.get_unit(second.unit_id))
            self.assertEqual(source.total_shields(), 0)
            board.perform_action(attack(second))
            self.play(board, protect)
            state = (source.current_hp, source.current_mana, source.total_shields())
            self.assertEqual(state, (0.25, 0, 1))
            return state

        control = settle(battle, protect)
        standard = self.restore()
        source = standard.get_unit(actor.unit_id)
        options = standard.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(standard, source, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertIsNotNone(chosen)
        result = settle(standard, chosen)
        self.assertEqual(result, control)
        atomic_json(Path('outcome.json'), dict(manual=protect, standard=chosen, settled=result))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()),
                    verified_components=['protection'], samples_wall_cpu_ms=[elapsed], candidates=len(options),
                    selection='真实致命普攻的标准AI保护窗口', choice=chosen, seed=self.audit_spec['seed']))
