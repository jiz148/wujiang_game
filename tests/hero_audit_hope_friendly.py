"""R175 unqualified crossing damage follows the general friendly-fire rule."""

from pathlib import Path

from hero_audit_hope_pass import HopePassAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class HopeFriendlyAudit(HopePassAudit):
    def crossing_can_damage_allies_and_standard_does_not_farm_them(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in (
            ("excel_r175", 1), ("bard", 1), ("elite_soldier", 2)))
        board = self.make_board([(actor, 5, 5), (ally, 6, 5), (enemy, 13, 3)], (actor, enemy))
        self.enter_lightning_form(board, actor)
        actor.max_health, actor.current_hp = 10, 2
        actor.cannot_use_skills, actor.cannot_attack = True, True
        ally.max_health, ally.current_hp, ally.base_stats.defense = 8, 8, 4
        board.blocked_cells.update((x, y) for x in range(3, 9) for y in (4, 6))
        board.blocked_cells.update({(3, 5), (8, 5)})
        self.save_board(board, actor, "友军是唯一可被穿过的单位，另有不伤友军的合法方向")

        movement = self.move_through(actor)
        self.play(board, movement)
        self.assertEqual(actor.position.to_dict(), {"x": 7, "y": 5})
        manual = dict(action=movement, ally_hp=ally.current_hp, owner_hp=actor.current_hp)
        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, standard.current_turn_bundle_units(), "standard")
        self.play(standard, chosen)
        outcome = dict(action=chosen, ally_hp=standard.get_unit(ally.unit_id).current_hp,
                       owner_hp=standard.get_unit(actor.unit_id).current_hp)
        atomic_json(Path("outcome.json"), dict(manual=manual, standard=outcome))
        self.assertEqual((manual["ally_hp"], manual["owner_hp"]), (7, 3))
        self.assertEqual((outcome["ally_hp"], outcome["owner_hp"]), (8, 2))
