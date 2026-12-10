"""R169 dice, movement and area magic through formal actions."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


def area(left, top):
    return [dict(x=x, y=y) for y in range(top, top + 3) for x in range(left, left + 3)]


class FollowEvader(core.Trait):
    def __init__(self, evader, witness):
        super().__init__('次元魔爆迟入选区对照')
        self.evader_id = evader.unit_id
        self.witness_id = witness.unit_id
        self.cell = evader.position

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('skill_code') == 'dimension_burst' and reaction.actor_id == self.evader_id
                and reaction.payload.get('action_code') == 'evasion'):
            witness = battle.get_unit(self.witness_id)
            battle.move_unit(witness, self.cell, via_skill=True, forced=True,
                             triggered_by_reaction=True, max_distance=1, straight_only=True)


class SacredMagusArcana(MirrorCommonAudit):
    def standard_recovers_missing_mana_without_previewing_the_die(self):
        actor, enemy = create_hero('excel_r169', 1), create_hero('fire_funeral', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 15, 2)], (actor, enemy))
        actor.current_mana = 0
        actor.cannot_move = True
        summon = actor.get_skill('magic_beast')
        summon.next_free_turn_index = summon.owner_turn_index + 1
        skill_code = 'magic_attraction'
        cast = self.skill(actor, skill_code)
        self.save_board(battle, actor, '零魔、免费召兽尚未到期，当前不可能可靠进攻')
        state = random.getstate(), battle.chess_rng.getstate()
        legal = battle.action_snapshot_for(actor)
        self.assertTrue(any(item.get('code') == skill_code and item['available'] for item in legal['actions']))
        self.assertEqual((random.getstate(), battle.chess_rng.getstate()), state)
        self.play(battle, cast)
        self.assertIn(actor.current_mana, range(1, 7))
        actual = actor.current_mana
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)
        self.assertEqual(actor.current_mana, actual)

        standard = self.restore()
        source = standard.get_unit(actor.unit_id)
        state = random.getstate(), standard.chess_rng.getstate()
        picked, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        self.assertEqual((random.getstate(), standard.chess_rng.getstate()), state)
        self.assertEqual(picked.get('skill_code'), skill_code)
        self.play(standard, picked)
        self.assertEqual((source.current_mana, source.get_skill(skill_code).uses_this_battle), (actual, 1))
        self.advance(standard, source)
        source.current_mana = source.max_mana() - 0.25
        self.play(standard, cast)
        self.assertEqual((source.current_mana, source.get_skill(skill_code).uses_this_battle), (source.max_mana(), 2))
        self.advance(standard, source)
        with self.assertRaises(core.ActionError):
            standard.perform_action(cast)
        self.assertEqual(source.get_skill(skill_code).uses_this_battle, 2)
        atomic_json(Path('outcome.json'), dict(manual=cast, standard=picked, real_die_recovery=actual,
                    next_use_capped_at=source.max_mana(), fulfilled_uses=2))

    def standard_blinks_out_of_reach_when_normal_move_is_spent(self):
        actor, pursuer = create_hero('excel_r169', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, 5, 5), (pursuer, 5, 6)], (actor, pursuer))
        actor.current_hp, actor.normal_move_actions_used = 0.25, 1
        pursuer.base_stats.attack, pursuer.base_stats.defense = 10, 7
        pursuer.base_stats.speed, pursuer.base_stats.attack_range = 2, 1
        initial = actor.position
        self.assertGreaterEqual(pursuer.normal_move_distance() + pursuer.targeting_range(), initial.distance_to(pursuer.position))
        skill_code = 'sacred_blink'
        rejected = self.skill(actor, skill_code, **pursuer.position.to_dict())
        with self.assertRaises(core.ActionError):
            battle.perform_action(rejected)
        self.assertEqual(actor.get_skill(skill_code).uses_this_battle, 0)
        control = self.skill(actor, skill_code, x=0, y=0)
        self.save_board(battle, actor, '本体残血且已用过移动，高攻重甲敌邻接，瞬移能逃出其移动加攻击范围')

        def verify(board, payload):
            source = board.get_unit(actor.unit_id)
            threat = board.get_unit(pursuer.unit_id)
            self.play(board, payload)
            self.assertGreater(source.position.distance_to(threat.position),
                               threat.normal_move_distance() + threat.targeting_range())
            self.assertGreater(source.position.distance_to(initial), source.normal_move_distance())
            self.assertEqual((source.current_mana, source.normal_move_actions_used,
                              source.get_skill(skill_code).uses_this_battle), (7, 1, 1))
            self.advance(board, source)
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(source, skill_code, **initial.to_dict()))
            return source.position.to_dict()

        manual = verify(battle, control)
        standard = self.restore()
        picked, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        self.assertEqual(picked.get('skill_code'), skill_code)
        auto = verify(standard, picked)
        atomic_json(Path('outcome.json'), dict(manual=control, manual_landing=manual, standard=picked, standard_landing=auto))

    def standard_bursts_three_hostiles_without_the_friendly_casualty(self):
        actor = create_hero('excel_r169', 1)
        first, second, third = [create_hero('elite_soldier', 2) for _ in range(3)]
        friend = create_hero('bard', 1)
        pieces = [(actor, 5, 5), (first, 9, 4), (second, 10, 5), (third, 9, 6), (friend, 10, 3)]
        battle = self.make_board(pieces, (actor, first))
        actor.cannot_move = True
        for unit in (first, second, third, friend):
            unit.current_hp, unit.current_mana = 0.25, 0
        second.shields = 1
        targets = (first, second, third)
        control = self.skill(actor, 'dimension_burst', cells=area(8, 4))
        risky = self.skill(actor, 'dimension_burst', cells=area(8, 3))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.skill(actor, 'dimension_burst', cells=area(8, 4)[:-1]))
        self.assertEqual(actor.current_mana, 7)
        self.save_board(battle, actor, '能用3×3破盾同杀三个残血敌将，另一方向会杀友军且少杀一名敌将')
        avoid = self.restore()
        self.play(avoid, risky)
        self.assertNotIn(friend.unit_id, avoid.units)
        self.assertIn(third.unit_id, avoid.units)

        def resolve(board, payload):
            source = board.get_unit(actor.unit_id)
            queued = board.build_queued_action(payload)
            self.assertCountEqual(queued.target_unit_ids, [unit.unit_id for unit in targets])
            self.assertTrue(queued.payload['ignore_shield'])
            self.play(board, payload)
            self.assertTrue(all(unit.unit_id not in board.units for unit in targets))
            self.assertEqual(board.get_unit(friend.unit_id).current_hp, 0.25)
            self.assertEqual((source.current_mana, source.get_skill('dimension_burst').uses_this_turn), (4, 1))
            self.assertTrue(source.get_skill('dimension_burst').can_use(board, source)[0])
            return dict(mana=source.current_mana, kills=[unit.unit_id for unit in targets], friend_hp=0.25)

        self.compare(battle, actor, '盾敌及两残兵位于安全三格方阵，另一方向会伤友方', control, resolve)

    def burst_only_hurts_original_recipients_that_stay_in_area(self):
        actor, evader, witness, shielded, immune = [create_hero(code, side) for code, side in (
            ('excel_r169', 1), ('excel_r168', 2), ('elite_soldier', 2), ('elite_soldier', 2), ('bard', 2))]
        battle = self.make_board([(actor, 5, 5), (evader, 9, 4), (witness, 9, 3), (shielded, 9, 5),
                                  (immune, 10, 5)], (actor, evader))
        actor.traits.append(FollowEvader(evader, witness).bind(actor))
        for target in (evader, witness, shielded, immune):
            target.current_hp = target.max_health = 2
            target.base_stats.defense = 4
            target.current_mana = 0
        evader.current_mana = 0.5
        shielded.shields = immune.shields = 1
        immune.magic_immunity = True
        cast = self.skill(actor, 'dimension_burst', cells=area(8, 4))
        battle.perform_action(cast)
        self.assertEqual(battle.pending_chain.current_unit_id(), evader.unit_id)
        self.assertCountEqual(battle.pending_chain.queued_action.target_unit_ids,
                              [evader.unit_id, shielded.unit_id, immune.unit_id])
        evade = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=8, y=3)
        self.play(battle, evade)
        self.assertEqual((evader.position, evader.current_hp), (core.Position(8, 3), 2))
        self.assertEqual(witness.position, core.Position(9, 4))
        atomic_json(Path('outcome.json'), dict(action=cast, evade=evade, original_evader_hp=evader.current_hp,
                    late_hp=witness.current_hp, shielded_hp=shielded.current_hp, immune_hp=immune.current_hp))
        self.assertEqual(witness.current_hp, 2)
        self.assertEqual((shielded.current_hp, shielded.total_shields()), (1.5, 0))
        self.assertEqual((immune.current_hp, immune.total_shields(), actor.current_mana), (2, 1, 4))
