"""R162 sword summons, real action exchanges, and standard-AI opportunity."""

from pathlib import Path

from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.dao_swordsman import DaoSword
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class DaoSwordAudit(GoldHornAudit):
    compare = GreatGodChoices.compare
    summon_code = 'dao_sword_summon'

    @classmethod
    def summon(cls, actor, x, y):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=cls.summon_code, x=x, y=y)

    @staticmethod
    def move(actor, x, y):
        return dict(type='move', unit_id=actor.unit_id, x=x, y=y)

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def sword_attack(actor, *cells):
        return dict(type='attack', unit_id=actor.unit_id,
                    cells=[dict(x=x, y=y) for x, y in cells])

    @staticmethod
    def swords(battle, actor):
        return [unit for unit in battle.player_units(actor.player_id)
                if unit.hero_code == DaoSword.hero_code and unit.summoner_id == actor.unit_id]

    def end_turn(self, battle):
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)

    def sword_attack_cycle_free_choice(self):
        dao, enemy = create_hero('excel_r162', 1), create_hero('bard', 2)
        battle = self.make_board([(dao, 4, 5), (enemy, 9, 5)], (dao, enemy))
        enemy.max_health = enemy.current_hp = 20
        enemy.base_stats.defense = 2
        enemy.current_mana = 0
        battle.perform_action(self.move(dao, 5, 5))
        self.settle(battle)
        dao.get_skill('dao_nebula').cooldown_remaining = 1
        battle.blocked_cells.update((x, y) for x in (4, 5, 6) for y in (4, 5, 6)
                                    if (x, y) not in {(5, 5), (6, 5)})
        mana = dao.current_mana
        control = self.summon(dao, 6, 5)
        for invalid in (self.summon(dao, 5, 5), self.summon(dao, 6, 6), self.summon(dao, 7, 5)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(invalid)
        self.assertEqual((dao.current_mana, dao.get_skill(self.summon_code).uses_this_turn), (mana, 0))
        self.assertEqual(self.swords(battle, dao), [])

        def play(board, action):
            source, guard = board.get_unit(dao.unit_id), board.get_unit(enemy.unit_id)
            board.perform_action(action)
            self.settle(board)
            blade, = self.swords(board, source)
            summon = source.get_skill(self.summon_code)
            self.assertEqual((source.current_mana, summon.uses_this_turn, summon.uses_this_battle), (mana, 1, 1))
            self.assertEqual((blade.position, blade.player_id, blade.summoner_id, blade.is_summon),
                             (core.Position(6, 5), source.player_id, source.unit_id, True))
            self.assertEqual(board.controlling_hero_id(blade), source.unit_id)
            self.assertNotIn(blade.unit_id, board.turn_order_unit_ids)
            self.assertEqual(tuple(blade.stat(stat) for stat in ('attack', 'defense', 'speed', 'attack_range', 'mana')),
                             (4, 999, 4, 1, 0))
            self.assertEqual((blade.attack_actions_per_turn(), blade.targeting_range(), blade.skill_map()), (3, 1, {}))
            self.assertFalse(blade.turn_ready)
            with self.assertRaises(core.ActionError):
                board.perform_action(self.move(blade, 7, 5))

            self.end_turn(board)
            self.assertIs(board.current_turn_unit(), guard)
            self.assertNotIn(blade, board.current_turn_bundle_units())
            self.advance(board, source)
            self.assertTrue(blade.turn_ready and source.turn_ready)
            self.assertIn(blade, board.current_turn_bundle_units())
            with self.assertRaises(core.ActionError):
                board.perform_action(self.sword_attack(blade, (8, 5), (9, 5)))
            self.assertEqual(blade.attacks_used, 0)
            guard.shields = 1
            hits = []
            for strike, x in enumerate((7, 8, 7), start=1):
                board.perform_action(self.move(blade, x, 5))
                self.settle(board)
                self.assertEqual((blade.normal_move_actions_used, blade.normal_move_steps_used, blade.move_used),
                                 (1, 1, True))
                self.assertFalse(source.turn_ready)
                with self.assertRaises(core.ActionError):
                    board.perform_action(self.move(source, 6, 5))
                strike_action = self.sword_attack(blade, (x + 1, 5), (x + 2, 5))
                board.perform_action(strike_action)
                self.settle(board)
                self.assertEqual((blade.attacks_used, blade.normal_move_actions_used, blade.normal_move_steps_used,
                                  blade.move_used), (strike, 0, 0, False))
                self.assertEqual((guard.current_hp, guard.total_shields()), (20 - (strike - 1), 0))
                hits.append(dict(strike=strike, action=strike_action,
                                 caster_position=blade.position.to_dict(), target_hp=guard.current_hp))
            board.perform_action(self.move(blade, 8, 5))
            self.settle(board)
            target = self.sword_attack(blade, (9, 5), (10, 5))
            with self.assertRaises(core.ActionError):
                board.perform_action(target)
            self.assertEqual((blade.attacks_used, blade.normal_move_actions_used, guard.current_hp), (3, 1, 18))

            self.end_turn(board)
            self.assertIs(board.current_turn_unit(), guard)
            hp_before = blade.current_hp
            guard.base_stats.attack = 8
            board.perform_action(self.attack(guard, blade))
            self.settle(board)
            self.assertEqual(blade.current_hp, hp_before)
            self.advance(board, source)
            self.assertTrue(blade.turn_ready and source.turn_ready)
            self.assertEqual((blade.attacks_used, blade.normal_move_actions_used), (0, 0))
            board.perform_action(self.move(source, 6, 5))
            self.settle(board)
            self.assertEqual(source.position, core.Position(6, 5))
            self.assertFalse(blade.turn_ready)
            with self.assertRaises(core.ActionError):
                board.perform_action(self.move(blade, 7, 5))
            with self.assertRaises(core.ActionError):
                board.perform_action(target)
            return dict(landing=dict(x=6, y=5), summon_mana=mana, hits=hits, hp_after_defense=blade.current_hp,
                        third_turn_owner_position=source.position.to_dict())

        self.compare(battle, dao, '本体已行动，东面唯一落格可让剑下轮走一格后以相邻格起手打到第二格',
                     control, play)

    def swords_follow_original_owner_and_disappear_on_defeat(self):
        dao, ally, enemy = (create_hero(code, side) for code, side in
                            (('excel_r162', 1), ('elite_soldier', 1), ('bard', 2)))
        battle = self.make_board([(dao, 5, 5), (ally, 4, 5), (enemy, 8, 5)], (dao, enemy, ally))
        dao.current_hp, dao.current_mana = 0.25, 2
        mana = dao.current_mana
        enemy.base_stats.attack = 10
        summon = dao.get_skill(self.summon_code)
        for number, (x, y) in enumerate(((6, 5), (6, 6)), start=1):
            battle.perform_action(self.summon(dao, x, y))
            self.settle(battle)
            self.assertEqual((len(self.swords(battle, dao)), dao.current_mana, summon.uses_this_battle), (number, mana, number))
        swords = self.swords(battle, dao)
        for sword in swords:
            self.assertTrue(sword.is_summon)
            self.assertEqual((sword.summoner_id, battle.controlling_hero_id(sword)), (dao.unit_id, dao.unit_id))
            self.assertFalse(sword.turn_ready)
            self.assertNotIn(sword.unit_id, battle.turn_order_unit_ids)
        self.end_turn(battle)
        self.assertIs(battle.current_turn_unit(), enemy)
        battle.perform_action(self.attack(enemy, dao))
        self.settle(battle)
        removed = {unit.unit_id for unit in battle.destroyed_units}
        self.assertNotIn(dao.unit_id, battle.units)
        self.assertTrue(all(sword.unit_id not in battle.units for sword in swords))
        self.assertTrue({dao.unit_id, *(sword.unit_id for sword in swords)} <= removed)
        self.advance(battle, ally)
        self.assertTrue(all(sword not in battle.current_turn_bundle_units() for sword in swords))
        atomic_json(Path('outcome.json'), dict(summoner=dao.unit_id, summoned=[sword.unit_id for sword in swords],
                    current_mana=dao.current_mana, used=summon.uses_this_battle, destroyed=sorted(removed),
                    surviving_next_slot=ally.unit_id))

    def summon_preview_preserves_unit_ids(self):
        dao, enemy = create_hero('excel_r162', 1), create_hero('bard', 2)
        battle = self.make_board([(dao, 5, 5), (enemy, 9, 5)], (dao, enemy))
        skill = dao.get_skill(self.summon_code)
        before = base._unit_counter.peek()
        direct = skill.preview(battle, dao)
        after_preview = base._unit_counter.peek()
        public = next(option for option in battle.action_snapshot_for(dao)['actions'] if option.get('code') == self.summon_code)
        after_snapshot = base._unit_counter.peek()
        atomic_json(Path('outcome.json'), dict(before=before, after_preview=after_preview,
                    after_snapshot=after_snapshot, legal_cells=direct['cells'], offered=public['available']))
        self.assertTrue(public['available'])
        self.assertIn(dict(x=6, y=5), direct['cells'])
        self.assertEqual((after_preview, after_snapshot), (before, before))
