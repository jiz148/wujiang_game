"""Claw targets on the formal mounted-recipient and stealth paths."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LacairMountAudit(MirrorCommonAudit):
    def a_claw_sees_single_mount_choice_but_hits_a_real_hidden_body(self):
        actor, rider, mount, hidden = (create_hero(code, side) for code, side in (
            ('excel_r191', 1), ('bard', 1), ('bard', 1), ('elite_soldier', 2)))
        mount.is_mount = True
        mount.set_footprint_offsets([(0, 0), (1, 0)])
        board = self.make_board([(actor, 4, 5), (rider, 8, 7), (mount, 8, 8), (hidden, 6, 5)],
                                (actor, hidden, mount, rider))
        rider.position = mount.position
        board.set_mounted_state(rider, mount)
        actor.current_mana = 0
        hidden.max_health = hidden.current_hp = 2
        hidden.base_stats.defense, hidden.current_mana, hidden.shields = 3, 0, 1
        hidden.add_status(InvincibleUntilActionStatus(), source=hidden)
        skill = actor.get_skill('gladiator_claw')
        self.assertIs(board.effect_recipient(rider), mount)
        cells = [dict(x=x, y=5) for x in (5, 6)]
        preview = skill.preview(board, actor)
        choices = [option['code'] for option in preview['selection']['choices']]
        self.assertEqual(choices.count(f'swap:{mount.unit_id}'), 1)
        self.assertNotIn(f'swap:{rider.unit_id}', choices)
        self.assertNotIn(hidden.unit_id, preview['target_unit_ids'])
        self.assertTrue(all(cell in preview['cells'] for cell in cells))
        invalid = self.skill(actor, skill.code, choice_code=f'swap:{rider.unit_id}', cells=cells)
        with self.assertRaises(core.ActionError):
            board.perform_action(invalid)
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (0, 0))
        cast = self.skill(actor, skill.code, choice_code=f'swap:{mount.unit_id}', cells=cells)
        self.assertEqual(board.build_queued_action(cast).target_unit_ids, [hidden.unit_id])
        self.play(board, cast)
        self.assertEqual((actor.position, mount.position, rider.position),
                         (core.Position(8, 8), core.Position(4, 5), core.Position(4, 5)))
        self.assertIs(board.mounted_unit_for(rider), mount)
        self.assertCountEqual(board.unit_cells(mount), [core.Position(4, 5), core.Position(5, 5)])
        self.assertEqual((hidden.current_hp, hidden.total_shields(), actor.current_mana, skill.uses_this_turn),
                         (1, 0, 0, 1))
        atomic_json(Path('outcome.json'), dict(action=cast, hidden_hp=hidden.current_hp, hidden_id_visible=False,
                    actor=actor.position.to_dict(), mount=mount.position.to_dict(), rider=rider.position.to_dict()))
