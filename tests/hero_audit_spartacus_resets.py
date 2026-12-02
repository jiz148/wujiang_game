"""R196-Q002 resets marked ultimates rather than every capped skill."""

from pathlib import Path

from hero_audit_spartacus_cooperation import SpartacusCooperationAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import HardenSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SpartacusResetAudit(SpartacusCooperationAudit):
    def actual_enemy_displacement_opens_skill_swap_without_granting_cooperation(self):
        owner, friend, enemy = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('bard', 1), ('excel_r304', 2)))
        board = self.make_board([(owner, 5, 5), (friend, 11, 8), (enemy, 8, 5)], (owner, enemy, friend))
        enemy.max_health = enemy.current_hp = 8
        enemy.base_stats.defense, enemy.shields = 5, 0
        owner.current_mana = 2
        board.perform_action(self.skill(owner, 'earth_shatter'))
        self.clear_choices(board)
        self.advance(board, enemy)
        before = self.state(owner)
        hostile = self.skill(enemy, 'exchange', target_unit_id=owner.unit_id)
        board.perform_action(hostile)
        prompts = self.clear_choices(board)
        after = self.state(owner)
        atomic_json(Path('outcome.json'), dict(action=hostile, before=before, after=after, prompts=prompts,
                    source=enemy.position.to_dict()))
        self.assertEqual(prompts, ['optional_swap'])
        self.assertEqual((enemy.position, after), (core.Position(5, 5), before | dict(position=dict(x=8, y=5))))
        self.assertEqual((after['used_ultimate'], after['cap'], after['mana'], after['attack_cap']), (1, 4, 2, 1))

    def actual_allied_displacement_resets_both_ultimates_but_not_a_capped_ordinary_skill(self):
        owner, donor, enemy, witness = (create_hero(code, side) for code, side in (
            ('excel_r196', 1), ('excel_r195', 1), ('bard', 2), ('bard', 1)))
        board = self.make_board([(owner, 5, 5), (donor, 9, 5), (enemy, 11, 5), (witness, 5, 6)],
                                (owner, donor, enemy, witness))
        witness.max_health = witness.current_hp = enemy.max_health = enemy.current_hp = 8
        owner.current_mana = 4
        # Provide one second production ultimate and one controlled normal limit.
        soul = create_hero('excel_r193', 1).get_skill('gladiator_soul').bind(owner)
        normal = HardenSkill().bind(owner)
        normal.max_uses_per_battle = 1
        owner.skills.extend((soul, normal))
        skills = owner.get_skill('earth_shatter'), soul, normal
        self.assertEqual([skill.is_ultimate for skill in skills], [True, True, False])

        def counts():
            return [skill.uses_this_battle for skill in skills]

        for skill in skills:
            board.perform_action(self.skill(owner, skill.code))
            self.clear_choices(board)
        self.assertEqual(counts(), [1, 1, 1])
        self.advance(board, donor)
        gale = self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                          cells=[dict(x=9, y=y) for y in range(4, -1, -1)])
        board.perform_action(gale)
        choices = self.clear_choices(board)
        self.assertEqual(owner.position, core.Position(9, 5))
        refreshed = counts()
        atomic_json(Path('outcome.json'), dict(gale=gale, before=[1, 1, 1], after=refreshed, choices=choices))
        self.assertEqual(refreshed, [0, 0, 1])
        self.advance(board, owner)
        allowed, reason = normal.can_use(board, owner)
        self.assertFalse(allowed)
        self.assertIn('本场战斗使用次数已满', reason)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(owner, normal.code))
        for skill in (soul, skills[0]):
            board.perform_action(self.skill(owner, skill.code))
            self.clear_choices(board)
        self.assertEqual(counts(), [1, 1, 1])
        atomic_json(Path('outcome.json'), dict(gale=gale, before=[1, 1, 1], after=refreshed,
                    choices=choices, next_slot=counts(), ordinary_rejection=reason))
