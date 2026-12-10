"""R217 clipped Fan, surviving field state, and one-cell original Rending."""
from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero
from wujiang.tactical.engine.core import Trait
from wujiang.tactical.heroes.battle_dance_lev import BattleDanceField
from wujiang.tactical.heroes.common import StatModifierStatus


class RendingOldCellWitness(Trait):
    def __init__(self, evader, replacement, *, move_replacement):
        super().__init__('撕裂原格结算见证')
        self.evader = evader
        self.replacement = replacement
        self.move_replacement = move_replacement
        self.reaction = None

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.actor_id != self.owner.unit_id or declared.payload.get('skill_code') != 'rending'
                or reaction.actor_id != self.evader.unit_id or reaction.payload.get('action_code') != 'evasion'):
            return
        self.reaction = dict(evader_cell=self.evader.position.to_dict(), replacement=None)
        if self.move_replacement:
            move = battle.move_unit(self.replacement, Position(6, 5), via_skill=True, forced=True,
                                    triggered_by_reaction=True, max_distance=1)
            self.reaction['replacement'] = dict(start=move.start.to_dict(), end=move.end.to_dict(),
                                                cancelled=move.cancelled)


class JoeNativeEdges(LucunChoices):
    def clipped_fan_ends_a_unit_status_but_keeps_real_weather_and_finite_field(self):
        joe, froster, dancer, victim, outside = (create_hero(code, side) for code, side in (
            ('excel_r217', 1), ('excel_r216', 1), ('excel_r157', 2), ('bard', 2), ('bard', 2)))
        board = self.board([(joe, 17, 2), (froster, 11, 9), (dancer, 18, 5), (victim, 19, 1), (outside, 18, 1)],
                           (froster, dancer, joe, victim, outside), total=5)
        joe.current_mana, froster.current_mana, dancer.current_mana = 1, 0, 2
        for unit in (victim, outside):
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense, unit.current_mana = 3, 0
            unit.add_status(StatModifierStatus('真实目标身上有限攻势', attack_delta=2, duration=3), source=unit)
        self.play(board, self.skill(froster, 'frost_weather'))
        self.assertTrue(board.has_weather('寒霜'))
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), dancer)
        stage = [Position(x, y).to_dict() for y in range(6) for x in range(14, 20)]
        self.play(board, self.skill(dancer, 'battle_dance', cells=stage))
        self.assertEqual(dancer.current_mana, 0)
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), joe)
        field = next(item for item in board.field_effects if isinstance(item, BattleDanceField))
        weather = next(item for item in board.field_effects if getattr(item, 'weather_name', '') == '寒霜')
        self.assertTrue(field.contains(board, victim))
        clock, covered = field.owner_turns_left, field.affected_cells(board)
        self.assertGreater(clock, 0)

        clipped = [Position(19, y) for y in range(4)]
        command = self.skill(joe, 'joe_feather_fan', cells=[cell.to_dict() for cell in clipped])
        skill = joe.get_skill('joe_feather_fan')
        self.assertIn(command['cells'], skill.preview(board, joe)['selection']['patterns'])
        self.assertEqual(skill.mana_cost_for_payload(board, joe, command), 1)
        broken = dict(command, cells=[cell.to_dict() for cell in clipped if cell.y != 1])
        with self.assertRaises(core.ActionError):
            board.perform_action(broken)
        self.assertEqual((joe.current_mana, skill.uses_this_turn), (1, 0))
        queued = board.build_queued_action(command)
        self.assertCountEqual(queued.target_cells, clipped)
        self.assertEqual(queued.target_unit_ids, [victim.unit_id])
        self.play(board, command)
        actual = dict(legal_complete_clip=command['cells'], rejected_hole=broken['cells'],
                      victim_hp=victim.current_hp, victim_has_status=victim.has_status('真实目标身上有限攻势'),
                      outside_hp=outside.current_hp, outside_has_status=outside.has_status('真实目标身上有限攻势'),
                      still_actual_weather=weather in board.field_effects and board.has_weather('寒霜'),
                      original_finite_field_kept=field in board.field_effects,
                      field_unchanged=(clock, covered) == (field.owner_turns_left, field.affected_cells(board)),
                      field_own_turns_remaining=field.owner_turns_left, actual_fan_fee=1 - joe.current_mana)
        self.evidence(**actual)
        self.assertEqual((actual['victim_hp'], actual['victim_has_status'],
                          actual['outside_hp'], actual['outside_has_status']), (7.5, False, 8, True))
        self.assertTrue(actual['still_actual_weather'] and actual['original_finite_field_kept'] and actual['field_unchanged'])
        self.assertEqual((actual['actual_fan_fee'], skill.uses_this_turn), (1, 1))

    def rending_stays_at_old_cell_when_real_evader_remains_in_joes_normal_range(self):
        observations = {}
        for branch in ('empty', 'replacement'):
            joe = create_hero('excel_r217', 1)
            evader = create_hero('excel_r168', 2)
            entrant = create_hero('bard', 2)
            board = self.board([(joe, 5, 5), (evader, 6, 5), (entrant, 6, 6)], (joe, evader, entrant), total=3)
            for unit in (evader, entrant):
                unit.current_hp = unit.max_health = 8
                unit.base_stats.defense, unit.current_mana = 3, 0
            evader.current_mana, entrant.shields = 0.5, 1
            watch = RendingOldCellWitness(evader, entrant, move_replacement=branch == 'replacement').bind(joe)
            joe.traits.append(watch)
            command = self.skill(joe, 'rending', x=6, y=5)
            board.perform_action(command)
            window = board.pending_chain
            self.assertIsNotNone(window)
            self.assertEqual(window.current_unit_id(), evader.unit_id)
            self.assertIn('evasion', {option.action_code for option in window.options_by_unit[evader.unit_id]})
            queued = window.queued_action
            self.assertEqual((queued.target_cells, queued.target_unit_ids), ([Position(6, 5)], [evader.unit_id]))
            self.assertNotIn(entrant.unit_id, window.options_by_unit)
            self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=7, y=5))
            row = dict(declared_after=[cell.to_dict() for cell in queued.target_cells],
                       current_joe_range=joe.targeting_range(),
                       distance_to_evader=board.distance_between_units(joe, evader),
                       hp=[evader.current_hp, entrant.current_hp], entrant_shields=entrant.total_shields(),
                       actual_reaction=watch.reaction, spent_ultimate=joe.get_skill('rending').uses_this_battle)
            observations[branch] = row
            self.evidence(branches=observations, controlled_intervention='可选分支仅在真实回避后调用正式强制位移让敌军进入旧格。')
            self.assertEqual((queued.target_cells, evader.position, evader.current_mana), ([Position(6, 5)], Position(7, 5), 0))
            self.assertEqual((row['current_joe_range'], row['distance_to_evader'], row['spent_ultimate']), (2, 2, 1))
            self.assertEqual(evader.current_hp, 8)
            self.assertIsNotNone(watch.reaction)
            if branch == 'empty':
                self.assertIsNone(watch.reaction['replacement'])
                self.assertEqual((entrant.current_hp, entrant.total_shields()), (8, 1))
            else:
                self.assertEqual(watch.reaction['replacement'], dict(start={'x': 6, 'y': 6},
                                                                      end={'x': 6, 'y': 5}, cancelled=False))
                self.assertEqual((entrant.position, entrant.current_hp, entrant.total_shields()), (Position(6, 5), 7.5, 0))

    def native_paid_pierce_rejects_interior_partial_or_gap_and_settles_a_single_edge_cell(self):
        joe = create_hero('excel_r217', 1)
        edge, inside = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(joe, 1, 5), (edge, 0, 5), (inside, 2, 5)], (joe, edge, inside), total=3)
        joe.current_mana = 4
        for unit in (edge, inside):
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense, unit.current_mana = 3, 0
        edge.shields = 1

        def cast(*xs):
            return self.skill(joe, 'pierce', cells=[dict(x=x, y=5) for x in xs])

        skill = joe.get_skill('pierce')
        bad = []
        for command in (cast(2), cast(2, 4), cast(-1, 0)):
            with self.assertRaises(core.ActionError) as caught:
                board.perform_action(command)
            bad.append(dict(action=command, rejection=str(caught.exception)))
        self.assertEqual((joe.current_mana, skill.uses_this_turn, inside.current_hp), (4, 0, 8))
        clipped = cast(0)
        queued = board.build_queued_action(clipped)
        self.assertEqual((queued.target_cells, queued.target_unit_ids), ([Position(0, 5)], [edge.unit_id]))
        self.play(board, clipped)
        protected = (edge.current_hp, edge.total_shields(), joe.current_mana)
        self.assertEqual(protected, (8, 0, 2.5))
        self.play(board, clipped)
        self.evidence(illegal=bad, legal_edge=clipped, first_shielded=protected,
                      second_hp=edge.current_hp, second_fee=2.5 - joe.current_mana)
        self.assertEqual((edge.current_hp, inside.current_hp, joe.current_mana, skill.uses_this_turn),
                         (7.5, 8, 1, 2))
