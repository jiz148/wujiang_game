"""R380 shared actions, with actual standard AI on signed thirty-unit positions."""
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class PenitentSupportAudit(MirrorCommonAudit):
    @staticmethod
    def ward(actor, friend):
        return dict(type="chain_react", unit_id=actor.unit_id, action_code="light_wall",
                    target_unit_ids=[friend.unit_id])

    @staticmethod
    def attack(actor, target):
        return dict(type="attack", unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def advance_reaction(self, board, actor):
        for _ in range(30):
            window = board.pending_chain
            if window is None or window.current_unit_id() == actor.unit_id:
                return window
            board.perform_action({"type": "chain_skip"})
        self.fail("反应者超出实际单位数")

    def standard_light_wall_prevents_a_lethal_hit(self):
        caster, ally, enemy = (create_hero(code, side) for code, side in
                               (("excel_r380", 1), ("elite_soldier", 1), ("bard", 2)))
        board = self.make_board([(caster, 4, 5), (ally, 7, 5), (enemy, 7, 4)], (enemy, caster, ally))
        self.assertEqual((caster.targeting_range(), caster.get_skill("light_wall").chain_speed), (3, 2))
        caster.current_mana, ally.current_hp, enemy.base_stats.attack = 1, 0.25, 10
        incoming = self.attack(enemy, ally)
        board.perform_action(incoming)
        window = self.advance_reaction(board, caster)
        self.assertIsNotNone(window)
        self.assertEqual(window.current_unit_id(), caster.unit_id)
        self.assertEqual(window.queued_action.target_unit_ids, [ally.unit_id])
        self.save_board(board, caster, "R380：范3直线上仅1魔，友军正面临致命普攻，实际打开光墙窗口")
        control = self.ward(caster, ally)

        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(ally.unit_id, skipped.units)
        self.assertEqual(skipped.get_unit(caster.unit_id).current_mana, 1)

        def commit(world, action):
            source, ward = (world.get_unit(piece.unit_id) for piece in (caster, ally))
            self.assertEqual(action, control)
            self.play(world, action)
            self.assertEqual((ward.current_hp, ward.total_shields(), source.current_mana), (0.25, 0, 0))
            self.assertEqual(source.get_skill("light_wall").uses_this_battle, 1)
            return dict(action=action, hp=ward.current_hp, shields=ward.total_shields(), mana=source.current_mana)

        manual = commit(board, control)
        standard = self.restore()
        source = standard.get_unit(caster.unit_id)
        options = standard.reaction_snapshot_for(source)["actions"]
        start = perf_counter(), process_time()
        choice = ai.choose_chain_reaction(standard, source, options, "standard")
        duration = [(perf_counter() - start[0]) * 1000, (process_time() - start[1]) * 1000]
        selected = commit(standard, choice)
        self.assertEqual(selected, manual)
        atomic_json(Path("outcome.json"), dict(incoming=incoming, skipped_destroyed=True, manual=manual, standard=selected))
        atomic_json(Path("trigger.json"), dict(requested_units=30, actual_units=30, seed=self.audit_spec["seed"],
                    verified_components=["light_wall"], candidates=len(options), samples_wall_cpu_ms=[duration],
                    choice=choice, selection="实际致命普攻的完整标准反应选择"))

    def light_wall_self_geometry_and_chain_expiry(self):
        geometry = (
            ("self", (4, 5), 1, True), ("off_line", (6, 6), 1, False),
            ("out_of_range", (8, 5), 1, False), ("underfunded", (7, 5), 0.5, False),
        )
        trials = {}
        for label, (x, y), mana, legal in geometry:
            caster, enemy = create_hero("excel_r380", 1), create_hero("bard", 2)
            ward = caster if label == "self" else create_hero("elite_soldier", 1)
            pieces = [(caster, 4, 5), (enemy, x, y - 1)]
            if ward is not caster:
                pieces.append((ward, x, y))
            board = self.make_board(pieces, (enemy, caster, ward) if ward is not caster else (enemy, caster))
            caster.current_mana, ward.current_hp, enemy.base_stats.attack = mana, 0.25, 10
            incoming = self.attack(enemy, ward)
            board.perform_action(incoming)
            window = board.pending_chain
            choices = [] if window is None else window.options_by_unit.get(caster.unit_id, ())
            offered = any(option.action_code == "light_wall" for option in choices)
            self.assertEqual(offered, legal)
            if legal:
                self.advance_reaction(board, caster)
                self.play(board, self.ward(caster, ward))
                self.assertEqual((ward.current_hp, caster.current_mana, ward.total_shields()), (0.25, 0, 0))
            else:
                self.settle(board)
                self.assertNotIn(ward.unit_id, board.units)
                self.assertEqual(caster.current_mana, mana)
            trials[label] = dict(offered=offered, hp=ward.current_hp, mana=caster.current_mana)

        caster, ally, enemy = (create_hero(code, side) for code, side in
                               (("excel_r380", 1), ("excel_r164", 1), ("excel_r165", 2)))
        board = self.make_board([(caster, 5, 5), (ally, 8, 5), (enemy, 10, 5)], (enemy, caster, ally))
        caster.current_mana, ally.current_mana, enemy.current_mana, ally.shields = 1, 1, 2, 0
        incoming = self.skill(enemy, "remote_dragon_breath",
                              cells=[dict(x=x, y=y) for x in (8, 9) for y in (5, 6)])
        board.perform_action(incoming)
        commands = {caster.unit_id: self.ward(caster, ally),
                    ally.unit_id: dict(type="chain_react", unit_id=ally.unit_id, action_code="evasion", x=8, y=4)}
        initial_hp = ally.current_hp
        response_order = []
        for _ in range(30):
            if not commands:
                break
            self.assertIsNotNone(board.pending_chain)
            actor = board.pending_chain.current_unit_id()
            command = commands.pop(actor, {"type": "chain_skip"})
            board.perform_action(command)
            if command["type"] == "chain_react":
                response_order.append(command["action_code"])
        self.assertEqual(commands, {})
        self.settle(board)
        self.assertCountEqual(response_order, ["light_wall", "evasion"])
        self.assertTrue(any(f"{ally.name} 获得了 1 层临时护盾" in line for line in board.logs))
        self.assertEqual((caster.current_mana, ally.current_hp, ally.total_shields(), ally.position),
                         (0, initial_hp, 0, core.Position(8, 4)))
        atomic_json(Path("outcome.json"), dict(geometry=trials, response_order=response_order,
                    expiry=dict(safe_at=ally.position.to_dict(), hp=ally.current_hp, shield=ally.total_shields(), mana=caster.current_mana)))

    def standard_drain_chooses_real_mana_and_obeys_its_limits(self):
        caster, charged, empty, off_line, out_of_range, ally = (create_hero(code, side) for code, side in (
            ("excel_r380", 1), ("bard", 2), ("bard", 2), ("bard", 2), ("bard", 2), ("bard", 1)))
        board = self.make_board([(caster, 5, 5), (charged, 8, 5), (empty, 5, 7), (off_line, 7, 6),
                                 (out_of_range, 9, 5), (ally, 5, 3)], (caster, charged, empty, ally))
        for code in ("god_declaration", "penitent_shackle"):
            skill = caster.get_skill(code)
            skill.sync_turn_scope(board)
            skill.uses_this_turn = 1
        caster.get_skill("moon_dark_side").uses_this_battle = 1
        caster.attacks_used = caster.attack_actions_per_turn()
        caster.normal_move_actions_used = caster.normal_move_actions_per_turn()
        caster.current_mana, charged.current_mana, empty.current_mana = 0, 3, 0
        for target in (off_line, out_of_range, ally):
            target.current_mana = 3
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(caster, "drain_mana", target_unit_id=target.unit_id))
            self.assertEqual((caster.current_mana, target.current_mana), (0, 3))
        control = self.skill(caster, "drain_mana", target_unit_id=charged.unit_id)
        origin_hp = charged.current_hp

        def commit(world, action):
            source, target, decoy = (world.get_unit(piece.unit_id) for piece in (caster, charged, empty))
            self.assertEqual(action["target_unit_id"], target.unit_id)
            self.play(world, action)
            skill = source.get_skill("drain_mana")
            self.assertEqual((source.current_mana, target.current_mana, target.current_hp, decoy.current_mana,
                              skill.uses_this_turn), (1, 2, origin_hp, 0, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            self.advance(world, source)
            source.current_mana = source.max_mana() - 0.25
            target.current_mana = 0.5
            self.play(world, control)
            self.assertEqual((source.current_mana, target.current_mana, target.current_hp, skill.uses_this_turn),
                              (source.max_mana(), 0, origin_hp, 1))
            return dict(target=target.unit_id, target_hp=target.current_hp, capped_mana=source.current_mana,
                        first_mana=[1, 2], next_turn_mana=[source.current_mana, target.current_mana])

        self.compare(board, caster, "R380：已消耗普攻、移动及其他主动技能，范3直线上零魔者与有魔者并存", control, commit)
        negatives = {}
        for defense in ("shield", "magic_immunity"):
            world = self.restore()
            source, target = world.get_unit(caster.unit_id), world.get_unit(charged.unit_id)
            if defense == "shield":
                target.shields = 1
            else:
                target.magic_immunity = True
            self.play(world, control)
            self.assertEqual((source.current_mana, target.current_mana, target.total_shields()), (0, 3, 0))
            negatives[defense] = dict(mana=[source.current_mana, target.current_mana], shield=target.total_shields())
        atomic_json(Path("drain-defenses.json"), negatives)

