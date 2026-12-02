"""R157 序曲在仅有其他列夫舞曲时的正式行为。"""

from pathlib import Path

from hero_audit_lev_special import LevSpecialAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LevOwnershipAudit(LevSpecialAudit):
    def prelude_foreign_field_boundary(self):
        owner, actor = (create_hero('excel_r157', 1) for _ in range(2))
        enemy = create_hero('elite_soldier', 2)
        battle = self.make_board([(owner, 6, 6), (actor, 7, 6), (enemy, 8, 7)],
                                 (owner, actor, enemy))
        foreign = self.use_dance(battle, owner, 4, 5)
        self.advance(battle, actor)
        self.assertTrue(foreign.contains(battle, owner))
        self.assertTrue(foreign.contains(battle, actor))
        self.assertEqual(actor.stat('attack'), 5)
        skill = actor.get_skill('prelude')
        attempt = dict(type='skill', unit_id=actor.unit_id, skill_code=skill.code,
                       option_code=foreign.component_id)
        first_options = skill.preview(battle, actor)['selection']['options']
        self.assertEqual(first_options, [])
        with self.assertRaises(core.ActionError) as rejected:
            battle.perform_action(attempt)
        foreign_before = (len(foreign.cells), foreign.owner_turns_left)
        self.assertEqual((foreign_before, actor.attack_actions_per_turn(), skill.uses_this_battle), ((36, 2), 1, 0))

        own = self.use_dance(battle, actor, 5, 5)
        self.assertTrue(own.contains(battle, actor))
        options = [item['code'] for item in skill.preview(battle, actor)['selection']['options']]
        self.assertEqual(options, [own.component_id])
        self.apply(battle, dict(attempt, option_code=own.component_id))
        self.assertEqual((len(foreign.cells), foreign.owner_turns_left), foreign_before)
        self.assertEqual((len(own.cells), own.owner_turns_left), (100, 5))
        self.assertEqual(actor.attack_actions_per_turn(), 3)
        atomic_json(Path('outcome.json'), dict(
            both_inside_foreign=True, foreign_id=foreign.component_id, actor_own_id=own.component_id,
            only_foreign_options=first_options, only_foreign_rejection=str(rejected.exception),
            mixed_ownership_options=options, foreign_after=[len(foreign.cells), foreign.owner_turns_left],
            own_after=[len(own.cells), own.owner_turns_left], actor_attack_allowance=3,
        ))
