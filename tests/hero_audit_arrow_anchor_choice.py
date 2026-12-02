"""Full standard-AI setup of an Arrow King escape anchor."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.arrow_king import RopeAnchorField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ArrowAnchorChoice(MirrorCommonAudit):
    def standard_leaves_an_anchor_far_from_the_pursuer(self):
        actor, pursuer = (create_hero(code, player) for code, player in (('excel_r167', 1), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (pursuer, 6, 5)], (actor, pursuer))
        actor.current_hp = 0.5
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        actor.cannot_attack = True
        actor.get_skill('arrow_rain').cooldown_remaining = 1
        actor.get_skill('binding_shot').cooldown_remaining = 1
        safe = self.skill(actor, 'rope_anchor', x=0, y=5)
        risky = self.skill(actor, 'rope_anchor', x=6, y=4)
        self.save_board(battle, actor, '普通移动已用完、两项压制技在冷却，给低血箭王留一个避开追兵的下一步锚点')

        def place(world, action):
            source = world.get_unit(actor.unit_id)
            self.play(world, action)
            marker, = (field for field in world.field_effects if isinstance(field, RopeAnchorField)
                       and field.source_id == source.unit_id)
            self.assertEqual(source.position, core.Position(5, 5))
            self.assertEqual((source.get_skill('rope_anchor').uses_this_turn, source.current_mana), (1, 4))
            enemies = world.enemy_units(source.player_id)
            distance = min(world.unit_distance_to_cell(enemy, marker.cell) for enemy in enemies)
            self.assertTrue(world.can_place_unit(source, marker.cell, ignore=source, mover=source))
            return dict(mark=marker.cell.to_dict(), nearest_enemy=distance)

        manual_safe = place(battle, safe)
        manual_risky = place(self.restore(), risky)
        self.assertGreaterEqual(manual_safe['nearest_enemy'], 5)
        self.assertEqual(manual_risky['nearest_enemy'], 1)
        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        result = dict(safe=safe, manual_safe=manual_safe, risky=risky, manual_risky=manual_risky, standard=chosen)
        atomic_json(Path('outcome.json'), result)
        self.assertEqual(chosen.get('skill_code'), 'rope_anchor')
        settled = place(standard, chosen)
        self.assertGreaterEqual(settled['nearest_enemy'], 5)
        atomic_json(Path('outcome.json'), result | {'standard_settled': settled})
