"""R164 six-clone declaration and unrestricted standard-AI comparison."""

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class BlackGodSplitAudit(GreatGodChoices):
    def standard_uses_six_legal_cells_to_press_a_mana_target(self):
        actor = create_hero('excel_r164', 1)
        enemy = create_hero('bard', 2)
        actor.cannot_move = True
        battle = self.make_board([(actor, 5, 5), (enemy, 12, 5)], (actor, enemy))
        for other in battle.enemy_units(actor.player_id):
            other.current_mana = 3 if other is enemy else 0
        self.assertFalse(battle.unit_target_in_range_and_line(actor, enemy, actor.targeting_range()))
        self.assertEqual(set(actor.skill_map()), {'black_god_split', 'drain_mana', 'pierce', 'evasion'})
        picked = [(9, 5), (8, 4), (8, 5), (8, 6), (7, 5), (7, 6)]
        split = dict(type='skill', unit_id=actor.unit_id, skill_code='black_god_split',
                     cells=[dict(x=x, y=y) for x, y in picked])

        def settle(board, action):
            source = board.get_unit(actor.unit_id)
            foe = board.get_unit(enemy.unit_id)
            start, mana_before = source.position, source.current_mana
            cells = action['cells']
            for invalid in (cells[:5], [*cells[:5], cells[0]], [*cells[:5], dict(x=15, y=1)]):
                with self.assertRaises(core.ActionError):
                    board.perform_action(dict(action, cells=invalid))
            self.assertEqual((source.current_mana, source.turn_ready), (mana_before, True))

            board.perform_action(action)
            self.settle(board)
            clones = [unit for unit in board.player_units(source.player_id)
                      if getattr(unit, 'black_god_source_id', None) == source.unit_id]
            occupied = [source.position, *(unit.position for unit in clones)]
            self.assertCountEqual(occupied, [start, *(core.Position(**cell) for cell in cells)])
            self.assertEqual((len(clones), source.current_mana, source.turn_ready), (6, mana_before - 1.5, False))
            for clone in clones:
                self.assertEqual((clone.name, clone.is_clone, clone.summoner_id, clone.cannot_attack, clone.turn_ready),
                                 (source.name, True, source.unit_id, True, False))
                self.assertEqual(set(clone.skill_map()), {'drain_mana'})
            nearby = [clone for clone in clones if board.distance_between_units(clone, foe) <= clone.targeting_range()]
            self.assertGreaterEqual(len(nearby), 3)
            with self.assertRaises(core.ActionError):
                board.perform_action(dict(type='skill', unit_id=nearby[0].unit_id,
                                          skill_code='drain_mana', target_unit_id=foe.unit_id))
            self.assertEqual(foe.current_mana, 3)
            return dict(created=len(clones), remaining_mana=source.current_mana,
                        finishes_turn=not source.turn_ready, has_multiple_next_turn_opportunities=True)

        self.compare(battle, actor, '黑神不能走，带魔敌军在本体范外，六个合法分身位有吸魔机会', split, settle)
