"""Native R194 Hurricane through complete standard AI and real segment windows."""

from pathlib import Path
import random

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class HurricaneEvasionMovement(core.Trait):
    """Place a controlled movement at a particular native Evasion receipt."""

    def __init__(self, evader, mover, destination, segment=None):
        super().__init__('战斗飓风连锁中的位移对照')
        self.evader_id, self.mover_id = evader.unit_id, mover.unit_id
        self.destination = destination
        self.segment = segment

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if reaction.actor_id != self.evader_id or reaction.payload.get('action_code') != 'evasion':
            return
        if self.segment is None:
            matches = declared.action_type == 'skill' and declared.payload.get('skill_code') == 'battle_hurricane'
        else:
            matches = (declared.action_type == 'skill_effect'
                       and declared.payload.get('effect_code') == 'area_damage'
                       and 'battle_hurricane' in declared.payload.get('tags', ())
                       and declared.payload.get('segment_index') == self.segment)
        if matches:
            battle.move_unit(battle.get_unit(self.mover_id), self.destination, via_skill=True,
                             forced=True, triggered_by_reaction=True, straight_only=True, exact_distance=1)


class AlexanderHurricaneAudit(MirrorCommonAudit):
    code = 'battle_hurricane'

    def hurricane_board(self, pieces, order, *, signed=False, width=16, height=16):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=width, height=height)
        board.chess_rng = random.Random(seed)
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        for unit, x, y in pieces:
            board.add_unit(unit, core.Position(x, y))
        if signed:
            for index in range(30 - len(pieces)):
                background = create_hero('elite_soldier', 1 + index % 2)
                board.add_unit(background, core.Position(index % 16, 14 + index // 16))
                background.current_mana = 0
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        return board

    def hurricane(self, actor, xs, ys):
        return self.skill(actor, self.code, cells=[dict(x=x, y=y) for x in xs for y in ys])

    @staticmethod
    def evade(unit, x, y):
        return dict(type='chain_react', unit_id=unit.unit_id, action_code='evasion', x=x, y=y)

    def standard_hurricane_prefers_two_kills_to_horizontal_friendly_fire(self):
        owner, friendly, neighbor, first, second, shielded = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('bard', 1), ('bard', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.hurricane_board([(owner, 5, 5), (friendly, 2, 2), (neighbor, 6, 5),
                                      (first, 10, 5), (second, 10, 8), (shielded, 0, 1)],
                                     (owner, shielded), signed=True)
        owner.current_mana, owner.cannot_move = 0, True
        for unit in (friendly, neighbor, first, second, shielded):
            unit.current_mana, unit.base_stats.defense, unit.shields = 0, 4, 0
        friendly.max_health = friendly.current_hp = 3
        shielded.max_health = shielded.current_hp = 4
        shielded.shields = 1
        first.current_hp = second.current_hp = 0.75
        skill = owner.get_skill(self.code)
        self.assertEqual((skill.mana_cost, owner.targeting_range()), (0, 4))
        self.assertFalse(board.unit_target_in_range_and_line(owner, first, owner.targeting_range()))

        manual = self.hurricane(owner, (9, 10), range(4, 9))
        friendly_fire = self.hurricane(owner, range(5), (1, 2))
        for invalid in (self.hurricane(owner, (10, 11), range(4, 9)),
                        dict(manual, cells=manual['cells'][:-1])):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 0))
        self.save_board(board, owner, '30单位。纵向真实飓风两段双杀，横向合法区域会破敌盾并伤友。')

        adverse = self.restore()
        self.assertCountEqual(adverse.build_queued_action(friendly_fire).target_unit_ids,
                              [friendly.unit_id, shielded.unit_id])
        self.play(adverse, friendly_fire)
        adverse_friend, adverse_enemy = (adverse.get_unit(unit.unit_id) for unit in (friendly, shielded))
        self.assertEqual((adverse_friend.current_hp, adverse_enemy.current_hp, adverse_enemy.total_shields()),
                         (2, 3.5, 0))
        self.assertEqual([adverse.get_unit(unit.unit_id).current_hp for unit in (first, second)], [0.75, 0.75])

        def settle(world, action):
            caster, ally, enemy = (world.get_unit(unit.unit_id) for unit in (owner, friendly, shielded))
            hurricane = caster.get_skill(self.code)
            self.assertEqual(action.get('skill_code'), self.code)
            queued = world.build_queued_action(action)
            self.assertCountEqual(queued.target_unit_ids, [first.unit_id, second.unit_id])
            self.assertEqual(queued.payload['hurricane_hits'], 2)
            self.play(world, action)
            self.assertFalse(any(unit.unit_id in world.units for unit in (first, second)))
            self.assertEqual((caster.current_mana, hurricane.uses_this_turn,
                              ally.current_hp, enemy.current_hp, enemy.total_shields()), (0, 1, 3, 4, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(friendly_fire)
            self.assertEqual((caster.current_mana, hurricane.uses_this_turn,
                              ally.current_hp, enemy.current_hp, enemy.total_shields()), (0, 1, 3, 4, 1))
            self.advance(world, caster)
            shield_before_recast = enemy.total_shields()
            self.play(world, friendly_fire)
            final = (caster.current_mana, hurricane.uses_this_turn,
                     ally.current_hp, enemy.current_hp, enemy.total_shields())
            self.assertEqual(final, (0, 1, 2, 3 + 0.5 * shield_before_recast, 0))
            return dict(defeated=[first.unit_id, second.unit_id], after_owner_returns=final,
                        shield_before_recast=shield_before_recast)

        expected = settle(board, manual)
        standard = self.restore()
        caster = standard.get_unit(owner.unit_id)
        actual_units = len(standard.all_units())
        chosen, sample, count = JeraTravelAudit.standard_choice(standard, caster)
        record = dict(manual=manual, standard=chosen, manual_result=expected, adverse=friendly_fire,
                      adverse_friend_hp=adverse_friend.current_hp, adverse_enemy_hp=adverse_enemy.current_hp)
        atomic_json(Path('outcome.json'), record)
        self.assertIsNotNone(chosen)
        self.assertGreater(count, 0)
        self.assertEqual(settle(standard, chosen), expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=count, choice=chosen, samples_wall_cpu_ms=[sample],
                    verified_components=[self.code], selection='完整标准在同签棋局选择正式飓风双杀'))

    def declaration_keeps_edge_ally_count_and_each_hit_uses_its_own_chain(self):
        owner, inner, edge, outside, evader, wide = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('bard', 1), ('bard', 1), ('bard', 1), ('excel_r164', 2), ('excel_r190', 2)))
        board = self.hurricane_board([(owner, 5, 5), (inner, 4, 5), (edge, 2, 5),
                                      (outside, 1, 6), (evader, 9, 4), (wide, 10, 6)],
                                     (owner, evader), width=13, height=12)
        owner.current_mana, evader.current_mana, wide.current_mana = 0, 1.5, 0
        for unit in (evader, wide):
            unit.base_stats.defense, unit.max_health, unit.current_hp, unit.shields = 4, 4, 4, 0
        wide.shields = 1
        owner.traits.append(HurricaneEvasionMovement(evader, edge, core.Position(1, 5)).bind(owner))
        hurricane = owner.get_skill(self.code)
        self.assertCountEqual([unit.unit_id for unit in hurricane.nearby_allies(board, owner)],
                              [inner.unit_id, edge.unit_id])
        self.assertEqual((board.distance_between_units(owner, edge), board.distance_between_units(owner, outside)),
                         (3, 4))
        selected = self.hurricane(owner, (9, 10), range(3, 8))
        board.perform_action(selected)
        initial = board.pending_chain
        self.assertIsNotNone(initial)
        self.assertEqual((initial.current_unit_id(), initial.queued_action.payload['hurricane_hits']),
                         (evader.unit_id, 2))
        self.assertEqual(board.unit_hit_count_for_cells(wide, initial.queued_action.target_cells), 2)
        escaped = self.evade(evader, 9, 5)
        board.perform_action(escaped)
        self.assertEqual((edge.position, evader.position, evader.current_mana),
                         (core.Position(1, 5), core.Position(9, 5), 1))
        self.assertEqual([unit.unit_id for unit in hurricane.nearby_allies(board, owner)], [inner.unit_id])

        windows = {}
        for _ in range(24):
            chain = board.pending_chain
            if chain is None:
                break
            queued = chain.queued_action
            index = queued.payload.get('segment_index')
            if queued.payload.get('effect_code') == 'area_damage':
                windows.setdefault(index, dict(count=queued.payload['segment_count'],
                                               cells=[cell.to_dict() for cell in queued.target_cells],
                                               evader_hp=evader.current_hp,
                                               wide=[wide.current_hp, wide.total_shields()]))
            board.perform_action({'type': 'chain_skip'})
        result = dict(action=selected, evasion=escaped, windows=windows, final_evader_hp=evader.current_hp,
                      final_wide=[wide.current_hp, wide.total_shields()])
        atomic_json(Path('outcome.json'), result)
        self.assertIsNone(board.pending_chain)
        self.assertEqual(list(windows), [1, 2])
        self.assertEqual([row['count'] for row in windows.values()], [2, 2])
        self.assertEqual([row['cells'] for row in windows.values()], [selected['cells']] * 2)
        self.assertEqual([(row['evader_hp'], row['wide']) for row in windows.values()],
                         [(4, [4, 1]), (3.5, [4, 0])])
        self.assertEqual((evader.current_hp, wide.current_hp, wide.total_shields()), (3, 3, 0))

    def zero_other_allies_gives_no_damage_and_the_board_edge_clips_the_shape(self):
        owner, outside, enemy = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('bard', 1), ('excel_r164', 2)))
        board = self.hurricane_board([(owner, 7, 5), (outside, 2, 5), (enemy, 11, 7)],
                                     (owner, enemy), width=12, height=11)
        owner.current_mana, enemy.current_mana = 0, 1
        cast = self.hurricane(owner, (11,), range(4, 9))
        self.assertFalse(owner.get_skill(self.code).nearby_allies(board, owner))
        declared = board.build_queued_action(cast)
        self.assertEqual((declared.payload['hurricane_hits'], declared.target_unit_ids), (0, []))
        self.assertEqual([cell.to_dict() for cell in declared.target_cells], cast['cells'])
        health = enemy.current_hp
        board.perform_action(cast)
        self.assertIsNone(board.pending_chain)
        atomic_json(Path('outcome.json'), dict(cast=cast, segments=0, before=health, after=enemy.current_hp))
        self.assertEqual((enemy.current_hp, owner.current_mana, owner.get_skill(self.code).uses_this_turn),
                         (health, 0, 1))
        self.assertFalse(board.pending_followup_actions)

    def a_segment_cannot_hit_a_late_entrant_before_its_new_response(self):
        owner, ally, edge, original, entrant = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('bard', 1), ('bard', 1), ('excel_r164', 2), ('excel_r164', 2)))
        board = self.hurricane_board([(owner, 5, 5), (ally, 4, 5), (edge, 2, 5),
                                      (original, 9, 4), (entrant, 8, 5)], (owner, original, entrant),
                                     width=13, height=12)
        owner.current_mana, original.current_mana, entrant.current_mana = 0, 1, 0.5
        for unit in (original, entrant):
            unit.base_stats.defense, unit.max_health, unit.current_hp, unit.shields = 4, 4, 4, 0
        owner.traits.append(HurricaneEvasionMovement(original, entrant, core.Position(9, 4), segment=1).bind(owner))
        cast = self.hurricane(owner, (9, 10), range(3, 8))
        board.perform_action(cast)
        first = board.pending_chain
        self.assertIsNotNone(first)
        self.assertEqual((first.current_unit_id(), first.queued_action.target_unit_ids),
                         (original.unit_id, [original.unit_id]))
        board.perform_action({'type': 'chain_skip'})
        phase = board.pending_chain
        self.assertIsNotNone(phase)
        self.assertEqual((phase.current_unit_id(), phase.queued_action.payload.get('segment_index')),
                         (original.unit_id, 1))
        board.perform_action(self.evade(original, 8, 4))
        next_phase = board.pending_chain
        observed = dict(selected=cast, original=original.position.to_dict(),
                        entrant=entrant.position.to_dict(), entrant_health=entrant.current_hp,
                        reaction_segment=next_phase and next_phase.queued_action.payload.get('segment_index'),
                        reaction_targets=next_phase and next_phase.queued_action.target_unit_ids,
                        reactor=next_phase and next_phase.current_unit_id())
        atomic_json(Path('outcome.json'), observed)
        self.assertEqual((original.position, entrant.position, entrant.current_hp),
                         (core.Position(8, 4), core.Position(9, 4), 4))
        self.assertIsNotNone(next_phase)
        self.assertEqual((next_phase.current_unit_id(), next_phase.queued_action.payload.get('segment_index')),
                         (entrant.unit_id, 2))
        self.assertIn(entrant.unit_id, next_phase.queued_action.target_unit_ids)
        self.play(board, self.evade(entrant, 8, 5))
        self.assertEqual((original.current_hp, entrant.current_hp, entrant.current_mana, entrant.position),
                         (4, 4, 0, core.Position(8, 5)))
        atomic_json(Path('outcome.json'), observed | dict(final_health=entrant.current_hp,
                    final_cell=entrant.position.to_dict()))
