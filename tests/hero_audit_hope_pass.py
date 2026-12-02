"""R175 final-form path settlement and standard-AI movement choice."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class HopePassAudit(MirrorCommonAudit):
    def enter_lightning_form(self, board, actor):
        actor.mana_points = 20
        self.play(board, self.skill(actor, "hope_ultimate"))
        for _ in range(5):
            self.play(board, self.skill(actor, "hope_flash"))
        self.play(board, self.skill(actor, "hope_lightning_emperor"))
        self.assertEqual((actor.name, actor.mana_points), ("电光皇。霍普", 0))

    @staticmethod
    def move_through(actor):
        return dict(type="move", unit_id=actor.unit_id, path=[dict(x=6, y=5), dict(x=7, y=5)])

    def crossing_stays_at_the_declared_cell_after_evasion(self):
        actor, victim, anchor = (create_hero(code, side) for code, side in (
            ("excel_r175", 1), ("excel_r168", 2), ("elite_soldier", 2)))
        board = self.make_board([(actor, 5, 5), (victim, 6, 5), (anchor, 13, 3)], (actor, victim, anchor))
        self.enter_lightning_form(board, actor)
        actor.max_health, actor.current_hp = 10, 2
        victim.max_health, victim.current_hp, victim.current_mana = 10, 8, 4
        self.save_board(board, actor, "同一路径穿过敌方有回避的真将，比较原格保留与实际回避离格")
        action = self.move_through(actor)

        def begin(world):
            world.perform_action(action)
            self.assertIsNotNone(world.pending_chain)
            queued = world.pending_chain.queued_action
            self.assertEqual(queued.target_cells, [core.Position(6, 5)])
            self.assertEqual(queued.target_unit_ids, [victim.unit_id])
            self.assertEqual(world.get_unit(actor.unit_id).position, core.Position(7, 5))
            return world.pending_chain

        begin(board)
        self.settle(board)
        unchanged = self.restore()
        window = begin(unchanged)
        self.assertEqual(window.current_unit_id(), victim.unit_id)
        self.assertIn("evasion", {option.action_code for option in window.options_by_unit[victim.unit_id]})
        evade = dict(type="chain_react", unit_id=victim.unit_id, action_code="evasion", x=6, y=4)
        self.play(unchanged, evade)
        escaped, healer = (unchanged.get_unit(unit.unit_id) for unit in (victim, actor))
        repeat = self.restore()
        repeat_owner, repeat_victim = (repeat.get_unit(unit.unit_id) for unit in (actor, victim))
        repeat_owner.add_status(StatModifierStatus("移动速度对照", speed_delta=-2), source=repeat_owner)
        self.assertEqual((repeat_owner.stat("speed"), repeat_owner.normal_move_actions_per_turn()), (4, 4))
        twice = {**action, "path": action["path"] * 2}
        self.play(repeat, twice)
        atomic_json(Path("outcome.json"), dict(move=action, evasion=evade,
                    stayed=[victim.current_hp, actor.current_hp],
                    escaped=[escaped.position.to_dict(), escaped.current_hp, healer.current_hp],
                    repeated=[repeat_victim.current_hp, repeat_owner.current_hp]))
        self.assertLess(victim.current_hp, 8)
        self.assertEqual(actor.current_hp - 2, 8 - victim.current_hp)
        self.assertEqual((escaped.position, escaped.current_hp, healer.current_hp), (core.Position(6, 4), 8, 2))
        self.assertEqual((8 - repeat_victim.current_hp, repeat_owner.current_hp - 2),
                         (2 * (8 - victim.current_hp), 2 * (actor.current_hp - 2)))

    def standard_uses_a_crossing_that_can_actually_kill_and_heal(self):
        actor, prey, anchor = (create_hero(code, side) for code, side in (
            ("excel_r175", 1), ("elite_soldier", 2), ("elite_soldier", 2)))
        board = self.make_board([(actor, 5, 5), (prey, 6, 5), (anchor, 13, 3)], (actor, anchor))
        self.enter_lightning_form(board, actor)
        actor.max_health, actor.current_hp = 10, 2
        actor.cannot_use_skills, actor.cannot_attack = True, True
        prey.current_hp, prey.current_mana, prey.base_stats.defense = 0.5, 0, 3
        board.blocked_cells.update((x, y) for x in range(3, 9) for y in (4, 6))
        board.blocked_cells.update({(3, 5), (8, 5)})
        self.save_board(board, actor, "只能移动或交班，向东实际穿死敌人并治疗，向西安全但没有穿人收益")

        def settle_move(world, action, record=False):
            owner = world.get_unit(actor.unit_id)
            started, cpu_started = perf_counter(), process_time()
            self.play(world, action)
            sample = [(perf_counter() - started) * 1000, (process_time() - cpu_started) * 1000]
            defeated = prey.unit_id not in world.units
            outcome = dict(action=action, position=owner.position.to_dict(), hp=owner.current_hp,
                           defeated=defeated, move_actions=owner.normal_move_actions_used)
            if record and defeated:
                atomic_json(Path("trigger.json"), dict(requested_units=30, actual_units=30,
                            seed=self.audit_spec["seed"], candidates=2, choice=action,
                            verified_components=["HopeLightningEmperorForm"],
                            samples_wall_cpu_ms=[sample], selection="真实普通移动穿过敌人并实际击破回报"))
            return outcome

        hit = settle_move(board, self.move_through(actor), record=True)
        self.assertEqual((hit["hp"], hit["defeated"], hit["move_actions"]), (2.5, True, 1))
        avoid = settle_move(self.restore(), dict(type="move", unit_id=actor.unit_id, x=4, y=5))
        self.assertEqual((avoid["hp"], avoid["defeated"]), (2, False))
        current = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(current, list(current.current_turn_bundle_units()), "standard")
        actual = settle_move(current, chosen)
        atomic_json(Path("outcome.json"), dict(manual_crossing=hit, manual_detour=avoid, standard=actual))
        self.assertEqual((actual["hp"], actual["defeated"], actual["move_actions"]), (2.5, True, 1))
