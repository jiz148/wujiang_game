"""R208 actual trait suppression, possession, and close ordinary defense boundaries."""

from hero_audit_kamp_native_edges import KampNativeEdges
from wujiang.tactical.heroes.registry import create_hero


class EdNativeAudit(KampNativeEdges):
    def level_type_stats_and_no_damage_text_match_the_live_kit(self):
        ed = create_hero('excel_r208', 1)
        self.assertEqual((ed.level, ed.attribute, ed.race, ed.role), (1, '土', '灵体', '勇者'))
        self.assertEqual([ed.stat(stat) for stat in ('attack', 'defense', 'speed', 'attack_range', 'mana')],
                         [1, 1, 1, 1, 0])
        self.assertIn('无伤', ed.get_skill('ed_possess').description)

    def true_trait_seal_restores_enemy_support_against_the_possession(self):
        def replay(seal):
            ed, red, ward, support = (create_hero(code, side) for code, side in (
                ('excel_r208', 1), ('excel_r231', 2), ('excel_r164', 2), ('excel_r165', 2)))
            board = self.arena([(ed, (5, 5)), (red, (8, 5)), (ward, (5, 6)), (support, (7, 6))],
                               (ed, red, ward, support))
            self.healthy((ed, red, ward, support))
            support.current_mana = 1
            if seal:
                self.advance(board, red)
                self.play(board, self.skill(red, 'crimson_red_finger',
                                            cells=[dict(x=x, y=5) for x in (7, 6, 5)]))
                self.advance(board, ed)
                support.current_mana = 1
                self.assertTrue(ed.innate_traits_suppressed())
            else:
                self.assertFalse(ed.innate_traits_suppressed())
            start = ward.current_hp
            board.perform_action(self.skill(ed, 'ed_possess', target_unit_id=ward.unit_id))
            window = board.pending_chain
            options = {option.action_code for option in window.options_by_unit.get(support.unit_id, [])} if window else set()
            if seal:
                self.assertIn('light_wall', options)
                self.assertEqual(window.current_unit_id(), support.unit_id)
                self.play(board, dict(type='chain_react', unit_id=support.unit_id, action_code='light_wall',
                                      target_unit_ids=[ward.unit_id]))
            else:
                self.assertIsNone(window)
            return dict(enemy_support=sorted(options), attached=getattr(ed, 'attached_to_unit_id', None) == ward.unit_id,
                        target_hp_change=ward.current_hp-start, support_mana=support.current_mana)

        native, sealed = replay(False), replay(True)
        self.outcome(native=native, sealed=sealed)
        self.assertEqual(native, dict(enemy_support=[], attached=True, target_hp_change=0, support_mana=1))
        self.assertEqual(sealed, dict(enemy_support=['light_wall'], attached=False, target_hp_change=0, support_mana=0))

    def real_lifesteal_needs_damage_and_cannot_overheal(self):
        ed, foe = (create_hero(code, side) for code, side in (('excel_r208', 1), ('bard', 2)))
        board = self.arena([(ed, (5, 5)), (foe, (6, 5))], (ed, foe))
        ed.current_hp, ed.max_health = 1.9, 2
        foe.current_hp = foe.max_health = 16
        foe.current_mana, foe.shields = 0, 1
        self.play(board, self.strike(ed, foe))
        self.assertEqual((ed.current_hp, foe.current_hp, foe.total_shields()), (1.9, 16, 0))
        self.advance(board, ed)
        self.play(board, self.strike(ed, foe))
        self.outcome(hp=ed.current_hp, enemy_hp=foe.current_hp, attempts_in_current_turn=ed.attacks_used)
        self.assertEqual((ed.current_hp, ed.attacks_used), (2, 1))
        self.assertLess(foe.current_hp, 16)
