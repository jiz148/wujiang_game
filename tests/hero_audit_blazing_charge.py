"""R173 烈炎冲击 through real directions, reactions and turn slots."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ChargeReactionReceipt(core.Trait):
    """Sends a waiting combatant into the exact cell vacated by evasion."""

    def __init__(self, evader, entrant):
        super().__init__('烈炎冲击连锁见证')
        self.evader = evader
        self.entrant = entrant
        self.original_cell = evader.position
        self.knockback_position = None

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if declared.payload.get('skill_code') != 'blazing_charge':
            return
        code = reaction.payload.get('action_code')
        if code == 'knockback':
            self.knockback_position = self.owner.position
        if code == 'evasion' and reaction.actor_id == self.evader.unit_id:
            battle.move_unit(self.entrant, self.original_cell, via_skill=True, forced=True,
                             triggered_by_reaction=True, max_distance=1)


class BlazingChargeAudit(MirrorCommonAudit):
    def charge(self, actor, dx=1, dy=0):
        return self.skill(actor, 'blazing_charge', direction=dict(dx=dx, dy=dy))

    def take_reactions(self, battle, responses):
        remaining = {action['unit_id']: action for action in responses}
        for _ in range(48):
            if battle.pending_chain is None:
                self.assertFalse(remaining)
                return
            current = battle.pending_chain.current_unit_id()
            response = remaining.pop(current, None)
            battle.perform_action(response or {'type': 'chain_skip'})
        self.fail('烈炎冲击连锁未能结束')

    def standard_charge_hits_two_distant_enemies_and_resets_sky_fire(self):
        actor, first, fifth, friend, diagonal, witness = [create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 1), ('elite_soldier', 2), ('elite_soldier', 2))]
        battle = self.make_board([(actor, 3, 4), (first, 7, 5), (fifth, 8, 5), (friend, 7, 9),
                                  (diagonal, 8, 10), (witness, 11, 5)], (actor, witness))
        actor.current_mana = 0
        for unit in (first, fifth, friend, diagonal, witness):
            unit.current_mana = 0
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=3, y=5))
        self.assertEqual((actor.position, actor.normal_move_actions_used),
                         (core.Position(3, 5), 1))
        sky_action = self.skill(actor, 'sky_fire')
        self.play(battle, sky_action)
        sky = actor.get_skill('sky_fire')
        skill = actor.get_skill('blazing_charge')
        self.assertTrue(battle.unit_in_weather('烈日', actor))
        self.assertEqual((actor.current_mana, sky.uses_this_battle), (0, 1))
        with self.assertRaises(core.ActionError):
            battle.perform_action(sky_action)
        preview = skill.preview(battle, actor)
        self.assertEqual(preview['selection']['mode'], 'direction_only')
        self.assertIn(dict(dx=1, dy=0, label='+1,+0'), preview['selection']['directions'])
        for invalid in (self.charge(actor, dx=-1), self.charge(actor, dx=2)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(invalid)
        self.assertEqual((skill.uses_this_battle, skill.cooldown_remaining, sky.uses_this_battle), (0, 0, 1))
        self.assertFalse(battle.unit_target_in_range_and_line(actor, first, actor.targeting_range()))
        self.assertFalse(battle.unit_target_in_range_and_line(actor, fifth, actor.targeting_range()))
        self.save_board(battle, actor, '烈日已开启且常规移动已用，东线击杀两敌，斜线误伤友军')
        risky = self.restore()
        self.play(risky, self.charge(actor, dx=1, dy=1))
        self.assertNotIn(friend.unit_id, risky.units)
        self.assertNotIn(diagonal.unit_id, risky.units)
        self.assertIn(fifth.unit_id, risky.units)

        def settle(world, selected):
            source = world.get_unit(actor.unit_id)
            charge = source.get_skill('blazing_charge')
            weather = source.get_skill('sky_fire')
            queued = world.build_queued_action(selected)
            self.assertCountEqual(queued.target_cells, [core.Position(x, 5) for x in range(4, 9)])
            self.assertCountEqual(queued.target_unit_ids, (first.unit_id, fifth.unit_id))
            self.assertEqual(queued.payload['charge_destination'], {'x': 9, 'y': 5})
            self.play(world, selected)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, fifth)))
            self.assertEqual((source.position, source.normal_move_actions_used),
                             (core.Position(9, 5), 1))
            self.assertEqual((world.get_unit(friend.unit_id).current_hp,
                              world.get_unit(witness.unit_id).current_hp), (1, 1))
            self.assertEqual((source.current_mana, charge.cooldown_remaining, weather.uses_this_battle), (0, 3, 0))
            self.play(world, sky_action)
            self.assertEqual(weather.uses_this_battle, 1)
            self.assertTrue(world.unit_in_weather('烈日', source))
            with self.assertRaises(core.ActionError):
                world.perform_action(selected)
            for remaining in (2, 1):
                self.advance(world, source)
                self.assertEqual(charge.cooldown_remaining, remaining)
                with self.assertRaises(core.ActionError):
                    world.perform_action(selected)
            self.advance(world, source)
            self.assertEqual(charge.cooldown_remaining, 0)
            self.play(world, selected)
            self.assertEqual((source.position, charge.cooldown_remaining, charge.uses_this_battle),
                             (core.Position(15, 5), 3, 2))
            self.assertNotIn(witness.unit_id, world.units)
            return dict(targets=queued.target_unit_ids, first_landing=[9, 5], retained_friend=friend.unit_id,
                        recast_sky=True, cooldown_by_owner_end=[3, 2, 1, 0], second_landing=[15, 5])

        self.compare(battle, actor, '30单位同盘，东线两敌都在普攻范外，冲击后天火可重施',
                     self.charge(actor), settle)

    def blocked_landing_preserves_damage_and_the_reset(self):
        actor, evader, guard, friend = [create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('excel_r168', 2), ('elite_soldier', 2), ('elite_soldier', 1))]
        battle = self.make_board([(actor, 3, 5), (evader, 8, 5), (guard, 6, 5), (friend, 7, 5)], (actor, evader))
        actor.current_mana, evader.current_mana = 0, 0.5
        friend.current_mana = guard.current_mana = 0
        friend.base_stats.defense = 6
        guard.shields = 1
        weather = self.skill(actor, 'sky_fire')
        self.play(battle, weather)
        self.assertEqual(actor.get_skill('sky_fire').uses_this_battle, 1)
        with self.assertRaises(core.ActionError):
            battle.perform_action(weather)
        cast = self.charge(actor)
        battle.perform_action(cast)
        declaration = battle.pending_chain.queued_action
        self.assertCountEqual(declaration.target_unit_ids, (evader.unit_id, guard.unit_id, friend.unit_id))
        self.assertEqual(declaration.payload['charge_destination'], {'x': 9, 'y': 5})
        response = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=9, y=5)
        self.take_reactions(battle, (response,))
        atomic_json(Path('outcome.json'), dict(cast=cast, evasion=response, source=actor.position.to_dict(),
                    landing_occupant=evader.position.to_dict(), evader_hp=evader.current_hp,
                    ally_hp=friend.current_hp, shield_target=(guard.current_hp, guard.total_shields()),
                    sky_uses=actor.get_skill('sky_fire').uses_this_battle))
        self.assertEqual((actor.position, evader.position, evader.current_hp, evader.current_mana),
                         (core.Position(3, 5), core.Position(9, 5), 1, 0))
        self.assertEqual((friend.current_hp, guard.current_hp, guard.total_shields()), (0.75, 1, 0))
        self.assertEqual((actor.current_mana, actor.get_skill('blazing_charge').cooldown_remaining), (0, 3))
        self.assertEqual(actor.get_skill('sky_fire').uses_this_battle, 0)
        self.play(battle, weather)
        self.assertEqual(actor.get_skill('sky_fire').uses_this_battle, 1)

    def reaction_displacement_keeps_original_damage_and_cancels_the_charge_move(self):
        actor, reactor, evader, entrant, staying = [create_hero(code, side) for code, side in (
            ('excel_r173', 1), ('fire_funeral', 2), ('excel_r168', 2),
            ('elite_soldier', 2), ('elite_soldier', 2))]
        battle = self.make_board([(actor, 3, 5), (reactor, 4, 5), (evader, 6, 5),
                                  (entrant, 6, 4), (staying, 8, 5)], (actor, reactor, evader))
        actor.current_mana, reactor.current_mana, evader.current_mana = 0, 1, 0.5
        entrant.current_mana = staying.current_mana = 0
        entrant.base_stats.defense = staying.base_stats.defense = 5
        receipt = ChargeReactionReceipt(evader, entrant).bind(actor)
        actor.traits.append(receipt)
        cast = self.charge(actor)
        battle.perform_action(cast)
        declared = battle.pending_chain.queued_action
        self.assertCountEqual(declared.target_unit_ids, (reactor.unit_id, evader.unit_id, staying.unit_id))
        self.assertEqual(declared.payload['charge_origin'], {'x': 3, 'y': 5})
        responses = (
            dict(type='chain_react', unit_id=reactor.unit_id, action_code='knockback'),
            dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=7, y=4),
        )
        self.take_reactions(battle, responses)
        atomic_json(Path('outcome.json'), dict(cast=cast, reactions=responses,
                    position_after_knockback=(receipt.knockback_position.to_dict()
                                              if receipt.knockback_position is not None else None),
                    final_source=actor.position.to_dict(), new_occupant=entrant.position.to_dict(),
                    entrant_hp=entrant.current_hp, evader_hp=evader.current_hp,
                    original_staying_hp=staying.current_hp, reactor_hp=reactor.current_hp))
        self.assertEqual(receipt.knockback_position, core.Position(2, 5))
        self.assertEqual((reactor.current_hp, reactor.current_mana, reactor.total_shields()), (1, 0, 0))
        self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (core.Position(7, 4), 1, 0))
        self.assertEqual((entrant.position, entrant.current_hp, staying.current_hp), (core.Position(6, 5), 1, 0.75))
        self.assertEqual(actor.position, core.Position(2, 5))
