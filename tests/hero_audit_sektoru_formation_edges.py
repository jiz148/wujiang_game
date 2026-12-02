"""R193 formation edges through an actual allied Gale and real movement."""

from pathlib import Path
from random import Random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SektoruFormationEdges(MirrorCommonAudit):
    def formation_board(self, pieces, turn_order):
        board = core.Battle(width=14, height=13)
        board.chess_rng = Random(self.audit_spec['seed'])
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        for unit, x, y in pieces:
            board.add_unit(unit, core.Position(x, y))
        board.configure_turn_order([unit.unit_id for unit in turn_order])
        board.start_battle()
        return board

    def real_gale(self, board, owner, donor):
        gale = self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                          cells=[dict(x=7, y=y) for y in range(5, 0, -1)])
        self.assertIs(board.current_turn_unit(), donor)
        self.assertEqual(board.build_queued_action(gale).target_unit_ids, [])
        board.perform_action(gale)
        while board.pending_chain is not None and board.pending_damage_choice is None:
            board.perform_action({'type': 'chain_skip'})
        self.formation_prompt(board, owner, 1)
        return gale

    def formation_prompt(self, board, owner, step):
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['unit_id'], prompt['action_name'], prompt['event_index']),
                         (owner.unit_id, f'剑斗布阵第{step}位', step - 1))
        return prompt

    @staticmethod
    def response(owner, option):
        return dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=option)

    def formation_lists_the_actual_mount_once_and_carries_the_rider(self):
        owner, donor, rider, witness = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('excel_r195', 1), ('excel_r177', 1), ('bard', 2)))
        board = self.formation_board([(owner, 3, 6), (donor, 7, 6), (rider, 11, 9),
                                      (witness, 12, 6)], (donor, owner, rider, witness))
        mount = board.mounted_unit_for(rider)
        self.assertIsNotNone(mount)
        self.assertIs(board.effect_recipient(rider), mount)
        self.assertEqual((mount.footprint_width, mount.footprint_height), (1, 2))
        board.blocked_cells.update({(6, 5), (7, 5), (8, 5), (6, 7), (7, 7), (8, 8)})
        original_offset = (rider.position.x - mount.position.x, rider.position.y - mount.position.y)

        gale = self.real_gale(board, owner, donor)
        first = list(self.formation_prompt(board, owner, 1)['options'])
        mount_choice = f'{mount.unit_id}@8,6'
        self.assertIn(mount_choice, first)
        board.perform_action(self.response(owner, mount_choice))
        second = list(self.formation_prompt(board, owner, 2)['options'])
        with self.assertRaises(core.ActionError):
            board.perform_action(self.response(owner, mount_choice))
        second_choice = f'{witness.unit_id}@6,6'
        self.assertIn(second_choice, second)
        self.play(board, self.response(owner, second_choice))

        positions = (owner.position, mount.position, rider.position, witness.position)
        record = dict(incoming=gale, mount=mount.unit_id, rider=rider.unit_id,
                      first_options=first, second_options=second,
                      selected=[mount_choice, second_choice],
                      positions=[position.to_dict() for position in positions],
                      still_mounted=board.mounted_unit_for(rider) is mount)
        atomic_json(Path('outcome.json'), record)

        self.assertEqual([option for option in first if option.startswith(f'{mount.unit_id}@')], [mount_choice])
        self.assertFalse(any(option.startswith(f'{rider.unit_id}@') for option in first))
        self.assertFalse(any(option.split('@')[0] in {mount.unit_id, rider.unit_id} for option in second))
        self.assertEqual(positions, (core.Position(7, 6), core.Position(8, 6),
                                     core.Position(8, 6).offset(*original_offset), core.Position(6, 6)))
        self.assertIs(board.mounted_unit_for(rider), mount)
        self.assertIsNone(board.pending_damage_choice)

    def a_bound_target_never_reports_success_and_the_next_unit_can_use_its_cell(self):
        owner, donor, bound, replacement, iro = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('excel_r195', 1), ('bard', 1), ('elite_soldier', 2), ('excel_r181', 2)))
        board = self.formation_board([(owner, 3, 6), (donor, 7, 6), (bound, 10, 9),
                                      (replacement, 12, 9), (iro, 10, 10)], (iro, donor, owner, replacement))
        bound.shields = iro.current_mana = 0
        eye = self.skill(iro, 'iro_eye', target_unit_id=bound.unit_id)
        self.play(board, eye)
        self.assertTrue(bound.has_status('六武冢之眼束缚'))
        self.advance(board, donor)

        landing = core.Position(8, 6)
        bound_start = bound.position
        self.assertTrue(board.can_place_unit(bound, landing, ignore=bound, mover=bound))
        gale = self.real_gale(board, owner, donor)
        first = list(self.formation_prompt(board, owner, 1)['options'])
        attempted = f'{bound.unit_id}@8,6'
        self.assertIn(attempted, first)
        board.perform_action(self.response(owner, attempted))
        second = list(self.formation_prompt(board, owner, 2)['options'])
        legal = f'{replacement.unit_id}@8,6'
        self.assertIn(legal, second)
        self.play(board, self.response(owner, legal))

        logs = dict(blocked=[line for line in board.logs if '六武冢之眼期间不能移动' in line],
                    bound_success=[line for line in board.logs if f'将 {bound.name} 布置到 (8,6)' in line],
                    replacement_success=[line for line in board.logs if f'将 {replacement.name} 布置到 (8,6)' in line])
        atomic_json(Path('outcome.json'), dict(eye=eye, gale=gale, selections=[attempted, legal],
                    first=first, second=second, logs=logs, bound=bound.position.to_dict(),
                    replacement=replacement.position.to_dict()))
        self.assertTrue(logs['blocked'])
        self.assertEqual((owner.position, bound.position, replacement.position),
                         (core.Position(7, 6), bound_start, landing))
        self.assertTrue(logs['replacement_success'])
        self.assertFalse(logs['bound_success'])
        self.assertIsNone(board.pending_damage_choice)
