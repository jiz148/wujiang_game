"""Keep the shielded opponent's response in a weather-assisted real ambush."""

from pathlib import Path

from hero_audit_zanci_ambush_edges import ZanciAmbushEdges
from wujiang.tactical.engine.core import Position, Trait
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ShieldBeforeAmbush(Trait):
    def __init__(self, target_id):
        super().__init__('奇袭连锁对照盾')
        self.target_id = target_id

    def on_owner_turn_start(self, battle):
        if self.owner.has_status('六武冢奇袭预告'):
            battle.get_unit(self.target_id).shields = 1


class ZanciPurpleAmbush(ZanciAmbushEdges):
    def the_half_piercing_ring_keeps_the_shielded_opponents_evasion(self):
        actor = create_hero('excel_r178', 1)
        defender = create_hero('excel_r168', 2)
        board = self.make_board([(actor, 5, 5), (defender, 9, 8)], (actor, defender))
        actor.current_mana, defender.current_mana = 0, .5
        actor.traits.append(ShieldBeforeAmbush(defender.unit_id).bind(actor))
        board.add_field_effect(SimpleGlobalWeatherEffect('紫炎的霞城', marker='霞'), source=actor)
        self.reach_ambush_choice(board, actor, defender)
        board.perform_action(dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='8,8'))
        window = board.pending_chain
        self.assertIsNotNone(window)
        self.assertEqual((actor.position, window.current_unit_id(), defender.total_shields()),
                         (Position(8, 8), defender.unit_id, 1))
        self.assertIn(defender.unit_id, window.queued_action.payload['piercing_target_unit_ids'])
        escape = dict(type='chain_react', unit_id=defender.unit_id, action_code='evasion', x=10, y=8)
        before = defender.current_hp
        self.play(board, escape)
        self.assertEqual((defender.position, defender.total_shields(), defender.current_hp), (Position(10, 8), 1, before))
        self.assertFalse(defender.has_status('斩次挡击封攻'))
        atomic_json(Path('outcome.json'), dict(reaction=escape, hp=defender.current_hp, shield=defender.total_shields()))
