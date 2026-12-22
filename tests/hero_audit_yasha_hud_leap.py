"""R213 public mounting HUD and paid native Leap boundary on a real board."""

import json
from hashlib import sha256
from pathlib import Path

import quickjs

from hero_audit_yasha_native_choices import YashaNativeChoices, Position, core, create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


class YashaHudLeap(YashaNativeChoices):
    def hud_leap_board(self):
        rider, blocker = [create_hero(code, 1) for code in ('excel_r213', 'bard')]
        occupied, adjacent = [create_hero('bard', 2) for _ in range(2)]
        board, ship = self.yasha_board([(rider, 5, 5), (blocker, 7, 5), (occupied, 5, 2), (adjacent, 4, 5)],
                                       (rider, occupied, adjacent, blocker))
        board.blocked_cells.update({(7, 4), (7, 6)})
        return board, rider, ship, blocker, occupied, adjacent

    def mounted_hud_selects_public_ship_and_rider_with_separate_legal_actions(self):
        board, rider, ship, _, _, _ = self.hud_leap_board()
        public = battle_state_for_viewer(board, rider.player_id)
        visible = {unit['id']: unit for unit in public['units']}
        rider_public, ship_public = visible[rider.unit_id], visible[ship.unit_id]
        self.assertEqual(rider_public['base_stats'], dict(attack=3, defense=3, speed=3, attack_range=1, mana=4))
        self.assertEqual(ship_public['base_stats'], dict(attack=4, defense=5, speed=3, attack_range=4, mana=0))
        self.assertEqual((rider_public['mounted_on_unit_id'], ship_public['ridden_by_unit_id']),
                         (ship.unit_id, rider.unit_id))
        self.assertEqual((len(rider_public['occupied_cells']), len(ship_public['occupied_cells'])), (1, 4))
        self.assertEqual(rider_public['position'], ship_public['position'])
        self.assertIn(rider_public['position'], ship_public['occupied_cells'])
        active = {entry['unit_id']: entry for entry in public['active_units']}
        rider_actions = {action['code']: action for action in active[rider.unit_id]['actions']['actions']
                         if action.get('available')}
        ship_actions = {action['code']: action for action in active[ship.unit_id]['actions']['actions']
                        if action.get('available')}
        self.assertTrue({'fly_leap', 'pierce'} <= rider_actions.keys())
        self.assertTrue({'attack', 'yasha_ship_rush'} <= ship_actions.keys())
        self.assertNotIn('fly_leap', ship_actions)
        self.assertNotIn('yasha_ship_rush', rider_actions)
        self.save_board(board, rider, '真实对战公开快照上夜叉与四脚巨船重叠，但各自仍有独立的可选行动。')

        ctx = quickjs.Context()
        ctx.eval(f"const state = {{battle:{json.dumps(public)}, selectedUnitId:'', inspectedUnitId:''}};")
        path = Path(__file__).resolve().parents[1] / 'static' / 'core' / 'net.js'
        source = path.read_bytes()
        ctx.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                           if not line.startswith('import ')))
        rider_id, ship_id = json.dumps(rider.unit_id), json.dumps(ship.unit_id)
        js_occupants = json.loads(ctx.eval('JSON.stringify(unitsAtCell(5,5).map(unit => unit.id))'))
        self.assertCountEqual(js_occupants, [rider.unit_id, ship.unit_id])
        self.assertEqual(ctx.eval('activeOccupantAt(5,5)?.id'), ship.unit_id)
        self.assertEqual(ctx.eval('activeOccupantAt(6,6)?.id'), ship.unit_id)
        self.assertTrue(ctx.eval(f'unitsCanOverlapOnBoard(unitById({rider_id}), unitById({ship_id}))'))
        self.assertGreater(ctx.eval(f'boardPieceZIndex(unitById({rider_id}))'),
                           ctx.eval(f'boardPieceZIndex(unitById({ship_id}))'))
        ctx.eval(f'inspectBoardUnit(unitById({rider_id}), {{openInfo:false,adoptIfControllable:true}})')
        selected_rider = ctx.eval('state.selectedUnitId')
        self.assertEqual((selected_rider, ctx.eval('state.inspectedUnitId')), (rider.unit_id, rider.unit_id))
        ctx.eval('inspectBoardUnit(activeOccupantAt(5,5), {openInfo:false,adoptIfControllable:true})')
        selected_ship = ctx.eval('state.selectedUnitId')
        self.assertEqual((selected_ship, ctx.eval('state.inspectedUnitId')), (ship.unit_id, ship.unit_id))
        self.evidence(rider_base_stats=rider_public['base_stats'], both_occupants=js_occupants,
                      selected_rider=selected_rider, selected_ship=selected_ship,
                      rider_actions=sorted(rider_actions), ship_actions=sorted(ship_actions),
                      exact_browser_source_sha256=sha256(source).hexdigest())

    def paid_native_leap_crosses_one_unit_exactly_three_but_denies_occupied_landing(self):
        board, rider, ship, blocker, occupied, _ = self.hud_leap_board()
        origin, destination = Position(5, 5), Position(8, 5)
        step_one, step_two = Position(6, 5), Position(7, 5)
        self.assertEqual(board.units_at(step_two), [blocker])
        self.assertEqual(board.units_at(occupied.position), [occupied])
        checked_path = board.find_path(rider, destination, max_distance=3, exact_distance=3,
                                       straight_only=True, ignore_units=True)
        self.assertEqual(checked_path, [origin, step_one, step_two, destination])
        ordinary = dict(type='move', unit_id=rider.unit_id, **destination.to_dict())
        short = self.skill(rider, 'fly_leap', x=5, y=3)
        long = self.skill(rider, 'fly_leap', x=1, y=5)
        packed = self.skill(rider, 'fly_leap', **occupied.position.to_dict())
        legal = self.skill(rider, 'fly_leap', **destination.to_dict())
        self.save_board(board, rider, '起点乘骑。相同落点的步行只能经过活着的7,5占位者，飞跃可实际跨过。另一个正好三格的落点已被占据。')
        for denied in (ordinary, short, long, packed):
            with self.assertRaises(core.ActionError):
                board.perform_action(denied)
            self.assertEqual((rider.position, rider.current_mana, rider.get_skill('fly_leap').uses_this_turn),
                             (origin, 4, 0))
            self.assertIs(board.mounted_unit_for(rider), ship)
        blocker_before = (blocker.position, blocker.current_hp)
        self.play(board, legal)
        self.assertEqual((rider.position, rider.current_mana, rider.normal_move_actions_used,
                          rider.get_skill('fly_leap').uses_this_turn), (destination, 3, 0, 1))
        self.assertEqual((blocker.position, blocker.current_hp), blocker_before)
        self.assertIsNone(board.mounted_unit_for(rider))
        self.assertEqual(ship.position, origin)
        self.evidence(actual_units=30, actor=rider.unit_id, actual_leap=legal,
                      traversed_path=[cell.to_dict() for cell in checked_path], intervening_piece=blocker.unit_id,
                      intervening_piece_hp=blocker.current_hp, actual_landing=rider.position.to_dict(), paid=1,
                      ordinary_move_refused=True, short_and_long_refused=True, occupied_exact_landing_refused=True,
                      voluntarily_dismounted=True, ship_stayed=ship.position.to_dict())
