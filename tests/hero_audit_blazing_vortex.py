"""R173 vortex placement, terrain, and turn-end field receipts."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.blazing_fire import FireVortexField
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class BlazingVortexAudit(MirrorCommonAudit):
    @staticmethod
    def area(left, top):
        return [core.Position(x, y).to_dict() for x in range(left, left + 6) for y in range(top, top + 6)]

    @staticmethod
    def field(board):
        return next((effect for effect in board.field_effects if isinstance(effect, FireVortexField)), None)

    @staticmethod
    def restrict_placement_board(actor):
        actor.current_mana = 0
        actor.cannot_attack = actor.cannot_move = True
        actor.get_skill("sky_fire").uses_this_battle = 1
        actor.get_skill("blazing_charge").cooldown_remaining = 3

    def standard_selects_profitable_complete_area(self):
        actor = create_hero("excel_r173", 1)
        east, far = (create_hero("elite_soldier", 2) for _ in range(2))
        ally = create_hero("elite_soldier", 1)
        board = self.make_board([(actor, 4, 3), (east, 10, 4), (far, 11, 6), (ally, 6, 4)],
                                (actor, east, far))
        self.restrict_placement_board(actor)
        before = east.current_hp, far.current_hp, ally.current_hp
        control = self.skill(actor, "fire_vortex", cells=self.area(7, 2))

        def play(world, action):
            source = world.get_unit(actor.unit_id)
            target, later_enemy, friend = (world.get_unit(unit.unit_id) for unit in (east, far, ally))
            queued = world.build_queued_action(action)
            self.assertEqual(len(queued.target_cells), 36)
            self.assertEqual({unit.unit_id for unit in (target, later_enemy)}, set(queued.target_unit_ids))
            self.assertEqual(min(source.position.distance_to(cell) for cell in queued.target_cells), 3)
            self.play(world, action)
            field = self.field(world)
            self.assertEqual((len(field.area), len(field.boundary), field.duration), (36, 20, 2))
            self.assertEqual((target.current_hp, later_enemy.current_hp, friend.current_hp), before)
            self.play(world, {"type": "end_turn"})
            self.assertIs(world.current_turn_unit(), target)
            self.assertEqual(target.current_hp, before[0])
            self.play(world, {"type": "end_turn"})
            self.assertLess(target.current_hp, before[0])
            self.assertEqual((later_enemy.current_hp, friend.current_hp), before[1:])
            self.assertIsNone(self.field(world))
            return dict(recipients=sorted(queued.target_unit_ids), target_hp=target.current_hp,
                        ally_hp=friend.current_hp, mana=source.current_mana)

        self.compare(board, actor, "范3外近7格的两名敌人可同围入区，近处友军可由合法选区保留",
                     control, play)

    def standard_holds_when_the_only_enemy_in_range_is_fire(self):
        actor, immune = create_hero("excel_r173", 1), create_hero("excel_r173", 2)
        ally, distant = create_hero("elite_soldier", 1), create_hero("elite_soldier", 2)
        board = self.make_board([(actor, 4, 3), (immune, 10, 4), (ally, 6, 4), (distant, 15, 8)],
                                (actor, immune))
        self.restrict_placement_board(actor)
        immune.cannot_move = True
        self.assertEqual(immune.attribute, "火")
        self.save_board(board, actor, "可围到的唯一敌人为火属性，另一名敌方完全不在有效面积；不值得交漩涡")
        self.play(board, self.skill(actor, "fire_vortex", cells=self.area(7, 2)))
        self.assertIn(immune.position, self.field(board).area)
        restored = self.restore()
        choice, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), "standard")
        atomic_json(Path("outcome.json"), dict(attribute=immune.attribute, choice=choice))
        self.assertNotEqual(choice.get("skill_code"), "fire_vortex")
        self.play(restored, choice)
        self.assertIsNone(self.field(restored))

    def terrain_borders_block_walk_but_allow_skill_and_flight(self):
        actor = create_hero("excel_r173", 1)
        flyer, distant = create_hero("excel_r020", 2), create_hero("elite_soldier", 2)
        board = self.make_board([(actor, 3, 4), (flyer, 3, 6), (distant, 15, 1)], (actor, flyer))
        self.assertTrue(flyer.has_flying)
        actor.max_health = actor.current_hp = 10
        cells = self.area(4, 2)
        cast = self.skill(actor, "fire_vortex", cells=cells)
        with self.assertRaises(core.ActionError):
            self.play(board, self.skill(actor, "fire_vortex", cells=cells[:-1]))
        with self.assertRaises(core.ActionError):
            self.play(board, self.skill(actor, "fire_vortex", cells=self.area(7, 2)))
        self.play(board, cast)
        field = self.field(board)
        self.assertEqual((len(field.area), len(field.boundary)), (36, 20))
        self.assertNotIn(core.Position(6, 4), field.boundary)

        with self.assertRaises(core.ActionError):
            self.play(board, dict(type="move", unit_id=actor.unit_id, x=4, y=4))
        self.play(board, self.skill(actor, "fly_leap", x=6, y=4))
        self.assertEqual(actor.position, core.Position(6, 4))
        with self.assertRaises(core.ActionError):
            self.play(board, dict(type="move", unit_id=actor.unit_id, x=3, y=4))
        self.play(board, dict(type="move", unit_id=actor.unit_id, x=6, y=5))
        self.assertEqual(actor.position, core.Position(6, 5))
        self.advance(board, flyer)
        self.assertIn(field, board.field_effects)
        self.play(board, dict(type="move", unit_id=flyer.unit_id, x=5, y=6))
        self.assertEqual(flyer.position, core.Position(5, 6))
        atomic_json(Path("outcome.json"), dict(area_size=len(field.area), border=len(field.boundary),
                    source_landing=actor.position.to_dict(), flyer_landing=flyer.position.to_dict()))

    def vortex_uses_current_range(self):
        actor, witness = create_hero("excel_r173", 1), create_hero("elite_soldier", 2)
        board = self.make_board([(actor, 4, 3), (witness, 10, 4)], (actor, witness))
        native = self.skill(actor, "fire_vortex", cells=self.area(7, 2))
        farther = self.skill(actor, "fire_vortex", cells=self.area(8, 2))
        skill = actor.get_skill("fire_vortex")
        self.assertEqual(actor.targeting_range(), 3)
        self.assertTrue(skill.can_use(board, actor, native)[0])
        self.assertFalse(skill.can_use(board, actor, farther)[0])
        # This status uses the same stat hook as native attack-range changes.
        narrower = StatModifierStatus("范围检验：缩短", range_delta=-1)
        actor.add_status(narrower, source=actor)
        narrow = skill.can_use(board, actor, native)
        actor.remove_status(narrower, board)
        actor.add_status(StatModifierStatus("范围检验：增广", range_delta=1), source=actor)
        wider = skill.can_use(board, actor, farther)
        atomic_json(Path("outcome.json"), dict(range=actor.targeting_range(), at_range_2=narrow, at_range_4=wider))
        self.assertEqual(actor.targeting_range(), 4)
        self.assertFalse(narrow[0])
        self.assertTrue(wider[0])
        self.play(board, farther)
        self.assertIn(witness.position, self.field(board).area)

    def burn_only_hits_present_nonfire_turn_owner_and_expires(self):
        for victim_code, side, defend in (("excel_r172", 2, False), ("excel_r172", 2, True),
                                          ("elite_soldier", 1, False)):
            with self.subTest(victim_code=victim_code, side=side, defend=defend):
                actor = create_hero("excel_r173", 1)
                victim, idle, outside = (create_hero(victim_code, side), create_hero("elite_soldier", side),
                                          create_hero("elite_soldier", 2))
                board = self.make_board([(actor, 4, 3), (victim, 10, 4), (idle, 10, 5), (outside, 13, 5)],
                                        (actor, victim))
                victim.current_hp = victim.max_health = 5
                victim.current_mana = 1 if defend else 0
                actor.current_mana = 0
                cast = self.skill(actor, "fire_vortex", cells=self.area(7, 2))
                self.play(board, cast)
                skill = actor.get_skill("fire_vortex")
                self.assertEqual((self.field(board).duration, actor.current_mana, skill.cooldown_remaining),
                                 (2, 0, 3))
                self.advance(board, victim)
                self.assertEqual((victim.current_hp, idle.current_hp, outside.current_hp), (5, 1, 1))
                self.assertEqual((self.field(board).duration, skill.cooldown_remaining), (1, 2))
                actor.add_status(StatModifierStatus("威力检验：加攻", attack_delta=2), source=actor)
                power = actor.stat("attack")
                expected = board.damage_rule.calculate_damage(power, victim.stat("defense"))
                self.assertGreater(expected, 0)
                board.perform_action({"type": "end_turn"})
                if defend:
                    self.assertEqual(board.pending_chain.queued_action.payload["effect_code"], "fire_vortex")
                    self.assertEqual(board.pending_chain.current_unit_id(), victim.unit_id)
                    self.play(board, dict(type="chain_react", unit_id=victim.unit_id, action_code="protection"))
                    self.assertEqual((victim.current_hp, victim.current_mana), (5, 0))
                    self.assertEqual(victim.total_shields(), 0)
                else:
                    self.settle(board)
                    self.assertAlmostEqual(victim.current_hp, 5 - expected)
                self.assertEqual((idle.current_hp, outside.current_hp), (1, 1))
                self.assertIsNone(self.field(board))
                self.assertEqual(skill.cooldown_remaining, 2)
                if not defend and side == 2:
                    with self.assertRaises(core.ActionError):
                        self.play(board, cast)
                    self.advance(board, actor)
                    self.assertEqual(skill.cooldown_remaining, 1)
                    with self.assertRaises(core.ActionError):
                        self.play(board, cast)
                    self.advance(board, actor)
                    self.assertEqual(skill.cooldown_remaining, 0)
                    self.play(board, cast)
                    self.assertEqual((self.field(board).duration, skill.cooldown_remaining), (2, 3))
                atomic_json(Path("outcome.json"), dict(victim=victim.unit_id, hp=victim.current_hp,
                            power=power, prevented=defend, friend=side == actor.player_id))

    def native_fire_is_immune_to_a_vortex_at_its_own_end(self):
        actor, victim = create_hero("excel_r173", 1), create_hero("excel_r173", 2)
        board = self.make_board([(actor, 4, 3), (victim, 10, 4)], (actor, victim))
        self.assertEqual(victim.attribute, "火")
        victim.current_hp = victim.max_health = 5
        victim.current_mana = 1
        self.play(board, self.skill(actor, "fire_vortex", cells=self.area(7, 2)))
        self.advance(board, victim)
        self.assertIn(victim.position, self.field(board).area)
        board.perform_action({"type": "end_turn"})
        opened = board.pending_chain is not None
        self.settle(board)
        atomic_json(Path("outcome.json"), dict(attribute=victim.attribute, hp=victim.current_hp,
                    opens_chain=opened, mana=victim.current_mana))
        self.assertFalse(opened)
        self.assertEqual((victim.current_hp, victim.current_mana), (5, 1))
        self.assertIsNone(self.field(board))
