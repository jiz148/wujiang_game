"""R169 ice-wall placement and ordinary reaction boundaries."""

from pathlib import Path

from hero_audit_sacred_magus_ice import SacredMagusIceAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SacredMagusIceBoundary(SacredMagusIceAudit):
    def boundary_board(self, victim_x):
        caster = create_hero('excel_r169', 1)
        victim = create_hero('excel_r168', 2)
        board = self.make_board([(caster, 5, 5), (victim, victim_x, 5)], (caster, victim))
        victim.current_hp = victim.max_health = 2
        victim.current_mana = 0.5
        cells = [core.Position(x, 5) for x in range(6, 11)]
        return board, caster, victim, cells

    @staticmethod
    def first_window(board, victim):
        window = board.pending_chain
        prompt = board.pending_damage_choice
        options = () if window is None else window.options_by_unit.get(victim.unit_id, ())
        return dict(chain=window is not None, options=[option.action_code for option in options],
                    targets=[] if window is None else list(window.queued_action.target_unit_ids),
                    immediate=None if window is None else window.queued_action.immediate_reaction_recipient_ids,
                    choice=None if prompt is None else prompt['kind'],
                    offered_landing=None if prompt is None else list(prompt['options']))

    def settle_ice_without_moving(self, board):
        landings = []
        for _ in range(30):
            if board.pending_damage_choice is not None:
                prompt = board.pending_damage_choice
                self.assertEqual(prompt['action_name'], '冰墙瞬移')
                landings.append(list(prompt['options']))
                board.perform_action(self.optional_ice_choice(board, 'decline'))
            elif board.pending_chain is not None:
                board.perform_action({'type': 'chain_skip'})
            else:
                return landings
        self.fail('冰墙连锁与可选落格未结束')

    def result(self, board, caster, victim):
        return dict(victim_hp=victim.current_hp, victim_mana=victim.current_mana,
                    caster=caster.position.to_dict(), mana=caster.current_mana,
                    uses=caster.get_skill('ice_wall_summon').uses_this_battle,
                    walls=[[cell.to_dict() for cell in field.affected_cells(board)] for field in self.walls(board)],
                    pending_chain=bool(board.pending_chain), pending_landing=bool(board.pending_damage_choice))

    def rejects_all_blocked_landings_but_keeps_new_terrain_and_real_damage(self):
        board, caster, victim, cells = self.boundary_board(6)
        blocked = cells[1:]
        board.blocked_cells.update((cell.x, cell.y) for cell in blocked)
        self.assertTrue(all(not board.units_at(cell) for cell in blocked))
        self.assertTrue(all(not board.can_place_unit(caster, cell, ignore=caster, mover=caster) for cell in blocked))
        mana = caster.current_mana
        damage = board.damage_rule.calculate_damage(caster.stat('attack'), victim.stat('defense'))
        action = self.ice(caster, cells)
        board.perform_action(action)
        first = self.first_window(board, victim)
        landings = self.settle_ice_without_moving(board)
        final = self.result(board, caster, victim)
        atomic_json(Path('outcome.json'), dict(action=action, first_window=first, landing_windows=landings, result=final))
        self.assertIn('evasion', first['options'])
        self.assertEqual(first['targets'], [victim.unit_id])
        self.assertIsNone(first['choice'])
        self.assertEqual(landings, [])
        self.assertEqual(final['walls'], [[cell.to_dict() for cell in blocked]])
        self.assertEqual((final['victim_hp'], final['victim_mana']), (2 - damage, 0.5))
        self.assertEqual((final['caster'], final['mana'], final['uses']),
                         (dict(x=5, y=5), mana, 1))
        self.assertFalse(final['pending_chain'] or final['pending_landing'])

    def opens_evasion_only_for_actual_ice_damage_before_optional_blink(self):
        report = {}
        for immune in (False, True):
            board, caster, victim, cells = self.boundary_board(8)
            victim.magic_immunity = immune
            mana = caster.current_mana
            damage = board.damage_rule.calculate_damage(caster.stat('attack'), victim.stat('defense'))
            action = self.ice(caster, cells)
            board.perform_action(action)
            first = self.first_window(board, victim)
            landings = self.settle_ice_without_moving(board)
            report['immune' if immune else 'damage'] = dict(action=action, first_window=first,
                                                          expected_loss=0 if immune else damage,
                                                          landing_windows=landings,
                                                          result=self.result(board, caster, victim))
        atomic_json(Path('outcome.json'), report)

        normal, immune = report['damage'], report['immune']
        self.assertTrue(normal['first_window']['chain'])
        self.assertIn('evasion', normal['first_window']['options'])
        self.assertIsNone(normal['first_window']['choice'])
        self.assertFalse(immune['first_window']['chain'])
        self.assertEqual(immune['first_window']['options'], [])
        self.assertEqual(immune['first_window']['choice'], 'optional_placement')
        self.assertCountEqual(immune['first_window']['offered_landing'], ['6,5', '7,5', '9,5', '10,5'])
        for entry in (normal, immune):
            self.assertEqual(len(entry['landing_windows']), 1)
            final = entry['result']
            self.assertEqual((final['victim_hp'], final['victim_mana']), (2 - entry['expected_loss'], 0.5))
            self.assertEqual(final['walls'], [[dict(x=x, y=5) for x in (6, 7, 9, 10)]])
            self.assertEqual((final['caster'], final['mana'], final['uses']),
                             (dict(x=5, y=5), mana, 1))
            self.assertFalse(final['pending_chain'] or final['pending_landing'])
