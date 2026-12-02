"""Check the answered last-opponent ruling using normal battle actions."""

from pathlib import Path

from hero_audit_great_god import GreatGodAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SoulVictory(GreatGodAudit):
    compare = GreatGodChoices.compare

    def ordinary_elimination_uses_defeat_message(self):
        actor, target = create_hero('excel_r078', 1), create_hero('elite_soldier', 2)
        battle = core.Battle(width=10, height=10)
        battle.add_unit(actor, core.Position(3, 3))
        battle.add_unit(target, core.Position(4, 3))
        battle.configure_turn_order([actor.unit_id, target.unit_id])
        battle.start_battle()
        actor.base_stats.attack = 10
        target.current_hp = 0.25
        battle.perform_action(dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id))
        self.settle(battle)
        self.assertFalse(target.alive)
        self.assertEqual((battle.winner, battle.win_reason_code), (1, 'elimination'))
        self.assertEqual(battle.win_reason_text, '玩家 2 的全部武将被击破。')

    def last_opponent_decision_b(self):
        actor = create_hero('excel_r078', 1)
        target = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (target, 7, 5)], (actor, target))
        for unit in battle.all_units():
            if unit.player_id == 2 and unit is not target:
                unit.is_summon = True
        self.assertEqual([unit.unit_id for unit in battle.hero_units(2)], [target.unit_id])
        self.assertIsNone(battle.winner)
        actor.current_mana = 1
        target.max_health = target.current_hp = 8
        original_slot = battle.unit_turn_slot_id(target)
        control = dict(type='skill', unit_id=actor.unit_id, skill_code='soul_control',
                       target_unit_id=target.unit_id, **target.position.to_dict())

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            converted = board.get_unit(target.unit_id)
            source = board.get_unit(actor.unit_id)
            record = dict(winner=board.winner, reason=board.win_reason_code, message=board.win_reason_text,
                          target_hp=converted.current_hp, target_alive=converted.alive,
                          target_side=converted.player_id, slot=board.unit_turn_slot_id(converted),
                          remaining=converted.get_status('操纵').duration, source_mana=source.current_mana)
            atomic_json(Path('victory.json'), record)
            self.assertEqual((board.winner, board.win_reason_code), (1, 'elimination'))
            self.assertTrue(converted.alive)
            self.assertEqual((converted.current_hp, converted.player_id), (8, 1))
            self.assertEqual(board.unit_turn_slot_id(converted), original_slot)
            self.assertEqual(converted.get_status('操纵').duration, 3)
            self.assertEqual(source.current_mana, 0)
            self.assertIn('当前所属', board.win_reason_text)
            return record

        self.compare(battle, actor, '30单位且只有一名敌方非召唤武将，操纵即可按B裁决取胜', control, play)
