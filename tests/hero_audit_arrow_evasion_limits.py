"""The Arrow King's actual Evasion budget in consecutive enemy turns."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ArrowEvasionLimits(MirrorCommonAudit):
    def evasion_is_paid_twice_per_incoming_turn_and_reopens_next_turn(self):
        actor, blocker, first, second = (create_hero(code, side) for code, side in (
            ('excel_r167', 1), ('elite_soldier', 1), ('bard', 2), ('bard', 2)))
        first.base_attack_actions_per_turn, second.base_attack_actions_per_turn = 3, 2
        battle = self.make_board([(first, 3, 5), (second, 0, 8), (actor, 0, 5), (blocker, 0, 4)],
                                 (first, second, actor))
        actor.current_hp = actor.max_health = 8
        actor.current_mana = 1.5
        skill = actor.get_skill('evasion')

        def attack(unit):
            battle.perform_action(dict(type='attack', unit_id=unit.unit_id, target_unit_id=actor.unit_id))
            return {option.action_code for option in battle.pending_chain.options_by_unit.get(actor.unit_id, ())} \
                if battle.pending_chain is not None else set()

        step = dict(type='chain_react', unit_id=actor.unit_id, action_code='evasion')
        self.assertIn('evasion', attack(first))
        with self.assertRaises(core.ActionError):
            battle.perform_action(step | dict(x=0, y=4))
        self.assertEqual((actor.current_mana, skill.uses_this_battle), (1.5, 0))
        self.play(battle, step | dict(x=1, y=5))
        self.assertEqual((actor.position, actor.current_hp, actor.current_mana), (core.Position(1, 5), 8, 1))
        self.assertIn('evasion', attack(first))
        self.play(battle, step | dict(x=0, y=5))
        self.assertEqual((actor.position, actor.current_hp, actor.current_mana, skill.uses_this_battle),
                         (core.Position(0, 5), 8, 0.5, 2))
        self.assertNotIn('evasion', attack(first))
        self.settle(battle)
        after_cap = actor.current_hp
        self.assertLess(after_cap, 8)

        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), second)
        self.assertIn('evasion', attack(second))
        self.play(battle, step | dict(x=0, y=6))
        self.assertEqual((actor.current_hp, actor.current_mana, skill.uses_this_battle), (after_cap, 0, 3))
        self.assertNotIn('evasion', attack(second))
        self.settle(battle)
        self.assertLess(actor.current_hp, after_cap)
        atomic_json(Path('outcome.json'), dict(after_old_turn_cap=after_cap, final_hp=actor.current_hp,
                    mana=actor.current_mana, actual_dodges=skill.uses_this_battle,
                    paid_last_position=actor.position.to_dict()))
