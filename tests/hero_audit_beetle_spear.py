"""R172 spear declaration, real recipient rules and standard AI."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SpearReactionMovement(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('兵刺连锁位移对照')
        self.evader_id = evader.unit_id
        self.entrant_id = entrant.unit_id
        self.vacated = evader.position

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('skill_code') == 'beetle_spear'
                and reaction.actor_id == self.evader_id and reaction.payload.get('action_code') == 'evasion'):
            battle.move_unit(battle.get_unit(self.entrant_id), self.vacated, via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, max_distance=1)
            battle.move_unit(self.owner, core.Position(5, 6), via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, max_distance=1)


class BeetleSpearAudit(MirrorCommonAudit):
    def spear(self, actor, dx=1, dy=0, length=5):
        cells = [actor.position.offset(dx * step, dy * step).to_dict() for step in range(1, length + 1)]
        return self.skill(actor, 'beetle_spear', cells=cells)

    def standard_finishes_two_enemies_with_the_current_attack_and_avoids_friendly_fire(self):
        actor, east, edge, ally, southeast, witness = [create_hero(code, side) for code, side in (
            ('excel_r172', 1), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 1), ('elite_soldier', 2), ('elite_soldier', 2))]
        board = self.make_board([(actor, 5, 5), (east, 8, 5), (edge, 10, 5), (ally, 8, 8),
                                 (southeast, 10, 10), (witness, 11, 5)], (actor, witness))
        actor.current_mana, actor.cannot_move = 0, True
        for unit in (east, edge, ally, southeast, witness):
            unit.current_hp, unit.current_mana, unit.base_stats.defense = 0.25, 0, 6
        self.assertTrue(all(len(cells) == 5 for cells in actor.get_skill('beetle_spear').patterns(board, actor)))
        self.assertEqual(len(actor.get_skill('beetle_spear').patterns(board, actor)), 8)
        self.save_board(board, actor, '第五格有第二名残血敌人，另一斜线有残血友军')
        cold = self.restore()
        self.play(cold, self.spear(actor))
        self.assertEqual((cold.get_unit(east.unit_id).current_hp, cold.get_unit(edge.unit_id).current_hp),
                         (0.1875, 0.1875))

        self.play(board, self.skill(actor, 'beetle_full_force'))
        self.assertEqual((actor.stat('attack'), actor.current_mana), (5, 0))
        skill = actor.get_skill('beetle_spear')
        for malformed in (self.spear(actor, length=4), self.spear(actor, length=6),
                          self.skill(actor, 'beetle_spear', target_unit_id=east.unit_id)):
            with self.assertRaises(core.ActionError):
                board.perform_action(malformed)
        self.assertEqual((skill.uses_this_battle, skill.cooldown_remaining), (0, 0))
        self.save_board(board, actor, '全力已开，东线可实杀两敌，东南线会误伤友军')
        risky = self.restore()
        self.play(risky, self.spear(actor, dx=1, dy=1))
        self.assertNotIn(ally.unit_id, risky.units)
        self.assertNotIn(southeast.unit_id, risky.units)
        self.assertIn(east.unit_id, risky.units)

        def settle(world, action):
            owner = world.get_unit(actor.unit_id)
            spear = owner.get_skill('beetle_spear')
            queued = world.build_queued_action(action)
            self.assertCountEqual(queued.target_unit_ids, (east.unit_id, edge.unit_id))
            self.assertFalse(queued.payload['ignore_shield'])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (east, edge)))
            self.assertEqual((world.get_unit(ally.unit_id).current_hp, world.get_unit(witness.unit_id).current_hp),
                             (0.25, 0.25))
            self.assertEqual((owner.current_mana, spear.cooldown_remaining, spear.uses_this_battle), (0, 2, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(action)
            self.advance(world, owner)
            self.assertEqual(spear.cooldown_remaining, 1)
            with self.assertRaises(core.ActionError):
                world.perform_action(action)
            self.advance(world, owner)
            self.assertEqual(spear.cooldown_remaining, 0)
            self.play(world, action)
            self.assertEqual((owner.current_mana, spear.cooldown_remaining, spear.uses_this_battle), (0, 2, 2))
            return dict(victims=list(queued.target_unit_ids), friendly_hp=0.25, outside_hp=0.25, mana=0)

        self.compare(board, actor, '全力状态的零魔五格兵刺可双杀并保留友军', self.spear(actor), settle)

    def declared_spear_uses_only_original_recipients_still_on_the_line(self):
        actor, evader, entrant, guard, immune, friendly = [create_hero(code, side) for code, side in (
            ('excel_r172', 1), ('excel_r168', 2), ('elite_soldier', 2),
            ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 1))]
        board = self.make_board([(actor, 5, 5), (evader, 8, 5), (entrant, 7, 4), (guard, 9, 5),
                                 (immune, 10, 5), (friendly, 6, 5)], (actor, evader))
        actor.traits.append(SpearReactionMovement(evader, entrant).bind(actor))
        for unit in (entrant, guard, immune, friendly):
            unit.current_mana, unit.base_stats.defense = 0, 3
        guard.shields, immune.shields, immune.magic_immunity = 1, 1, True
        evader.current_mana = 0.5
        cast = self.spear(actor)
        board.perform_action(cast)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids,
                              (evader.unit_id, guard.unit_id, immune.unit_id, friendly.unit_id))
        response = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=8, y=4)
        self.play(board, response)
        atomic_json(Path('outcome.json'), dict(cast=cast, response=response, source=actor.position.to_dict(),
                    evader=(evader.current_hp, evader.current_mana), entrant=entrant.current_hp,
                    guarded=(guard.current_hp, guard.total_shields()),
                    immune=(immune.current_hp, immune.total_shields()), friendly=friendly.current_hp))
        self.assertEqual(actor.position, core.Position(5, 6))
        self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (core.Position(8, 4), 1, 0))
        self.assertEqual((entrant.position, entrant.current_hp), (core.Position(8, 5), 1))
        self.assertEqual((guard.current_hp, guard.total_shields()), (1, 0))
        self.assertEqual((immune.current_hp, immune.total_shields()), (1, 1))
        self.assertEqual(friendly.current_hp, 0.5)

    def clipped_spear_uses_the_mounted_body_once_and_keeps_hidden_geometry(self):
        actor, rider, mount, hidden, outside = [create_hero(code, side) for code, side in (
            ('excel_r172', 1), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 2), ('elite_soldier', 2))]
        mount.is_mount = True
        mount.set_footprint_offsets(((0, 0), (-1, 0)))
        board = self.make_board([(actor, 3, 2), (rider, 1, 3), (mount, 1, 2), (hidden, 2, 2),
                                 (outside, 0, 3)], (actor, rider))
        board.set_mounted_state(rider, mount)
        for unit in (mount, rider, hidden, outside):
            unit.current_mana, unit.base_stats.defense = 3 if unit is rider else 0, 3
        mount.base_stats.defense = 4
        mount.shields = 2
        hidden.add_status(InvincibleUntilActionStatus())
        skill = actor.get_skill('beetle_spear')
        ray = self.spear(actor, dx=-1, length=3)
        preview = skill.preview(board, actor)
        self.assertIn(ray['cells'], preview['selection']['patterns'])
        self.assertNotIn(hidden.unit_id, preview['target_unit_ids'])
        queued = board.build_queued_action(ray)
        self.assertEqual(queued.target_unit_ids.count(mount.unit_id), 1)
        self.assertNotIn(rider.unit_id, queued.target_unit_ids)
        self.assertEqual(board.unit_hit_count_for_cells(mount, queued.target_cells), 2)
        self.play(board, ray)
        self.assertEqual((mount.current_hp, mount.total_shields(), rider.current_hp, outside.current_hp),
                         (1, 1, 1, 1))
        self.advance(board, actor)
        self.advance(board, actor)
        mount.shields = 0
        self.play(board, ray)
        self.assertEqual((mount.current_hp, rider.current_hp, outside.current_hp), (0.5, 1, 1))
        atomic_json(Path('outcome.json'), dict(cells=ray['cells'], recipients=queued.target_unit_ids,
                    mount_hp=mount.current_hp, rider_hp=rider.current_hp, outside_hp=outside.current_hp))
