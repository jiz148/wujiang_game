"""R188's real Remote Dragon Breath preserves hidden identity and the caster's mount."""

from pathlib import Path

from hero_audit_jela_common import JelaCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class JelaBreathHidden(JelaCommonAudit):
    def a_real_remote_breath_hides_enemy_identity_and_excludes_its_own_mount(self):
        actor, mount, hidden, visible = (create_hero(code, side) for code, side in (
            ('excel_r188', 1), ('bard', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        mount.is_mount = True
        mount.set_footprint_offsets([(0, 0), (1, 0)])
        board = self.make_board([(actor, 3, 5), (mount, 4, 5), (hidden, 4, 6), (visible, 5, 6)],
                                (actor, visible, hidden, mount))
        actor.position = core.Position(4, 5)
        board.set_mounted_state(actor, mount)
        self.assertIs(board.effect_recipient(actor), mount)
        self.assertCountEqual(board.unit_cells(mount), [core.Position(4, 5), core.Position(5, 5)])
        hidden.max_health = hidden.current_hp = 2
        hidden.base_stats.defense, visible.base_stats.defense = 3, 3
        actor.current_mana = 2
        hidden.add_status(InvincibleUntilActionStatus(), source=hidden)
        mount_hp, visible_hp = mount.current_hp, visible.current_hp
        active = actor.get_skill('remote_dragon_breath')
        selection = self.area((4, 5), (5, 6))
        preview = active.preview(board, actor)
        self.assertTrue(all(point in preview['cells'] for point in selection))
        self.assertIn(visible.unit_id, preview['target_unit_ids'])
        self.assertNotIn(hidden.unit_id, preview['target_unit_ids'])
        self.assertNotIn(mount.unit_id, preview['target_unit_ids'])
        cast = self.skill(actor, active.code, cells=selection)
        self.assertCountEqual(board.build_queued_action(cast).target_unit_ids, [hidden.unit_id, visible.unit_id])
        self.play(board, cast)
        self.assertEqual((actor.current_mana, hidden.current_hp, visible.current_hp, mount.current_hp),
                         (0, 1.5, visible_hp - 0.5, mount_hp))
        self.assertIs(board.mounted_unit_for(actor), mount)
        atomic_json(Path('outcome.json'), dict(action=cast, hidden_hp=hidden.current_hp, visible_hp=visible.current_hp,
                    mount_hp=mount.current_hp, hidden_id_not_exposed=True))
