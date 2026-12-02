"""Formal R150 skill and trait opportunities for the standard AI."""

import gzip
import time
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ManaMessengerAudit(GoldHornAudit):
    compare = GreatGodChoices.compare

    def compare_basic(self, battle, actor, label, target, play):
        self.save_board(battle, actor, label)
        action = dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)
        manual = play(battle, action)
        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=action, manual_result=manual, standard_choice=chosen))
        self.assertEqual((chosen.get('type'), chosen.get('target_unit_id')), ('attack', target.unit_id))
        actual = play(restored, chosen)
        self.assertEqual(actual, manual)
        atomic_json(Path('outcome.json'), dict(manual=action, standard_choice=chosen, actual=actual))

    def mana_support_goes_to_the_ally(self):
        actor = create_hero('excel_r150', 1)
        ally, full = (create_hero('bard', 1) for _ in range(2))
        enemy = create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 5, 5), (ally, 6, 5), (full, 5, 6), (enemy, 12, 7)],
                                 (actor, enemy, ally, full))
        actor.current_mana = 0
        ally.current_mana = ally.max_mana() - 0.5
        full.current_mana = full.max_mana()
        hp = ally.current_hp
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='attack', unit_id=actor.unit_id, target_unit_id=actor.unit_id))

        def play(board, action):
            source, target = board.get_unit(actor.unit_id), board.get_unit(ally.unit_id)
            wall, cpu = time.perf_counter(), time.process_time()
            board.perform_action(action)
            self.settle(board)
            sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
            self.assertEqual((source.attacks_used, source.current_mana, target.current_hp), (1, 0, hp))
            self.assertEqual(target.current_mana, target.max_mana())
            if board is battle:
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    verified_components=['MessengerBasicManaTrait'], samples_wall_cpu_ms=[sample],
                    selection='正式普攻缺魔友军，目标补到上限且零伤，自身魔不变',
                    before=target.max_mana() - 0.5, after=target.current_mana, action=action))
            return dict(self_mana=source.current_mana, ally_mana=target.current_mana, ally_hp=target.current_hp)

        self.compare_basic(battle, actor, '一名缺半魔队友与一名满魔队友，敌将当前不可普攻', ally, play)

    def shielded_enemy_basic_refunds_the_messenger(self):
        actor = create_hero('excel_r150', 1)
        enemy = create_hero('elite_soldier', 2)
        ally = create_hero('bard', 1)
        battle = self.make_board([(actor, 5, 5), (enemy, 6, 5), (ally, 4, 5)], (actor, enemy, ally))
        actor.current_mana = 0
        ally.current_mana = 0
        enemy.current_hp = enemy.max_health = 12
        enemy.base_stats.defense = 1
        enemy.shields = 1

        def play(board, action):
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.current_mana, target.current_hp, target.total_shields()), (1, 12, 0))
            self.assertEqual(board.get_unit(ally.unit_id).current_mana, 0)
            return dict(mana=source.current_mana, enemy_hp=target.current_hp)

        self.compare_basic(battle, actor, '敌人有盾但可正式击破此盾，缺魔友军也可支援；对敌普攻回自身一魔', enemy, play)

    def large_pierce_hits_third_cell_and_pays_twice(self):
        actor = create_hero('excel_r150', 1)
        foes = [create_hero('elite_soldier', 2) for _ in range(4)]
        battle = self.make_board([(actor, 5, 5), *((unit, 6 + i, 5) for i, unit in enumerate(foes))],
                                 (actor, *foes))
        actor.current_mana = 3
        for victim in foes:
            victim.current_hp = victim.max_health = 12
            victim.base_stats.defense = 3
        code = 'large_pierce'
        cast = dict(type='skill', unit_id=actor.unit_id, skill_code=code,
                    cells=[core.Position(x, 5).to_dict() for x in range(6, 9)])
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast | {'cells': cast['cells'][:2]})
        self.assertEqual(actor.current_mana, 3)

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            victims = [board.get_unit(unit.unit_id) for unit in foes]
            board.perform_action(action)
            self.settle(board)
            skill = source.get_skill(code)
            self.assertEqual([unit.current_hp for unit in victims], [11, 11, 11, 12])
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1.5, 1))
            board.perform_action(cast)
            self.settle(board)
            self.assertEqual([unit.current_hp for unit in victims], [10, 10, 10, 12])
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 2))
            source.current_mana = 1.5
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            return dict(hp=[unit.current_hp for unit in victims], used=skill.uses_this_turn)

        self.compare(battle, actor, '三格可同时伤到三名敌人，第四格不属于原选区，资源够使用两次', cast, play)

    def leap_crosses_blocker_into_kill(self):
        actor = create_hero('excel_r150', 1)
        friend = create_hero('elite_soldier', 1)
        enemy = create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 5, 5), (friend, 6, 5), (enemy, 9, 5)], (actor, enemy))
        actor.current_mana = 1
        enemy.current_hp = 0.25
        enemy.base_stats.defense = 1
        cast = dict(type='skill', unit_id=actor.unit_id, skill_code='fly_leap', x=8, y=5)
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast | {'x': 7})
        self.assertEqual((actor.current_mana, actor.position), (1, core.Position(5, 5)))

        def play(board, action):
            source, victim = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.position, source.current_mana), (core.Position(8, 5), 0))
            self.assertEqual(board.get_unit(friend.unit_id).position, core.Position(6, 5))
            source.current_mana = 1
            with self.assertRaises(core.ActionError):
                board.perform_action(cast | {'x': 11})
            self.assertEqual((source.position, source.current_mana), (core.Position(8, 5), 1))
            source.current_mana = 0
            board.perform_action(dict(type='attack', unit_id=actor.unit_id, target_unit_id=victim.unit_id))
            self.settle(board)
            self.assertNotIn(enemy.unit_id, board.units)
            self.assertEqual(source.current_mana, 1)
            return dict(landing=source.position.to_dict(), enemy_destroyed=True)

        self.compare(battle, actor, '一魔，普通移动不能跨友军到达攻击位，飞跃三格可击破残血', cast, play)
