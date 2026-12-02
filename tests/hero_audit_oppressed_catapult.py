"""Actual R171 catapult area settlement and standard-AI target choice."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


def square(left, top):
    return [dict(x=x, y=y) for x in (left, left + 1) for y in (top, top + 1)]


class CatapultPowerReceipt(core.Trait):
    def __init__(self):
        super().__init__('实战投石器威力见证')
        self.hits = []

    def on_after_damage(self, battle, ctx):
        if ctx.source is self.owner and 'oppressed_catapult' in ctx.tags:
            self.hits.append((ctx.target.unit_id, ctx.attack_power))


class CatapultLateEntrant(core.Trait):
    def __init__(self, evader, witness):
        super().__init__('投石器原格后来受体见证')
        self.evader_id = evader.unit_id
        self.witness_id = witness.unit_id
        self.position = evader.position

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('skill_code') == 'oppressed_catapult'
                and reaction.actor_id == self.evader_id and reaction.payload.get('action_code') == 'evasion'):
            battle.move_unit(battle.get_unit(self.witness_id), self.position, via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, max_distance=1)


class OppressedCatapultAudit(MirrorCommonAudit):
    def standard_selects_two_victims_without_hurting_the_ally(self):
        actor, first, second, friend = [create_hero(code, side) for code, side in (
            ('excel_r171', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('bard', 1))]
        board = self.make_board([(actor, 5, 5), (first, 10, 5), (second, 11, 6), (friend, 10, 4)], (actor, first))
        actor.cannot_move = True
        actor.get_skill('revolutionary_army').uses_this_battle = 1
        actor.traits.append(CatapultPowerReceipt().bind(actor))
        for target in (first, second, friend):
            target.current_hp, target.current_mana = 0.25, 0
            target.base_stats.defense = 3
        code = 'oppressed_catapult'
        control = self.skill(actor, code, cells=square(10, 5))
        risky = self.skill(actor, code, cells=square(10, 4))
        self.assertEqual((actor.current_mana, actor.stat('attack')), (0, 3))
        for cells in (square(10, 5)[:-1], square(11, 5)):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(actor, code, cells=cells))
        self.assertEqual(actor.get_skill(code).uses_this_battle, 0)
        self.save_board(board, actor, '范5边界能同时投中两名残血敌人，向上一格会误伤残血队友并漏一敌')
        alternate = self.restore()
        self.play(alternate, risky)
        self.assertNotIn(friend.unit_id, alternate.units)
        self.assertNotIn(first.unit_id, alternate.units)
        self.assertIn(second.unit_id, alternate.units)

        def resolve(world, payload):
            owner = world.get_unit(actor.unit_id)
            skill = owner.get_skill(code)
            receipt = next(part for part in owner.traits if isinstance(part, CatapultPowerReceipt))
            receipt.hits.clear()
            self.assertCountEqual(world.build_queued_action(payload).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, payload)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((owner.current_mana, world.get_unit(friend.unit_id).current_hp, skill.uses_this_turn),
                             (0, 0.25, 1))
            self.assertCountEqual(receipt.hits, [(first.unit_id, 2), (second.unit_id, 2)])
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            self.advance(world, owner)
            self.play(world, control)
            self.assertEqual((owner.current_mana, skill.uses_this_battle), (0, 2))
            return dict(victims=[first.unit_id, second.unit_id], power=2, ally_hp=0.25, mana=0, repeated_on_next_turn=True)

        manual = resolve(board, control)
        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=control, standard=chosen, manual_result=manual))
        self.assertEqual(chosen.get('skill_code'), code)
        result = resolve(standard, chosen)
        self.assertEqual(result, manual)
        atomic_json(Path('outcome.json'), dict(manual=control, standard=chosen, manual_result=manual, standard_result=result))

    def catapult_leaves_new_entrants_and_magic_immunity_untouched(self):
        actor, evader, late, shielded, immune, plain = [create_hero(code, side) for code, side in (
            ('excel_r171', 1), ('excel_r168', 2), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 2), ('elite_soldier', 2))]
        board = self.make_board([(actor, 5, 5), (evader, 9, 5), (late, 9, 4), (shielded, 10, 5),
                                 (immune, 10, 6), (plain, 9, 6)], (actor, evader))
        actor.traits.append(CatapultLateEntrant(evader, late).bind(actor))
        for target in (evader, late, shielded, immune, plain):
            target.base_stats.defense, target.current_mana = 3, 0
        evader.current_mana = 0.5
        shielded.shields = immune.shields = 1
        immune.magic_immunity = True
        cast = self.skill(actor, 'oppressed_catapult', cells=square(9, 5))
        board.perform_action(cast)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids,
                              [evader.unit_id, shielded.unit_id, immune.unit_id, plain.unit_id])
        evade = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=8, y=5)
        self.play(board, evade)
        atomic_json(Path('outcome.json'), dict(cast=cast, evasion=evade, late_entry_hp=late.current_hp,
                    exposed_hp=plain.current_hp, shielded=(shielded.current_hp, shielded.total_shields()),
                    immune=(immune.current_hp, immune.total_shields())))
        self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (core.Position(8, 5), 1, 0))
        self.assertEqual((late.position, late.current_hp), (core.Position(9, 5), 1))
        self.assertEqual((shielded.current_hp, shielded.total_shields()), (1, 0))
        self.assertEqual((immune.current_hp, immune.total_shields()), (1, 1))
        self.assertEqual(plain.current_hp, 0.75)

    def catapult_can_cover_the_clipped_board_corner(self):
        actor = create_hero('excel_r171', 1)
        target, witness = create_hero('elite_soldier', 2), create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 3, 3), (target, 0, 0), (witness, 1, 0)], (actor, target))
        for unit in (target, witness):
            unit.base_stats.defense, unit.current_mana = 3, 0
        control = self.skill(actor, 'oppressed_catapult', cells=[dict(x=0, y=0)])
        self.assertEqual(board.build_queued_action(control).target_unit_ids, [target.unit_id])
        self.play(board, control)
        self.assertEqual((target.current_hp, witness.current_hp, actor.current_mana), (0.75, 1, 0))
        atomic_json(Path('outcome.json'), dict(action=control, actual_hp=target.current_hp, outside_hp=witness.current_hp))
