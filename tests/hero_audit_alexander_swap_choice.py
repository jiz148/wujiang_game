"""Compare actual mandatory swap outcomes on one thirty-unit board."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_alexander_traits import AlexanderTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AlexanderSwapChoice(AlexanderTraitsAudit):
    def unrestricted_turn_has_a_verified_hurricane_pierce_walk_and_attack(self):
        actor, near, north, south, ally_north, ally_south = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 1), ('bard', 1)))
        board = self.make_board([(actor, 5, 5), (near, 6, 5), (north, 10, 4), (south, 10, 8),
                                 (ally_north, 5, 3), (ally_south, 5, 7)], (actor, near, north, south))
        for enemy in (near, north, south):
            enemy.max_health, enemy.current_hp, enemy.shields, enemy.current_mana = 4, 0.75, 0, 0
            enemy.base_stats.defense = 4
        actor.current_mana = 3
        hurricane = self.skill(actor, 'battle_hurricane',
                               cells=[dict(x=x, y=y) for x in (9, 10) for y in range(4, 9)])
        pierce = self.skill(actor, 'pierce', cells=[dict(x=x, y=5) for x in (6, 7)])
        walk = dict(type='move', unit_id=actor.unit_id, x=4, y=5)
        actions = dict(hurricane=hurricane, pierce=pierce, move=walk, attack=self.attack(actor, near))
        for action in actions.values():
            self.assertIsNotNone(board.build_queued_action(action))
        self.save_board(board, actor, '30单位，无禁移动或绑技能，普攻、飞行、近身穿刺和远程飓风都有真实机会。')
        self.play(board, hurricane)
        self.assertNotIn(north.unit_id, board.units)
        self.assertNotIn(south.unit_id, board.units)
        self.assertEqual((actor.current_mana, near.current_hp, ally_north.magic_immunity, ally_south.magic_immunity),
                         (3, 0.75, True, True))
        atomic_json(Path('outcome.json'), dict(legal=actions, manual=hurricane,
                    defeated=[north.unit_id, south.unit_id], near_hp=near.current_hp))

    def standard_swap_keeps_the_critical_ally_alive_against_the_same_pierce(self):
        actor, precious, safe, unsafe, enemy, witness = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('bard', 1), ('bard', 1), ('bard', 1), ('excel_r191', 2), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (precious, 7, 6), (safe, 9, 8), (unsafe, 3, 4),
                                 (enemy, 8, 6), (witness, 4, 5)], (actor, enemy, precious, safe, unsafe))
        precious.current_hp, precious.shields = 0.25, 0
        enemy.current_mana, enemy.base_stats.attack = 3, 9
        witness.dodge_charges = 1
        self.assertTrue(precious.magic_immunity)
        board.perform_action(self.attack(actor, witness))
        self.resolve_windows(board)
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('attack_swap', actor.unit_id))
        options = list(prompt['options'])
        self.assertTrue({safe.unit_id, unsafe.unit_id, precious.unit_id} <= set(options))
        self.save_board(board, actor, '30单位普攻后真实强制换位，同一敌方穿刺可暴露或击破脆弱友军')

        def play_choice(world, decision):
            self.assertIn(decision['target_unit_id'], options)
            self.play(world, decision)
            owner = world.get_unit(actor.unit_id)
            ally = world.get_unit(precious.unit_id)
            result = dict(chosen=decision['target_unit_id'], owner=owner.position.to_dict(),
                          ally=ally.position.to_dict(), magic_immunity=ally.magic_immunity)
            self.assertIsNone(world.pending_damage_choice)
            self.assertEqual(world.get_unit(witness.unit_id).current_hp, witness.current_hp)
            return result

        def enemy_reply(world, result):
            attacker = world.get_unit(enemy.unit_id)
            self.advance(world, attacker)
            pierce = self.skill(attacker, 'pierce', cells=[dict(x=x, y=6) for x in (6, 7)])
            self.play(world, pierce)
            ally = world.units.get(precious.unit_id)
            return result | dict(reply=pierce, survives=ally is not None and ally.alive,
                                 ally_hp=ally.current_hp if ally is not None else 0)

        manual = enemy_reply(board, play_choice(board, self.respond(actor, safe.unit_id)))
        self.assertEqual((manual['magic_immunity'], manual['ally_hp']), (True, 0.25))
        worse_board = self.restore()
        worse = enemy_reply(worse_board, play_choice(worse_board, self.respond(actor, unsafe.unit_id)))
        self.assertEqual((worse['magic_immunity'], worse['survives']), (False, False))
        standard_board = self.restore()
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_damage_choice_action(standard_board)
        elapsed = [[(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]]
        actual = enemy_reply(standard_board, play_choice(standard_board, choice))
        atomic_json(Path('outcome.json'), dict(options=options, manual=manual, adverse=worse,
                    standard=actual, standard_choice=choice))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=choice, samples_wall_cpu_ms=elapsed,
                    verified_components=['AlexanderAfterAttackSwapTrait'], selection='真实强制换位比较防护薄弱友军'))
        self.assertEqual((actual['survives'], actual['ally_hp']), (True, 0.25))
