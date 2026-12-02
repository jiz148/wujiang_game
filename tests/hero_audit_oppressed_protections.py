"""R171 protections exercised through ordinary gameplay entry points."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class OppressedProtectionsAudit(MirrorCommonAudit):
    def magic_immunity_blocks_the_independent_freeze(self):
        ice = create_hero('excel_r263', 2)
        people = create_hero('excel_r171', 1)
        witness = create_hero('elite_soldier', 1)
        board = self.make_board([(ice, 8, 5), (people, 5, 5), (witness, 5, 6)], (ice, people, witness))
        witness.current_mana = 0
        freeze = self.skill(ice, 'absolute_zero', cells=[dict(x=x, y=y) for x in (5, 6) for y in (5, 6)])
        declared = board.build_queued_action(freeze)
        self.assertCountEqual(declared.target_unit_ids, [people.unit_id, witness.unit_id])
        self.assertTrue(people.magic_immunity)
        self.play(board, freeze)
        protected = people.get_status('绝对零度')
        exposed = witness.get_status('绝对零度')
        atomic_json(Path('outcome.json'), dict(action=freeze, recipients=declared.target_unit_ids,
                    people_frozen=protected is not None, people_magic_immunity=people.magic_immunity,
                    witness_freeze_duration=getattr(exposed, 'duration', None),
                    people_hp=people.current_hp, witness_hp=witness.current_hp))
        self.assertIsNone(protected)
        self.assertTrue(people.magic_immunity)
        self.assertIsNotNone(exposed)
        self.assertEqual((exposed.duration, people.current_hp, witness.current_hp), (5, 1, 1))

    def autochess_equipment_respects_the_same_hero_restriction(self):
        from wujiang.tactical.rooms.autochess import AutoChessState, ChessPiece, EQUIPMENT_CATALOG, hero_catalog
        from wujiang.tactical.rooms.multiplayer import RoomError

        chess = AutoChessState(4, seed=self.audit_spec['seed'])
        chess.start()
        player = chess.players[1]
        people, witness = ChessPiece('people', 'excel_r171'), ChessPiece('witness', 'excel_r263')
        player.pieces.extend([people, witness])
        role = hero_catalog()[people.code]['role']
        self.assertEqual(hero_catalog()[witness.code]['role'], role)
        item_code = next(code for code, item in sorted(EQUIPMENT_CATALOG.items())
                         if not item.get('allowed_roles') or role in item['allowed_roles'])
        player.equipment_inventory.extend([item_code, item_code])

        chess.equip(1, witness.id, item_code)
        rejection = None
        try:
            chess.equip(1, people.id, item_code)
        except RoomError as error:
            rejection = str(error)
        atomic_json(Path('outcome.json'), dict(item=item_code, role=role, rejection=rejection,
                    people_equipment=people.equipment, witness_equipment=witness.equipment,
                    inventory=player.equipment_inventory))
        self.assertEqual(witness.equipment, [item_code])
        self.assertEqual(people.equipment, [])
        self.assertEqual(player.equipment_inventory, [item_code])
        self.assertIsNotNone(rejection)

        from wujiang.tactical.rooms.autochess_ai import ChessPreparationPlanner

        planner = ChessPreparationPlanner(chess, 1, {})
        self.assertEqual(planner.equipment_plan([people], [item_code]), {people.id: []})
        self.assertEqual(planner.equipment_plan([people, witness], [item_code]),
                         {people.id: [], witness.id: [item_code]})
