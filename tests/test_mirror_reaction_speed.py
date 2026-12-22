"""R165 mirror timing across a faster response and a multi-hit copy."""

import random
import unittest
from unittest.mock import patch

from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.storm_spirit import ElectronicStormSkill


class MirrorReactionSpeedTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(3)

    def test_only_faster_skill_can_evade_the_copy(self):
        battle = Battle(width=12, height=12)
        mirror = create_hero("excel_r165", 1)
        caster = create_hero("excel_r165", 2)
        caster.skills.append(ElectronicStormSkill().bind(caster))
        battle.add_unit(mirror, Position(2, 2))
        battle.add_unit(caster, Position(5, 2))
        battle.configure_turn_order([caster.unit_id, mirror.unit_id])
        battle.start_battle()

        def breath(source, target):
            skill = source.get_skill("remote_dragon_breath")
            cells = next(pattern for pattern in skill.patterns(battle, source) if target.position in pattern)
            return dict(type="skill", unit_id=source.unit_id, skill_code=skill.code,
                        cells=[cell.to_dict() for cell in cells])

        battle.perform_action(breath(caster, mirror))
        battle.perform_action(dict(type="chain_react", unit_id=mirror.unit_id,
                                   action_code="mirror_reaction", copied_payload=breath(mirror, caster)))
        window = battle.pending_chain
        self.assertEqual((window.queued_action.actor_id, window.queued_action.speed), (mirror.unit_id, 2))
        self.assertEqual([(opt.action_code, opt.chain_speed) for opt in window.options_by_unit[caster.unit_id]],
                         [("electronic_storm", 3)])
        with self.assertRaises(ActionError):
            battle.perform_action(dict(type="chain_react", unit_id=caster.unit_id, action_code="light_wall",
                                       target_unit_id=caster.unit_id))
        self.assertEqual((caster.current_hp, mirror.current_hp), (caster.max_health, mirror.max_health))
        battle.perform_action(dict(type="chain_react", unit_id=caster.unit_id,
                                   action_code="electronic_storm", x=7, y=2))
        self.assertIsNone(battle.pending_chain)
        self.assertEqual((caster.position, caster.current_hp), (Position(7, 2), caster.max_health))
        self.assertLess(mirror.current_hp, mirror.max_health)

    def test_copied_smash_segments_keep_speed_two_and_original_keeps_one(self):
        battle = Battle(width=12, height=12)
        mirror = create_hero("excel_r165", 1)
        caster = create_hero("excel_r203", 2)
        guard = create_hero("excel_r165", 2)
        for unit, x in ((mirror, 4), (caster, 5), (guard, 3)):
            battle.add_unit(unit, Position(x, 4))
            unit.current_hp = unit.max_health = 10
        battle.configure_turn_order([caster.unit_id, mirror.unit_id, guard.unit_id])
        battle.start_battle()
        with patch.object(battle, "create_reaction_window", wraps=battle.create_reaction_window) as windows:
            battle.perform_action(dict(type="skill", unit_id=caster.unit_id, skill_code="drsmash"))
            battle.perform_action(dict(type="chain_react", unit_id=mirror.unit_id, action_code="mirror_reaction",
                                       copied_payload=dict(type="skill", unit_id=mirror.unit_id, skill_code="drsmash")))
            self.assertLess(guard.current_hp, guard.max_health)
            self.assertEqual(mirror.current_hp, mirror.max_health)
            self.assertEqual(battle.pending_chain.queued_action.actor_id, caster.unit_id)
            self.assertIn("light_wall", {o.action_code for o in battle.pending_chain.options_by_unit[mirror.unit_id]})
            while battle.pending_chain:
                battle.perform_action({"type": "chain_skip"})
        segments = [call.args[0] for call in windows.call_args_list
                    if call.args[0].payload.get("effect_code") == "drsmash_segment"]
        self.assertEqual({(a.actor_id, a.speed) for a in segments}, {(mirror.unit_id, 2), (caster.unit_id, 1)})
        self.assertLess(mirror.current_hp, mirror.max_health)
