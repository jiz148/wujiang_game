"""One actual Claw hit against the covered cells of a mounted recipient."""
from pathlib import Path

from hero_audit_r191_claw import R191ClawAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LacairMountedDamage(R191ClawAudit):
    def two_covered_mount_cells_deal_one_damage_event_to_the_mount(self):
        owner, partner, mount, rider = (create_hero(code, side) for code, side in (
            ('excel_r191', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
        mount.is_mount = True
        mount.set_footprint_offsets([(0, 0), (1, 0)])
        board = self.rule_board([(owner, 4, 5), (partner, 8, 7), (mount, 5, 5), (rider, 5, 6)],
                                (owner, mount, rider, partner))
        rider.position = mount.position
        board.set_mounted_state(rider, mount)
        for unit in (mount, rider):
            unit.current_hp = unit.max_health = 2
            unit.base_stats.defense, unit.current_mana, unit.shields = 4, 0, 1
        owner.current_mana = 0
        move = self.cast(owner, partner, [(5, 5), (6, 5)])
        self.assertIs(board.effect_recipient(rider), mount)
        self.assertEqual(board.build_queued_action(move).target_unit_ids, [mount.unit_id])
        self.play(board, move)
        outcome = dict(action=move, mount_hp=mount.current_hp, rider_hp=rider.current_hp,
                       mount_shields=mount.total_shields(), rider_shields=rider.total_shields())
        atomic_json(Path('outcome.json'), outcome)
        self.assertEqual((outcome['mount_hp'], outcome['mount_shields']), (1, 0))
        self.assertEqual((outcome['rider_hp'], outcome['rider_shields']), (2, 1))
        self.assertIs(board.mounted_unit_for(rider), mount)
        self.assertEqual((owner.position, partner.position), (core.Position(8, 7), core.Position(4, 5)))
