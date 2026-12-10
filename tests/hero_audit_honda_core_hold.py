"""R212 same-board reasons to defer irreversible release while flight and free offense still matter."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_honda_choices import HondaChoices, Position, core, create_hero
from wujiang.tools.ai_stress import atomic_json


class HondaCoreHold(HondaChoices):
    @staticmethod
    def movement(actor, destination):
        return dict(type='move', unit_id=actor.unit_id, **destination.to_dict())

    def standard_preserves_release_for_free_drill_and_flight_to_a_fourth_kill(self):
        owner = create_hero('excel_r212', 1)
        drill_targets = [create_hero('bard', 2) for _ in range(3)]
        west, reserve = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(owner, 4, 5), (west, 2, 7), (reserve, 14, 9),
                            *((foe, 6 + offset, 5) for offset, foe in enumerate(drill_targets))],
                           (owner, *drill_targets, west, reserve))
        owner.current_hp = owner.max_health = 8
        for enemy in (*drill_targets, west):
            enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 0.5, 0, 4
        for enemy in drill_targets:
            enemy.physical_immunity = True
        body = set(board.unit_cells(owner))
        occupied = {cell for enemy in drill_targets for cell in board.unit_cells(enemy)}
        blocked_ring = {cell for position in body for cell in board.neighbors(position)} - body - occupied
        board.blocked_cells.update((cell.x, cell.y) for cell in blocked_ring if cell.x != 3)
        board.special_terrain_cells.update((3, y) for y in range(board.height))
        board.blocked_cells.update({(3, 4), (3, 7), (3, 5), (3, 6)})
        drill = self.drill(owner, 6, 5)
        landing = Position(1, 5)
        cross = self.movement(owner, landing)
        release = self.skill(owner, 'honda_limit_release', x=5, y=5)
        self.assertEqual((owner.has_flying, owner.current_mana), (True, 0))
        self.assertFalse(owner.get_skill('sengoku_charge').can_use(board, owner)[0])
        self.assertTrue(owner.get_skill('honda_limit_release').can_use(board, owner, release)[0])
        self.save_board(board, owner, '东侧三名半血物免敌可免费强钻。原形还能飞过西侧墙，普攻击杀第四名敌。提前解除会失去这两个免费动作。')

        def finish_native(world, first):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((first.get('type'), first.get('skill_code')), ('skill', 'strong_drill'))
            self.play(world, first)
            self.assertTrue(all(enemy.unit_id not in world.units for enemy in drill_targets))
            self.play(world, cross)
            self.assertEqual((source.position, source.has_flying, source.current_mana,
                              source.normal_move_actions_used), (landing, True, 0, 1))
            self.play(world, self.strike(source, west))
            self.assertNotIn(west.unit_id, world.units)
            self.assertTrue(source.get_skill('honda_limit_release').can_use(world, source)[0])
            return dict(real_kills=4, mana_spent=0, flight_landing=source.position.to_dict(), release_retained=True)

        alternate = self.restore()
        changed = alternate.get_unit(owner.unit_id)
        self.play(alternate, release)
        self.assertEqual((changed.position, changed.has_flying, changed.current_mana), (Position(5, 5), False, 5))
        with self.assertRaises(core.ActionError):
            alternate.perform_action(drill)
        with self.assertRaises(core.ActionError):
            alternate.perform_action(cross)
        paid_drill = self.skill(changed, 'large_pierce', cells=drill['cells'])
        self.play(alternate, paid_drill)
        self.assertTrue(all(enemy.unit_id not in alternate.units for enemy in drill_targets))
        self.assertEqual((changed.current_mana, alternate.get_unit(west.unit_id).current_hp), (3.5, 0.5))
        self.compare_active(board, owner, drill, finish_native, real_early_release=release,
                            released_paid_east_kills=3, released_paid_east_fee=1.5,
                            released_free_drill_denied=True, released_ordinary_crossing_denied=True)

        flight_board = self.restore()
        flight_source = flight_board.get_unit(owner.unit_id)
        actual_units = len(flight_board.all_units())
        start = flight_source.position
        self.assertEqual((actual_units, flight_source.has_flying, flight_source.normal_move_actions_used),
                         (30, True, 0))
        self.assertFalse(flight_board.fast_ai_simulation)
        wall, cpu = perf_counter(), process_time()
        self.play(flight_board, cross)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((len(flight_board.all_units()), flight_source.position,
                          flight_source.normal_move_actions_used), (actual_units, landing, 1))
        atomic_json(Path('trigger.json'), dict(
            verified_components=['FlyingTrait'], requested_units=30, actual_units=actual_units,
            seed=self.audit_spec['seed'], samples_wall_cpu_ms=[elapsed], candidates=1, choice=cross,
            selection='原形在30单位存档实际普通移动，飞越地形与阻挡格。',
            origin=start.to_dict(), destination=landing.to_dict(), movement_slot_spent=1,
        ))
