"""R212 counts a unit that falls at the first charge step once, across a real 30-unit choice."""

from hero_audit_honda_choices import HondaChoices, Position, create_hero


class HondaChargeUnique(HondaChoices):
    def standard_charge_prefers_two_distinct_kills_to_one_recurring_body(self):
        owner = create_hero('excel_r212', 1)
        east, north_first, north_last, reserve, starter = [create_hero('bard', 2) for _ in range(5)]
        # Keep the recorded targets independent of units created before this scenario.
        east.unit_id, north_first.unit_id, north_last.unit_id = 'east', 'north-first', 'north-last'
        board = self.board([(owner, 3, 9), (east, 6, 8), (north_first, 2, 10), (north_last, 2, 4),
                            (reserve, 14, 10), (starter, 2, 9)],
                           (owner, east, north_first, north_last, reserve), total=31)
        starter.current_hp, starter.current_mana = 0.5, 0
        self.play(board, self.strike(owner, starter))
        self.assertNotIn(starter.unit_id, board.units)
        self.assertEqual(owner.attacks_used, 1)
        for foe in (east, north_first, north_last):
            foe.current_hp, foe.current_mana, foe.base_stats.defense = 1, 1, 3
        reserve.current_mana = 0
        skill = owner.get_skill('sengoku_charge')
        east_anchors = [Position(x, 9) for x in range(4, 8)]
        north_anchors = [Position(3, y) for y in range(8, 4, -1)]
        self.assertEqual(skill.route(board, owner, (1, 0)), east_anchors)
        self.assertEqual(skill.route(board, owner, (0, -1)), north_anchors)

        def visits(target, anchors):
            return [anchor.to_dict() for anchor in anchors if min(
                origin.distance_to(target.position) for origin in owner.footprint_cells_at(anchor)) == 1]

        static_visits = dict(east_same_unit=visits(east, east_anchors),
                             north_first=visits(north_first, north_anchors), north_last=visits(north_last, north_anchors))
        self.assertEqual(static_visits, dict(east_same_unit=[cell.to_dict() for cell in east_anchors],
                                             north_first=[north_anchors[0].to_dict()], north_last=[north_anchors[-1].to_dict()]))
        north_action, east_action = self.charge(owner, 0, -1), self.charge(owner, 1, 0)
        self.assertEqual(len(board.all_units()), 30)
        self.save_board(board, owner, '东线四步静态都贴同一名1血敌，但他首击即死。北线第一步和第四步各击杀一名不同敌人。')

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            prior_attacks = source.attacks_used
            before = {foe.unit_id for foe in (east, north_first, north_last)}
            world.perform_action(action)
            attack_windows = []
            for _ in range(12):
                window = world.pending_chain
                if window is None:
                    break
                queued = window.queued_action
                if queued.action_type == 'attack' and queued.payload.get('effect_code') == 'sengoku_charge_attack':
                    self.assertEqual(queued.payload.get('attack_cost'), 0)
                    record = dict(targets=list(queued.target_unit_ids), origin=source.position.to_dict())
                    if not attack_windows or record != attack_windows[-1]:
                        attack_windows.append(record)
                world.perform_action(dict(type='chain_skip'))
            self.assertIsNone(world.pending_chain)
            self.settle(world)
            return dict(real_kills=sorted(before - world.units.keys()), actual_reaction_windows=attack_windows,
                        landing=source.position.to_dict(), attacks_spent=source.attacks_used - prior_attacks,
                        mana=source.current_mana,
                        charge_spent=source.get_skill('sengoku_charge').uses_this_turn)

        east_result = finish(self.restore(), east_action)
        self.assertEqual(east_result, dict(real_kills=[east.unit_id], landing=east_anchors[-1].to_dict(),
                                          actual_reaction_windows=[dict(targets=[east.unit_id], origin=east_anchors[0].to_dict())],
                                          mana=0, attacks_spent=0, charge_spent=1))
        expected = finish(board, north_action)
        self.assertEqual(expected, dict(real_kills=sorted([north_first.unit_id, north_last.unit_id]),
                                        landing=north_anchors[-1].to_dict(),
                                        actual_reaction_windows=[dict(targets=[north_first.unit_id], origin=north_anchors[0].to_dict()),
                                                                 dict(targets=[north_last.unit_id], origin=north_anchors[-1].to_dict())],
                                        mana=0, attacks_spent=0, charge_spent=1))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(static_visits=static_visits, manual=north_action, manual_result=expected,
                      legal_east=east_action, real_east_result=east_result, standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(static_visits=static_visits, manual=north_action, manual_result=expected,
                      legal_east=east_action, real_east_result=east_result, standard=choice,
                      standard_result=actual, candidates=rows)
        self.assertEqual((choice.get('skill_code'), actual['real_kills'], actual['charge_spent'], actual['attacks_spent']),
                         ('sengoku_charge', expected['real_kills'], 1, 0))
