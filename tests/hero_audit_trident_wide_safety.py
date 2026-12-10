"""R210 formal wide attack safety when a free step preserves the same kills."""

from hero_audit_trident_choices import Position, TridentChoices, create_hero


class TridentWideSafety(TridentChoices):
    def standard_moves_one_cell_to_keep_all_three_wide_kills_and_save_a_friendly_unit(self):
        owner, fragile = [create_hero(code, 1) for code in ('excel_r210', 'bard')]
        east, south, north, reserve = [create_hero('bard', 2) for _ in range(4)]
        board = self.board([(owner, 5, 5), (fragile, 5, 3), (east, 7, 6), (south, 6, 7),
                            (north, 7, 4), (reserve, 13, 9)], (owner, east, south, north, reserve, fragile))
        owner.current_hp, owner.max_health, owner.current_mana = 1.5, 8, 4
        fragile.current_hp, fragile.base_stats.defense, fragile.current_mana = 0.5, 4, 0
        for foe in (east, south, north):
            foe.current_hp, foe.base_stats.defense, foe.current_mana = 0.5, 4, 0
        start, refuge = Position(5, 5), Position(6, 6)
        occupied = {unit.position for unit in (owner, fragile, east, south, north, reserve)}
        blocked = (set(board.neighbors(start)) | set(board.neighbors(refuge))) - occupied - {refuge}
        board.blocked_cells.update((cell.x, cell.y) for cell in blocked)
        self.assertEqual(board.reachable_positions(owner, max_distance=4), [refuge])
        unsafe_attack = self.strike(owner, east)
        move = self.move(owner, refuge.x, refuge.y)
        targets = [foe.unit_id for foe in (east, south, north)]
        self.assertCountEqual(board.build_queued_action(unsafe_attack).target_unit_ids, [*targets, fragile.unit_id])
        self.save_board(board, owner, '三名半血敌无损等价：唯一普通一步后仍以同一宽域普攻全灭，原地攻击另实杀残血己方。')

        unsafe = self.restore()
        self.play(unsafe, unsafe_attack)
        self.assertTrue(all(unit_id not in unsafe.units for unit_id in [*targets, fragile.unit_id]))

        def result(world, source):
            return dict(kills=sum(unit_id not in world.units for unit_id in targets),
                        ally_survived=fragile.unit_id in world.units,
                        position=source.position.to_dict(), spent_attacks=source.attacks_used,
                        mana=source.current_mana)

        self.play(board, move)
        self.assertCountEqual(board.build_queued_action(unsafe_attack).target_unit_ids, targets)
        self.play(board, unsafe_attack)
        expected = result(board, owner)
        self.assertEqual(expected, dict(kills=3, ally_survived=True, position=refuge.to_dict(),
                                        spent_attacks=1, mana=4))

        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        first, first_scores = self.standard(trial, source)
        self.play(trial, first)
        second, second_scores = None, []
        if first.get('type') == 'move':
            second, second_scores = self.standard(trial, source)
            self.play(trial, second)
        actual = result(trial, source)
        self.evidence(manual=[move, unsafe_attack], manual_result=expected,
                      immediate_wide_attack_kills_ally=True, standard=[first, second], standard_result=actual,
                      first_considered=first_scores, second_considered=second_scores)
        self.assertEqual(actual, expected)
