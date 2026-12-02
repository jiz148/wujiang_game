"""Check genuine detonation choices, separate damage, and evasion."""

from pathlib import Path

from hero_audit_lava_rider import LavaRiderAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.lava_valley_rider import owned_lava_points
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LavaDetonationAudit(LavaRiderAudit):
    @staticmethod
    def choose(board, rider, option):
        board.perform_action(dict(type='damage_choice', unit_id=rider.unit_id, target_unit_id=option))

    def independent_points_and_ai_use(self):
        target, decoy = (create_hero('elite_soldier', 2) for _ in range(2))
        battle, rider = self.lava_board([(target, 8, 5), (decoy, 5, 4)], initial_count=29)
        target.current_hp = target.max_health = decoy.current_hp = decoy.max_health = 16
        target.base_stats.defense = 4
        hawk = self.summon_hawk(battle, rider, code='lava_sad_song')
        battle.perform_action(self.basic(rider, decoy))
        self.settle(battle)
        battle.perform_action(dict(type='move', unit_id=rider.unit_id, x=6, y=5))
        self.settle(battle)
        rider.current_mana = 0
        detonate = dict(type='skill', unit_id=rider.unit_id, skill_code='lava_detonate')
        with self.assertRaises(core.ActionError):
            battle.perform_action(detonate)
        self.cast(battle, rider, 'lava_spray')
        for _ in range(2):
            battle.perform_action(self.basic(hawk, target))
            self.settle(battle)
        self.assertEqual((target.current_hp, target.stat('defense')), (16, 2))
        hawk.add_status(StatModifierStatus('审计临时加攻', attack_delta=2), source=hawk)
        self.assertEqual(hawk.stat('attack'), 5)

        def play(board, action):
            actor = board.get_unit(rider.unit_id)
            enemy = board.get_unit(target.unit_id)
            points = [point for victim, point in owned_lava_points(board, actor) if victim is enemy]
            self.assertEqual([point.attack_at_placement for point in points], [3, 3])
            board.perform_action(action)
            prompt = board.pending_damage_choice
            self.assertEqual(prompt['kind'], 'required_option_selection')
            self.assertEqual(len(prompt['options']), 2)
            if board is battle:
                self.choose(board, actor, prompt['options'][0])
            else:
                board.perform_action(ai.choose_damage_choice_action(board))
            self.assertIn('done', board.pending_damage_choice['options'])
            if board is battle:
                self.choose(board, actor, next(choice for choice in board.pending_damage_choice['options']
                                               if choice != 'done'))
            else:
                board.perform_action(ai.choose_damage_choice_action(board))
            self.settle(board)
            expected = 16 - 2 * board.damage_rule.calculate_damage(5, 2)
            self.assertEqual(enemy.current_hp, expected)
            self.assertFalse(owned_lava_points(board, actor))
            self.assertIsNone(board.pending_damage_choice)
            return dict(hp=enemy.current_hp, selected=2)

        self.compare(battle, rider, '两次无伤鹰击的同源熔岩点，然后鹰实攻从3提高至5，选择逐枚引爆',
                     detonate, play, {'lava_detonate'})

    def detonation_can_be_evaded_from_its_declared_cell(self):
        self.moved_target_resolution(replacement=False)

    def detonation_rechecks_an_entering_recipient(self):
        self.moved_target_resolution(replacement=True)

    def moved_target_resolution(self, *, replacement):
        enemy = create_hero('excel_r145', 2)
        entrant = create_hero('elite_soldier', 2)
        battle, rider = self.lava_board([(enemy, 8, 5), (entrant, 9, 6)], initial_count=29)
        enemy.current_hp = enemy.max_health = 12
        entrant.current_hp = entrant.max_health = 12
        entrant.base_stats.defense = 3
        hawk = self.summon_hawk(battle, rider, code='lava_sad_song')
        battle.perform_action(self.basic(hawk, enemy))
        self.settle(battle)
        self.assertEqual(len(owned_lava_points(battle, rider)), 1)
        before = enemy.current_mana
        battle.perform_action(dict(type='skill', unit_id=rider.unit_id, skill_code='lava_detonate'))
        prompt = battle.pending_damage_choice
        self.choose(battle, rider, prompt['options'][0])
        self.assertIsNotNone(battle.pending_chain)
        window = battle.pending_chain
        self.assertEqual(window.queued_action.target_unit_ids, [enemy.unit_id])
        self.assertEqual(window.queued_action.target_cells, [core.Position(8, 5)])
        if replacement:
            # Reproduce two positional effects before the real window closes.
            battle.move_unit(enemy, core.Position(8, 6), via_skill=True, forced=True, triggered_by_reaction=True)
            self.assertEqual(enemy.position, core.Position(8, 6))
            battle.move_unit(entrant, core.Position(8, 5), via_skill=True, forced=True, triggered_by_reaction=True)
            battle.perform_action({'type': 'chain_skip'})
        else:
            battle.perform_action(dict(type='chain_react', unit_id=enemy.unit_id, action_code='evasion', x=8, y=6))
        self.settle(battle)
        atomic_json(Path('outcome.json'), dict(hp=enemy.current_hp, remaining_mana=enemy.current_mana,
                                              position=enemy.position.to_dict()))
        self.assertEqual(enemy.position, core.Position(8, 6))
        self.assertEqual(enemy.current_mana, before if replacement else before - 0.5)
        self.assertEqual(enemy.current_hp, 12)
        self.assertEqual(entrant.current_hp, 11.5 if replacement else 12)
        self.assertFalse(owned_lava_points(battle, rider))
