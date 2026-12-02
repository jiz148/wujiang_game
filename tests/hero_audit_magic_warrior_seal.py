"""R158 魔界武神之印的正式出招、标准 AI 和两种回合时限。"""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.engine.army import army_slot_id
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


SEAL = 'martial_god_seal'
SEAL_STATUS = '魔界武神之印'
STAT_NAMES = ('attack', 'defense', 'speed', 'attack_range', 'mana')
BASE_STATS = (3, 3, 2, 1, 3)
SEALED_STATS = (5, 5, 4, 3, 5)


class MagicWarriorSealAudit(GreatGodChoices):
    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    @staticmethod
    def stats(unit):
        return tuple(unit.stat(name) for name in STAT_NAMES)

    @staticmethod
    def seal_action(actor):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=SEAL)

    def assert_seal(self, actor, *, hp, mana):
        self.assertEqual(self.stats(actor), SEALED_STATS)
        self.assertEqual(actor.max_mana(), 5)
        self.assertEqual(actor.current_hp, hp)
        self.assertEqual(actor.current_mana, mana, '全能力+2只扩大魔上限')
        self.assertEqual(sum(status.name == SEAL_STATUS for status in actor.statuses), 1)

    def mwarrior_seal_choice(self):
        actor = create_hero('excel_r158', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 7, 5)], (actor, enemy))
        actor.current_hp, actor.current_mana, actor.mana_points = 0.25, 1, 2
        enemy.current_hp = 0.75
        enemy.base_stats.defense = 4
        for unit in battle.all_units():
            if unit not in (actor, enemy):
                unit.magic_immunity = True
        control = self.seal_action(actor)

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            target = board.get_unit(enemy.unit_id)
            seal = source.get_skill(SEAL)
            self.assertEqual((source.attribute, source.race), ('暗', '恶魔'))
            self.assertEqual(self.stats(source), BASE_STATS)
            self.assertEqual((source.current_hp, source.current_mana, source.mana_points), (0.25, 1, 2))
            attack = dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)
            with self.assertRaises(core.ActionError):
                board.build_queued_action(attack)

            self.assertEqual(seal.mana_cost_for_payload(board, source, action), 0)
            self.play(board, action)
            observed = dict(hp=source.current_hp, mana=source.current_mana,
                            mana_points=source.mana_points, stats=self.stats(source),
                            cooldown=seal.cooldown_remaining)
            atomic_json(Path('seal-settlement.json'), dict(action=action, observed=observed,
                        expected_current_mana=1, expected_mana_limit=5))
            self.assert_seal(source, hp=0.75, mana=1)
            self.assertEqual(source.mana_points, 2)
            self.assertEqual(seal.cooldown_remaining, 2)
            queued = board.build_queued_action(attack)
            self.assertTrue(queued.hostile)
            self.assertEqual(queued.target_unit_ids, [target.unit_id])
            self.play(board, attack)
            self.assertFalse(target.alive)
            self.assertNotIn(target.unit_id, board.units)
            self.assertEqual(source.attacks_used, 1)
            return dict(seal=observed, followup_attack=attack, defeated=target.unit_id)

        self.compare(battle, actor, '暗恶魔四分之一血，范外两格处有可在施印后普攻击破的敌将', control, play)

    def mwarrior_seal_expiry(self):
        actor = create_hero('excel_r158', 1)
        healer = create_hero('bard', 1)
        doctor = create_hero('excel_r144', 1)
        first_enemy = create_hero('bard', 2)
        second_enemy = create_hero('bard', 2)
        soldier = create_hero('strategy_infantry', 2)
        battle = self.make_board([(actor, 5, 5), (healer, 5, 6), (doctor, 6, 5),
                                  (first_enemy, 9, 5), (second_enemy, 9, 6), (soldier, 0, 15)],
                                 (healer, first_enemy, second_enemy, actor, doctor))
        actor.current_mana = 1
        control = self.seal_action(actor)
        end_turn = {'type': 'end_turn'}
        self.save_board(battle, actor, '同队吟游诗人先验证暗恶魔治疗反转，敌军队轮位于施印和首个敌英雄轮之间')
        self.assertIn(army_slot_id(2), battle.turn_order_unit_ids)
        self.assertEqual((actor.attribute, actor.race), ('暗', '恶魔'))
        self.assertEqual(actor.current_hp, 1)
        self.play(battle, dict(type='skill', unit_id=healer.unit_id, skill_code='heal',
                              target_unit_id=actor.unit_id))
        self.assertEqual(actor.current_hp, 0.75)
        self.advance(battle, actor)
        seal = actor.get_skill(SEAL)
        self.play(battle, control)
        self.assert_seal(actor, hp=1, mana=1)
        self.assertEqual(seal.cooldown_remaining, 2)
        with self.assertRaises(core.ActionError):
            battle.perform_action(control)

        self.play(battle, end_turn)
        self.assertIs(battle.current_turn_unit(), doctor)
        self.assert_seal(actor, hp=1, mana=1)
        self.assertEqual(seal.cooldown_remaining, 1)
        self.play(battle, dict(type='skill', unit_id=doctor.unit_id, skill_code='malicious_mana',
                              target_unit_id=actor.unit_id))
        self.assert_seal(actor, hp=1, mana=5)
        turns_before_army = battle.completed_turns
        self.play(battle, end_turn)
        self.assertEqual(battle.completed_turns, turns_before_army + 2)
        self.assertIs(battle.current_turn_unit(), healer)
        self.assert_seal(actor, hp=1, mana=5)
        self.assertEqual(seal.cooldown_remaining, 1)

        self.play(battle, end_turn)
        self.assertIs(battle.current_turn_unit(), first_enemy)
        self.assert_seal(actor, hp=1, mana=5)
        self.assertEqual(seal.cooldown_remaining, 1)
        self.play(battle, end_turn)
        self.assertIs(battle.current_turn_unit(), second_enemy)
        self.assertFalse(actor.has_status(SEAL_STATUS))
        self.assertEqual(self.stats(actor), BASE_STATS)
        self.assertEqual((actor.current_hp, actor.current_mana, actor.max_mana()), (1, 3, 3))
        self.assertEqual(seal.cooldown_remaining, 1)

        self.play(battle, end_turn)
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual(seal.cooldown_remaining, 1)
        with self.assertRaises(core.ActionError):
            battle.perform_action(control)
        self.play(battle, end_turn)
        self.assertEqual(seal.cooldown_remaining, 0)
        self.assertFalse(actor.has_status('恶意回魔后遗症'))
        self.advance(battle, actor)
        self.assertEqual(seal.cooldown_remaining, 0)

        actor.current_hp, actor.current_mana = 0.75, 2
        actor.cannot_heal = True
        self.play(battle, control)
        self.assert_seal(actor, hp=0.75, mana=2)
        self.assertEqual(seal.uses_this_battle, 2)
        self.advance(battle, first_enemy)
        self.assert_seal(actor, hp=0.75, mana=2)
        self.play(battle, end_turn)
        self.assertFalse(actor.has_status(SEAL_STATUS))
        self.assertEqual((self.stats(actor), actor.current_hp, actor.current_mana), (BASE_STATS, 0.75, 2))
        atomic_json(Path('outcome.json'), dict(healer_reversed_hp_loss=0.25,
                    direct_seal_capped_hp_gain=0.25, survived_friendly_and_opponent_army_end=True,
                    expired_on_first_enemy_hero_end=True, externally_filled_mana_before_expiry=5,
                    mana_after_cap_reduction=3, cooldown_sequence=[2, 1, 1, 1, 0, 2],
                    reapplied_under_no_healing=True, reapplication_mana_below_cap_stayed=2))
