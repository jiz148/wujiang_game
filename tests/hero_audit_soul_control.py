"""Record battle-end state when the only enemy is temporarily taken over."""
from pathlib import Path

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FinalOpponent(Factory):
    def captured_alive(self):
        battle = core.Battle(width=10, height=10)
        actor, target = create_hero('excel_r078', 1), create_hero('elite_soldier', 2)
        battle.add_unit(actor, core.Position(3, 3))
        battle.add_unit(target, core.Position(4, 3))
        battle.configure_turn_order([actor.unit_id, target.unit_id])
        battle.start_battle()
        slot = battle.unit_turn_slot_id(target)
        hp = target.current_hp
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code='soul_control',
                                   target_unit_id=target.unit_id, **target.position.to_dict()))
        self.settle(battle)
        self.assertTrue(target.alive)
        self.assertEqual(target.current_hp, hp)
        self.assertEqual(target.player_id, actor.player_id)
        self.assertEqual(battle.unit_turn_slot_id(target), slot)
        self.assertEqual(target.get_status('操纵').duration, 3)
        atomic_json(Path('outcome.json'), dict(winner=battle.winner, reason=battle.win_reason_code,
                    target_hp=target.current_hp, target_alive=target.alive, target_side=target.player_id,
                    original_slot=slot, remaining_own_turns=target.get_status('操纵').duration))
