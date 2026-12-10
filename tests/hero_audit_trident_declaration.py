"""R210 separates declared origins from current positions during real chains."""

from hero_audit_ed_native_edges import EdNativeEdges
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_hero


class TridentDeclaration(EdNativeEdges):
    def charge_damage_keeps_its_original_line_after_caster_is_displaced_but_does_not_return_him(self):
        trident, target, reserve = (create_hero(code, side) for code, side in (
            ('excel_r210', 1), ('excel_r164', 2), ('bard', 2)))
        board = self.arena([(trident, (5, 5)), (target, (9, 5)), (reserve, (11, 8))],
                           (trident, target, reserve))
        trident.current_mana = 1
        target.current_hp = target.max_health = 8
        target.base_stats.defense, target.current_mana = 3, 1
        charge = self.skill(trident, 'flame_charge', direction=dict(dx=1, dy=0))
        board.perform_action(charge)
        pending = board.pending_chain
        self.assertIsNotNone(pending)
        self.assertEqual(pending.current_unit_id(), target.unit_id)
        self.assertEqual(pending.queued_action.target_unit_ids, [target.unit_id])
        moved = Position(5, 6)
        self.assertFalse(board.move_unit(trident, moved, via_skill=True, forced=True, max_distance=1).cancelled)
        self.assertIs(board.pending_chain, pending)
        self.settle(board)
        self.outcome(caster_actual=trident.position.to_dict(), target_hp=target.current_hp, caster_mana=trident.current_mana)
        self.assertEqual((trident.position, target.current_hp, trident.current_mana), (moved, 7, 0))

    def pursuit_has_a_real_late_evasion_window_and_does_not_follow_the_departing_target(self):
        def replay(evade):
            trident, victim, reserve = (create_hero(code, side) for code, side in (
                ('excel_r210', 1), ('excel_r164', 2), ('bard', 2)))
            board = self.arena([(trident, (5, 5)), (victim, (7, 5)), (reserve, (11, 8))],
                               (trident, victim, reserve))
            victim.current_hp = victim.max_health = 16
            victim.base_stats.defense, victim.current_mana = 3, 2
            attack = self.strike(trident, victim)
            self.play(board, attack)
            self.play(board, attack)
            self.advance(board, victim)
            self.assertEqual(victim.get_status('杏村追击记号').count, 2)
            before_hp, before_mana = victim.current_hp, victim.current_mana
            board.perform_action(dict(type='end_turn'))
            pending = board.pending_chain
            self.assertIsNotNone(pending)
            self.assertEqual((pending.current_unit_id(), pending.queued_action.display_name),
                             (victim.unit_id, '热血三叉戟追伤'))
            self.assertIn('evasion', {option.action_code for option in pending.options_by_unit[victim.unit_id]})
            if evade:
                self.play(board, dict(type='chain_react', unit_id=victim.unit_id, action_code='evasion', x=7, y=6))
            else:
                self.settle(board)
            return dict(lost=before_hp-victim.current_hp, spent=before_mana-victim.current_mana,
                        hp_before=before_hp, max_hp=victim.max_health,
                        position=victim.position.to_dict(), mark_remains=victim.has_status('杏村追击记号'))

        skip, evade = replay(False), replay(True)
        self.outcome(skip=skip, evade=evade)
        self.assertEqual(skip, dict(lost=0.25, spent=0, hp_before=14, max_hp=16,
                                    position=dict(x=7, y=5), mark_remains=False))
        self.assertEqual(evade, dict(lost=0, spent=0.5, hp_before=14, max_hp=16,
                                     position=dict(x=7, y=6), mark_remains=False))

    def pursuit_defeats_at_exactly_a_quarter_hp_and_leaves_a_half_hp_target_alive(self):
        outcomes = []
        for hp_before_attacks in (2.25, 2.5):
            owner, victim, reserve = (create_hero(code, side) for code, side in (
                ('excel_r210', 1), ('excel_r164', 2), ('bard', 2),
            ))
            board = self.arena([(owner, (5, 5)), (victim, (7, 5)), (reserve, (11, 8))],
                               (owner, victim, reserve))
            victim.max_health, victim.current_hp, victim.current_mana = 16, hp_before_attacks, 0
            victim.base_stats.defense = 3
            hit = self.strike(owner, victim)
            self.play(board, hit)
            self.play(board, hit)
            self.advance(board, victim)
            self.assertEqual(victim.get_status('杏村追击记号').count, 2)
            before = victim.current_hp
            self.play(board, dict(type='end_turn'))
            outcomes.append(dict(before=before, after=victim.current_hp, alive=victim.unit_id in board.units,
                                 mark_remains=victim.has_status('杏村追击记号')))
            self.assertIsNone(board.winner)
        self.outcome(branches=outcomes)
        self.assertEqual(outcomes, [dict(before=0.25, after=0, alive=False, mark_remains=False),
                                    dict(before=0.5, after=0.25, alive=True, mark_remains=False)])
