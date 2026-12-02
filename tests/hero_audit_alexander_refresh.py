"""Two legal allied formations reapply one Alexander bonus."""

from pathlib import Path

from hero_audit_alexander_traits import AlexanderTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class AlexanderRefresh(AlexanderTraitsAudit):
    def two_allied_formations_apply_one_bonus_and_refresh_the_same_clock(self):
        actor, donor, first, second, enemy = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('excel_r193', 1), ('excel_r195', 1), ('excel_r195', 1), ('bard', 2)))
        world = self.make_board([(actor, 1, 6), (donor, 3, 6), (first, 7, 6), (second, 10, 6), (enemy, 12, 6)],
                                (first, second, actor, enemy, donor))
        base = self.stats(actor)
        states, actions = [], []
        for source, x, destination in ((first, 7, 8), (second, 10, 9)):
            self.assertIs(world.current_turn_unit(), source)
            gale = self.skill(source, 'gladiator_gale', choice_code=f'swap:{donor.unit_id}',
                              cells=[dict(x=x, y=y) for y in range(5, 0, -1)])
            world.perform_action(gale)
            self.resolve_windows(world)
            self.formation(world, donor, actor, enemy, (core.Position(destination, 6), core.Position(x, 7)))
            states.append(self.stats(actor))
            actions.append(gale)
            if source is first:
                self.advance(world, second)
        self.advance(world, actor)
        self.assertEqual(self.stats(actor), states[-1])
        self.advance(world, enemy)
        end = self.stats(actor)
        atomic_json(Path('outcome.json'), dict(base=base, formation_gales=actions, moved=states, expired=end))
        boosted = base | dict(attack=base['attack'] + 1, defense=base['defense'] + 1, duration=1)
        self.assertEqual(states, [boosted | dict(position=dict(x=x, y=6)) for x in (8, 9)])
        self.assertEqual(end, base | dict(position=dict(x=9, y=6)))
