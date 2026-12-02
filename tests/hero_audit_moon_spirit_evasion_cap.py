"""Formal R168 Evasion usage, mana and the change of enemy turn."""

from pathlib import Path

from hero_audit_moon_spirit_shots import MoonSpiritShotAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MoonSpiritEvasionCap(MoonSpiritShotAudit):
    def evasion_rejects_occupied_cells_and_reopens_for_the_next_enemy(self):
        actor, blocker, first, second = (create_hero(code, side) for code, side in (
            ('excel_r168', 1), ('elite_soldier', 1), ('bard', 2), ('bard', 2)))
        first.base_attack_actions_per_turn, second.base_attack_actions_per_turn = 3, 2
        battle = self.make_board([(first, 3, 5), (second, 0, 8), (actor, 0, 5), (blocker, 0, 4)],
                                 (first, second, actor))
        actor.current_hp, actor.max_health, actor.current_mana = 8, 8, 1.5
        evasion = actor.get_skill('evasion')

        def incoming(unit):
            battle.perform_action(self.attack(unit, actor))
            if battle.pending_chain is None:
                return set()
            return {option.action_code for option in battle.pending_chain.options_by_unit.get(actor.unit_id, ())}

        reaction = dict(type='chain_react', unit_id=actor.unit_id, action_code='evasion')
        self.assertIn('evasion', incoming(first))
        with self.assertRaises(core.ActionError):
            battle.perform_action(reaction | dict(x=0, y=4))
        self.assertEqual((actor.current_mana, evasion.uses_this_battle), (1.5, 0))
        self.play(battle, reaction | dict(x=1, y=5))
        self.assertEqual((actor.position, actor.current_hp, actor.current_mana), (core.Position(1, 5), 8, 1))
        self.assertIn('evasion', incoming(first))
        self.play(battle, reaction | dict(x=0, y=5))
        self.assertEqual((actor.position, actor.current_hp, actor.current_mana, evasion.uses_this_battle),
                         (core.Position(0, 5), 8, 0.5, 2))
        self.assertNotIn('evasion', incoming(first))
        self.settle(battle)
        after_limit = actor.current_hp
        self.assertLess(after_limit, 8)

        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), second)
        self.assertIn('evasion', incoming(second))
        self.play(battle, reaction | dict(x=0, y=6))
        self.assertEqual((actor.current_hp, actor.current_mana, evasion.uses_this_battle), (after_limit, 0, 3))
        self.assertNotIn('evasion', incoming(second))
        self.settle(battle)
        self.assertLess(actor.current_hp, after_limit)
        self.assertEqual(self.arcana(actor).arcana_points, 0)
        atomic_json(Path('outcome.json'), dict(after_old_turn_cap=after_limit, final_hp=actor.current_hp,
                    mana=actor.current_mana, actual_dodges=evasion.uses_this_battle, arcana_points=0))
