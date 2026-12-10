"""R157 Jupiter: actual mounted recipients and live union movement for a 2x2 body."""

from pathlib import Path
import random

from hero_audit_lev_special import LevSpecialAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LevJupiterBodiesAudit(LevSpecialAudit):
    def fixture(self, pieces, turn_order, *, entry_mounts=0):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.chess_rng = random.Random(seed)
        battle.record_live_visual_events = False
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
        for index in range(30 - len(pieces) - entry_mounts):
            background = create_hero('bard', 1 + index % 2)
            battle.add_unit(background, core.Position(1 + index % 13, 12 + index // 13))
        battle.configure_turn_order([unit.unit_id for unit in turn_order])
        battle.start_battle()
        self.assertEqual(len(battle.all_units()), 30)
        return battle

    @staticmethod
    def jupiter(actor):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='jupiter')

    @staticmethod
    def body_state(battle, unit):
        return dict(unit=unit.unit_id, health=unit.current_hp, position=unit.position.to_dict(),
                    footprint=[cell.to_dict() for cell in battle.unit_cells(unit)],
                    mounted_on=unit.mounted_on_unit_id,
                    bindings=sum(status.name == '木星禁离' for status in unit.statuses))

    def jupiter_uses_the_actual_mount_once_even_if_rider_remounts_in_chain(self):
        replays = {}
        for mode in ('already_mounted', 'remount_in_chain'):
            lev = create_hero('excel_r157', 1)
            rider = create_hero('dragon_rider', 2)
            start_mounted = mode == 'already_mounted'
            order = (lev, rider) if start_mounted else (rider, lev)
            battle = self.fixture([(lev, 4, 7), (rider, 6, 7)], order, entry_mounts=1)
            mount = battle.mounted_unit_for(rider)
            self.assertIsNotNone(mount)
            self.assertEqual((mount.summoner_id, mount.player_id), (rider.unit_id, rider.player_id))
            for unit in (rider, mount):
                unit.max_health = unit.current_hp = 6
            if not start_mounted:
                self.apply(battle, self.move(rider, core.Position(8, 7)))
                self.assertIsNone(battle.mounted_unit_for(rider))
                self.advance(battle, lev)
            lev.current_mana = 1
            field = self.use_dance(battle, lev, 3, 4)
            self.assertTrue(all(field.contains(battle, body) for body in (rider, mount)))
            skill = lev.get_skill('jupiter')
            action = self.jupiter(lev)
            preview_ids = list(skill.preview(battle, lev)['target_unit_ids'])
            score = skill.ai_payload_value(battle, lev, action)
            battle.perform_action(action)
            window = battle.pending_chain
            self.assertIsNotNone(window)
            original_ids = list(window.queued_action.target_unit_ids)
            self.assertCountEqual(original_ids, [mount.unit_id] if start_mounted else [mount.unit_id, rider.unit_id])
            if not start_mounted:
                landing = core.Position(7, 7)
                move = battle.move_unit(rider, landing, via_skill=True, forced=True,
                                        triggered_by_reaction=True, max_distance=1)
                self.assertFalse(move.cancelled)
                self.assertEqual(rider.position, landing)
                self.assertIs(battle.mounted_unit_for(rider), mount)
                self.assertEqual(window.queued_action.target_unit_ids, original_ids)
            self.settle(battle)
            row = dict(action=action, declared=original_ids, preview=preview_ids, standard_payload_score=score,
                       actual_units=30, mount=self.body_state(battle, mount), rider=self.body_state(battle, rider))
            replays[mode] = row
            atomic_json(Path('outcome.json'), dict(replays=replays, seed=self.audit_spec['seed']))
            if start_mounted:
                self.advance(battle, rider)
                self.assertIn(mount, battle.current_turn_bundle_units())
                outside = dict(type='move', unit_id=mount.unit_id,
                               path=[dict(x=x, y=7) for x in (7, 8, 9)])
                try:
                    self.apply(battle, outside)
                except core.ActionError as exc:
                    row['outside_rejection'] = str(exc)
                else:
                    row['outside_rejection'] = None
                legal = self.move(mount, core.Position(6, 8))
                self.apply(battle, legal)
                row.update(legal_move=legal, mount_after_move=self.body_state(battle, mount),
                           rider_after_move=self.body_state(battle, rider))
                self.advance(battle, lev)
                row['mount_after_owner_turn'] = self.body_state(battle, mount)
                atomic_json(Path('outcome.json'), dict(replays=replays, seed=self.audit_spec['seed']))

        for row in replays.values():
            self.assertEqual((row['mount']['health'], row['mount']['bindings']), (5, 1))
            self.assertEqual((row['rider']['health'], row['rider']['bindings']), (6, 0))
            self.assertEqual(row['rider']['mounted_on'], row['mount']['unit'])
        stable = replays['already_mounted']
        self.assertEqual(stable['preview'], [stable['mount']['unit']])
        self.assertLess(stable['standard_payload_score'], replays['remount_in_chain']['standard_payload_score'])
        self.assertTrue(stable['outside_rejection'])
        self.assertEqual(stable['mount_after_move']['position'], {'x': 6, 'y': 8})
        self.assertEqual(stable['rider_after_move']['position'], {'x': 6, 'y': 8})
        self.assertEqual(stable['mount_after_owner_turn']['bindings'], 0)

    def jupiter_large_recipient_can_cross_into_a_dance_cast_after_declaration(self):
        lev, later = create_hero('excel_r157', 1), create_hero('excel_r157', 2)
        wide, late_only = create_hero('excel_r222', 2), create_hero('bard', 2)
        pieces = [(lev, 3, 7), (later, 12, 7), (wide, 6, 4), (late_only, 10, 4)]
        battle = self.fixture(pieces, (lev, later, wide, late_only))
        wide.current_hp = wide.max_health = late_only.current_hp = late_only.max_health = 6
        wide.base_stats.defense = 5
        wide.base_stats.speed = 4
        lev.current_mana = later.current_mana = 1
        original = self.use_dance(battle, lev, 2, 4)
        self.assertTrue(set(battle.unit_cells(wide)) <= original.cells)
        self.assertEqual(len(battle.unit_cells(wide)), 4)
        self.assertFalse(original.contains(battle, later) or original.contains(battle, late_only))
        self.assertEqual(len(battle.field_effects), 1)
        action = self.jupiter(lev)
        declared = battle.build_queued_action(action)
        self.assertEqual(declared.target_unit_ids, [wide.unit_id])
        self.apply(battle, action)
        before = dict(wide=self.body_state(battle, wide), late_only=self.body_state(battle, late_only))
        self.assertEqual((before['wide']['health'], before['wide']['bindings']), (5, 1))
        self.assertEqual((before['late_only']['health'], before['late_only']['bindings']), (6, 0))
        self.advance(battle, later)
        late = self.use_dance(battle, later, 8, 4)
        self.assertTrue(late.contains(battle, late_only))
        self.assertFalse(late.contains(battle, lev))
        self.advance(battle, wide)
        split, landing, wholly_outside = (core.Position(*point) for point in ((7, 4), (8, 4), (6, 2)))
        split_cells = set(battle.unit_cells_at(wide, split))
        union = original.cells | late.cells
        self.assertEqual((len(split_cells & original.cells), len(split_cells & late.cells)), (2, 2))
        self.assertLessEqual(split_cells, union)
        self.assertTrue(set(battle.unit_cells_at(wide, landing)) <= late.cells)
        self.assertTrue(set(battle.unit_cells_at(wide, wholly_outside)).isdisjoint(union))
        partial = core.Position(6, 3)
        reachable = battle.reachable_positions(wide, max_distance=wide.normal_move_distance(),
                                               use_movement_cost=True)
        self.assertIn(split, reachable)
        self.assertIn(landing, reachable)
        self.assertNotIn(wholly_outside, reachable)
        illegal = dict(type='move', unit_id=wide.unit_id, path=[cell.to_dict() for cell in (partial, wholly_outside)])
        with self.assertRaises(core.ActionError) as rejected:
            battle.perform_action(illegal)
        cross = dict(type='move', unit_id=wide.unit_id, path=[cell.to_dict() for cell in (split, landing)])
        self.apply(battle, cross)
        after = dict(wide=self.body_state(battle, wide), late_only=self.body_state(battle, late_only))
        self.advance(battle, late_only)
        row = dict(action=action, declared=list(declared.target_unit_ids),
                   rules=['SEM-R157-03', 'SEM-R157-04'], actual_units=30,
                   first_field=original.component_id, later_field=late.component_id,
                   before_later_field=before, after_cross=after,
                   cross=cross, refused=illegal, reason=str(rejected.exception),
                   split_occupancy={'first': 2, 'later': 2},
                   partially_in_union_reachable=partial in reachable,
                   after_recipient_owner_turn=self.body_state(battle, wide))
        atomic_json(Path('outcome.json'), row)
        self.assertEqual((after['wide']['position'], after['wide']['bindings']), ({'x': 8, 'y': 4}, 1))
        self.assertEqual((after['late_only']['health'], after['late_only']['bindings']), (6, 0))
        self.assertEqual(row['after_recipient_owner_turn']['bindings'], 0)
