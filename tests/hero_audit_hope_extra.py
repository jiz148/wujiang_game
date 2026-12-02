"""R175 checks for current attack power and the shared Pierce preview."""

from pathlib import Path
from unittest.mock import patch

import hero_audit_scorpion_common as scorpion_common
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class HopeExtraAudit(scorpion_common.ScorpionCommonAudit):
    def pierce_uses_the_shared_real_staged_preview(self):
        def fixture_unit(code, side):
            if code == "excel_r174":
                code = "excel_r175"
            return create_hero(code, side)

        with patch.object(scorpion_common, "create_hero", fixture_unit):
            self.pierce_accepts_board_clipping_and_keeps_staged_highlights()

    def victory_sword_uses_current_attack_before_and_after_real_form(self):
        actor, target = create_hero("excel_r175", 1), create_hero("bard", 2)
        board = self.make_board([(actor, 5, 5), (target, 6, 5)], (actor, target))
        actor.mana_points = 9
        target.max_health = target.current_hp = 8
        target.base_stats.defense, target.current_mana = 4, 0
        sword = self.skill(actor, "hope_victory_sword")
        self.play(board, sword)
        first_hit = 8 - target.current_hp
        self.assertEqual((actor.stat("attack"), actor.mana_points, first_hit), (3, 10, 0.25))
        self.play(board, self.skill(actor, "hope_ultimate"))
        self.assertEqual((actor.stat("attack"), actor.mana_points), (5, 0))
        self.advance(board, actor)
        prior_hp = target.current_hp
        self.play(board, sword)
        upgraded_hit = prior_hp - target.current_hp
        self.assertEqual((actor.mana_points, upgraded_hit), (1, 1))
        atomic_json(Path("outcome.json"), dict(target=target.unit_id, defense=target.stat("defense"),
                    before_attack=3, before_hit=first_hit, upgraded_attack=5, upgraded_hit=upgraded_hit))
