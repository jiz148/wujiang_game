"""R166 standard positioning and actual automatic wind on the next owner turn."""

from pathlib import Path

from hero_audit_electric_common import ElectricCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ElectricPositionAudit(ElectricCommonAudit):
    def standard_moves_to_catch_an_enemy_without_catching_an_ally(self):
        actor, enemy, ally = (create_hero(code, side) for code, side in
                              (('excel_r166', 1), ('elite_soldier', 2), ('elite_soldier', 1)))
        actor.current_mana, actor.cannot_attack = 0, True
        battle = self.make_board([(actor, 5, 5), (enemy, 9, 5), (ally, 1, 5)], (actor, enemy, ally))
        for unit in (enemy, ally):
            unit.max_health = unit.current_hp = 8
            unit.base_stats.defense = 4
        self.assertIsNone(battle.pending_chain)
        self.assertTrue(all(not unit.has_status('电风') for unit in (enemy, ally)))
        self.save_board(battle, actor, '本轮无魔无普攻；西边下次自动电风会伤友军，东边只会命中敌人')

        def play(board, action):
            source, foe, friend = (board.get_unit(unit.unit_id) for unit in (actor, enemy, ally))
            self.assertEqual((action['type'], action['unit_id']), ('move', source.unit_id))
            self.play(board, action)
            landing = source.position.to_dict()
            self.assertEqual((foe.current_hp, friend.current_hp), (8, 8))
            self.advance(board, source)
            return dict(landing=landing, enemy_hp=foe.current_hp, ally_hp=friend.current_hp,
                        enemy_sealed=foe.has_status('电风'), ally_sealed=friend.has_status('电风'),
                        actor_mana=source.current_mana, active_cooldown=source.get_skill('electric_wind').cooldown_remaining)

        east = dict(type='move', unit_id=actor.unit_id, x=7, y=5)
        west = dict(east, x=3)
        lower = play(self.restore(), west)
        better = play(battle, east)
        self.assertEqual((lower['enemy_hp'], lower['ally_hp'], lower['enemy_sealed'], lower['ally_sealed']),
                         (8, 7.75, False, True))
        self.assertEqual((better['enemy_hp'], better['ally_hp'], better['enemy_sealed'], better['ally_sealed']),
                         (7.75, 8, True, False))

        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(east=east, west=west, manual_east=better, manual_west=lower, standard_choice=chosen)
        atomic_json(Path('outcome.json'), record)
        settled = play(standard, chosen)
        record['standard_result'] = settled
        atomic_json(Path('outcome.json'), record)
        self.assertEqual({k: v for k, v in settled.items() if k != 'landing'},
                         {k: v for k, v in better.items() if k != 'landing'})
        self.assertEqual((settled['actor_mana'], settled['active_cooldown']), (0, 0))
