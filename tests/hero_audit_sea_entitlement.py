"""R176 own-turn Sea entitlement, actual costs and boosted choice."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.water_weather import WaterWeatherField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SeaEntitlementAudit(MirrorCommonAudit):
    wave = "sea_emperor_wave"

    def wave_at(self, battle, actor, *targets):
        positions = {target.position for target in targets}
        pattern = next(cells for cells in actor.get_skill(self.wave).patterns(battle, actor)
                       if positions <= set(cells))
        return self.skill(actor, self.wave, cells=[cell.to_dict() for cell in pattern])

    def set_up_free_wave(self, *, lethal=False):
        actor, first, second, friend = (create_hero(code, side) for code, side in (
            ("excel_r176", 1), ("bard", 2), ("bard", 2), ("elite_soldier", 1)))
        second_cell = (13, 5) if lethal else (8, 5)
        board = self.make_board([(actor, 5, 5), (first, 7, 5), (second, *second_cell), (friend, 13, 3)],
                                (actor, friend, second))
        first.current_hp = first.max_health = second.current_hp = second.max_health = 20
        for target in (first, second):
            target.current_mana, target.base_stats.defense = 0, 3
        self.play(board, self.skill(actor, "atlantis"))
        bomb = actor.get_skill("water_dragon_bomb")
        pattern = next(cells for cells in bomb.patterns(board, actor)
                       if not board.effect_units_at_cells(cells, ignore=actor))
        self.play(board, self.skill(actor, bomb.code, cells=[cell.to_dict() for cell in pattern]))
        self.assertEqual(bomb.uses_this_battle, 1)
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(actor.position))
        actor.current_mana = 0 if lethal else 4
        actor.cannot_move, actor.cannot_attack = True, True
        if lethal:
            first.base_stats.defense, first.current_hp = 5, 0.25
        return board, actor, first, second, friend

    def free_wave_adds_one_real_cast_without_spending_the_two_paid_uses(self):
        board, actor, first, second, friend = self.set_up_free_wave()
        choice = self.wave_at(board, actor, first, second)
        self.assertEqual(actor.get_skill(self.wave).mana_cost_for_payload(board, actor, choice), 0)
        self.save_board(board, actor, "纯大海且水龙弹已实际用过，双敌都能被额外水波炮命中")

        def apply(world, selected, *, measure=False):
            owner, target_a, target_b, teammate = [world.get_unit(unit.unit_id)
                                                   for unit in (actor, first, second, friend)]
            wave = owner.get_skill(self.wave)
            hp = [target_a.current_hp, target_b.current_hp]
            self.assertEqual(selected.get("skill_code"), self.wave)
            receipt = world.build_queued_action(selected)
            self.assertCountEqual(receipt.target_unit_ids, [target_a.unit_id, target_b.unit_id])
            started, cpu = perf_counter(), process_time()
            self.play(world, selected)
            sample = [(perf_counter() - started) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((owner.current_mana, wave.uses_this_turn, wave.uses_this_battle), (4, 0, 1))
            self.assertEqual((target_a.current_hp, target_b.current_hp), (hp[0] - 1, hp[1] - 1))
            if measure:
                atomic_json(Path("trigger.json"), dict(requested_units=30, actual_units=len(world.all_units()),
                            seed=self.audit_spec["seed"], candidates=1, choice=selected,
                            verified_components=["SeaEmperorFreeSkillTrait"], samples_wall_cpu_ms=[sample],
                            selection="完整标准AI在实局使用大海恩典，额外正式水波炮零付款"))
            for counter, expected_mana in ((1, 2), (2, 0)):
                self.play(world, choice)
                self.assertEqual((owner.current_mana, wave.uses_this_turn, wave.uses_this_battle),
                                 (expected_mana, counter, counter + 1))
            owner.current_mana = 2
            with self.assertRaises(core.ActionError):
                world.perform_action(choice)
            self.assertEqual((wave.uses_this_turn, owner.current_mana), (2, 2))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(owner, "atlantis"))
            self.advance(world, teammate)
            self.assertIs(world.current_turn_unit(), teammate)
            with self.assertRaises(core.ActionError):
                world.perform_action(choice)
            off_turn = wave.extra_turn_use_provider(world, owner) is not None
            self.assertEqual(wave.mana_cost_for_payload(world, owner, choice), 2)
            self.advance(world, owner)
            self.assertEqual((wave.uses_this_turn, wave.mana_cost_for_payload(world, owner, choice)), (0, 0))
            return dict(targets=[target_a.current_hp, target_b.current_hp], off_turn_free=off_turn,
                        mana=owner.current_mana, battle_uses=wave.uses_this_battle)

        world = self.restore()
        decided, _ = ai.choose_turn_bundle_action(world, world.current_turn_bundle_units(), "standard")
        atomic_json(Path("outcome.json"), dict(manual=choice, standard=decided))
        manual = apply(board, choice)
        standard = apply(world, decided, measure=True)
        self.assertEqual(standard, manual)
        self.assertFalse(manual["off_turn_free"])
        atomic_json(Path("outcome.json"), dict(manual=manual, standard=standard, standard_action=decided))

    def local_nonsea_weather_blocks_only_inside_its_coverage(self):
        actor, rival = create_hero("excel_r176", 1), create_hero("bard", 2)
        board = self.make_board([(actor, 5, 5), (rival, 7, 5)], (actor, rival))
        rain_cell = core.Position(6, 5)
        board.add_field_effect(WaterWeatherField("暴雨", [rain_cell], duration=8), source=rival)
        self.play(board, self.skill(actor, "atlantis"))
        wave = actor.get_skill(self.wave)
        actor.current_mana, rival.current_mana = 0, 0
        self.assertTrue(board.has_weather("暴雨"))
        self.assertFalse(board.unit_in_weather("暴雨", actor))
        self.assertEqual(wave.mana_cost_for_payload(board, actor), 0)
        self.play(board, dict(type="move", unit_id=actor.unit_id, x=6, y=5))
        self.assertTrue(board.unit_in_weather("大海", actor) and board.unit_in_weather("暴雨", actor))
        cost_inside = wave.mana_cost_for_payload(board, actor)
        rejected = False
        try:
            self.play(board, self.wave_at(board, actor, rival))
        except core.ActionError:
            rejected = True
        atomic_json(Path("outcome.json"), dict(cost_inside=cost_inside, rejected=rejected,
                    mana=actor.current_mana, normal_uses=wave.uses_this_turn, all_casts=wave.uses_this_battle))
        self.assertEqual((cost_inside, rejected, wave.uses_this_battle), (2, True, 0))
        self.advance(board, actor)
        self.play(board, dict(type="move", unit_id=actor.unit_id, x=5, y=5))
        self.assertEqual(wave.mana_cost_for_payload(board, actor), 0)
        before_mana = actor.current_mana
        self.play(board, self.wave_at(board, actor, rival))
        self.assertEqual((actor.current_mana, wave.uses_this_turn, wave.uses_this_battle), (before_mana, 0, 1))
        atomic_json(Path("outcome.json"), dict(cost_inside=cost_inside, rejected=rejected,
                    returned_position=actor.position.to_dict(), casts_outside=wave.uses_this_battle))

    def standard_values_a_wave_whose_real_sea_bonus_makes_it_lethal(self):
        board, actor, target, _, _ = self.set_up_free_wave(lethal=True)
        self.assertLess(board.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense")),
                        target.current_hp)
        self.save_board(board, actor, "水波炮原攻不足，对手实余0.25血，纯大海加威力后正式击破")
        control = self.wave_at(board, actor, target)
        self.play(board, control)
        self.assertNotIn(target.unit_id, board.units)
        self.assertEqual(actor.current_mana, 0)
        world = self.restore()
        picked, _ = ai.choose_turn_bundle_action(world, world.current_turn_bundle_units(), "standard")
        self.play(world, picked)
        alive = target.unit_id in world.units
        atomic_json(Path("outcome.json"), dict(manual=control, manual_kill=True, standard=picked, standard_alive=alive))
        self.assertEqual(picked.get("skill_code"), self.wave)
        self.assertFalse(alive)
