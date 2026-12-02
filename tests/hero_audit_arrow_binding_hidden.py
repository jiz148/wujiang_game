"""Binding Shot's secondary physics are independent of target visibility."""

from pathlib import Path

from hero_audit_arrow_binding import ArrowBindingAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ArrowBindingHidden(ArrowBindingAudit):
    def hidden_collateral_is_a_real_anchor_without_a_public_preview(self):
        actor, target, hidden = (create_hero(code, side) for code, side in (
            ('excel_r167', 1), ('bard', 2), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (target, 7, 5), (hidden, 9, 5)], (actor, target))
        hidden.add_status(core.StatusEffect('隐身'))
        self.assertFalse(battle.unit_can_be_selected(hidden, actor=actor)[0])
        skill = actor.get_skill('binding_shot')
        visible = skill.preview(battle, actor)
        self.assertIn(target.unit_id, visible['target_unit_ids'])
        self.assertNotIn(hidden.unit_id, visible['target_unit_ids'])
        cast = self.cast(actor, target)
        self.assertCountEqual(battle.build_queued_action(cast).target_unit_ids, [target.unit_id, hidden.unit_id])
        before = (target.current_hp, hidden.current_hp)
        self.play(battle, cast)
        after = [unit.get_status('束缚击封锁') for unit in (target, hidden)]
        atomic_json(Path('outcome.json'), dict(cast=cast, preview=visible, hidden=hidden.unit_id,
                    hidden_cell=hidden.position.to_dict(), locked_duration=[lock.duration if lock else None for lock in after],
                    hp=[target.current_hp, hidden.current_hp]))
        self.assertNotIn(hidden.position.to_dict(), visible['secondary_cells'])
        self.assertEqual([lock.duration if lock else None for lock in after], [3, 3])
        self.assertEqual((target.current_hp, hidden.current_hp), before)
