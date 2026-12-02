"""The declaration cap filters one recipient of a friendly area spell."""

from pathlib import Path

from hero_audit_tree_moss_common import TreeMossCommonAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class TreeMossAreaSupport(TreeMossCommonAudit):
    def a_blocked_moss_does_not_cancel_the_other_allys_area_support(self):
        actor, moss, ally, enemy = [create_hero(code, player) for code, player in (
            ('excel_r231', 1), ('excel_r170', 1), ('bard', 1), ('elite_soldier', 2))]
        board = self.make_board([(actor, 5, 5), (moss, 6, 5), (ally, 7, 5), (enemy, 11, 3)], (actor, enemy))
        moss.current_hp = ally.current_hp = 0.5
        moss.current_mana = ally.current_mana = 0
        moss.shields = 1
        attack = self.attack(actor, moss)
        self.play(board, attack)
        self.assertEqual((moss.current_hp, moss.stat('defense'), moss.total_shields()), (0.5, 3, 0))
        aid = self.skill(actor, 'crimson_assistant_wind', cells=[dict(x=x, y=y)
                         for y in range(4, 7) for x in range(6, 12)])
        self.assertCountEqual(board.build_queued_action(aid).target_unit_ids, [moss.unit_id, ally.unit_id])
        self.play(board, aid)
        self.assertEqual((moss.current_hp, moss.current_mana, moss.stat('defense')), (0.5, 0, 3))
        self.assertEqual((ally.current_hp, ally.current_mana, actor.get_skill('crimson_assistant_wind').uses_this_battle),
                         (0.75, 1, 1))
        atomic_json(Path('outcome.json'), dict(attack=attack, support=aid, moss_health=moss.current_hp,
                    moss_mana=moss.current_mana, ally_health=ally.current_hp, ally_mana=ally.current_mana))
