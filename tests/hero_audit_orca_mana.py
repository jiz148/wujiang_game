"""R185 upgrade changes the same craft's capacity without restoring mana."""

from pathlib import Path

from hero_audit_orca_upgrade import OrcaUpgradeAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class OrcaManaAudit(OrcaUpgradeAudit):
    def upgrade_only_raises_the_same_crafts_mana_cap(self):
        ship, opponent = create_hero('excel_r185', 1), create_hero('bard', 2)
        board = self.make_board([(ship, 2, 2), (opponent, 8, 3)], (ship, opponent))
        craft = self.summon_mk2(board, ship, 4, 3)
        before = craft.current_mana, craft.max_mana()
        self.assertEqual(before, (0, 0))
        upgrade = self.skill(ship, self.upgrade_code, target_unit_id=craft.unit_id)
        self.play(board, upgrade)
        self.assertIs(board.get_unit(craft.unit_id), craft)
        after = craft.current_mana, craft.max_mana()
        atomic_json(Path('outcome.json'), dict(action=upgrade, craft=craft.unit_id,
                                               current_and_cap_before=before, current_and_cap_after=after))
        self.assertEqual(craft.max_mana(), 5)
        self.assertEqual(craft.current_mana, 0)
