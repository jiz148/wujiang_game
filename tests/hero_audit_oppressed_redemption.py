"""R171 Redemption on real area declarations, defenses, and standard AI."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.oppressed_people import CellularPeopleTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class EnterAfterRedemptionEvasion(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('救赎后进入原区域的见证单位')
        self.evader = evader.unit_id
        self.entrant = entrant.unit_id
        self.original = evader.position

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('skill_code') == 'oppressed_redemption'
                and reaction.actor_id == self.evader
                and reaction.payload.get('action_code') == 'evasion'):
            battle.move_unit(battle.get_unit(self.entrant), self.original, via_skill=True,
                             forced=True, triggered_by_reaction=True, max_distance=1, straight_only=True)


class ObserveRedemptionSource(core.Trait):
    def __init__(self):
        super().__init__('救赎原受体记录施法者与威力')
        self.hits = []

    def on_before_damage(self, battle, ctx):
        if ctx.target is self.owner and 'oppressed_redemption' in ctx.tags:
            self.hits.append((ctx.source.alive, ctx.source.current_hp, ctx.attack_power))


class OppressedRedemptionAudit(MirrorCommonAudit):
    @staticmethod
    def body(actor):
        return next(trait for trait in actor.traits if isinstance(trait, CellularPeopleTrait))

    def redemption(self, actor, cell, left, top):
        return self.skill(actor, 'oppressed_redemption', choice_code=f'{cell.x},{cell.y}',
                          cells=[dict(x=x, y=y) for x in (left, left + 1) for y in (top, top + 1)])

    def redemption_sacrifices_weaker_endpoint_to_break_immune_enemies(self):
        actor = create_hero('excel_r171', 1)
        first, second, shielded, outside = [create_hero('elite_soldier', 2) for _ in range(4)]
        board = self.make_board([(actor, 3, 5), (first, 10, 5), (second, 11, 6),
                                 (shielded, 10, 6), (outside, 12, 5)], (actor, outside))
        for foe in (first, second, shielded, outside):
            foe.base_stats.defense = 4
            foe.current_mana = 0
            foe.magic_immunity = True
        first.current_hp = second.current_hp = 0.5
        shielded.shields = 1
        actor.cannot_move = True
        self.play(board, self.skill(actor, 'revolutionary_army'))
        body = self.body(actor)
        body.add_cell(core.Position(4, 5))
        body.add_cell(core.Position(5, 5))
        body.cell_hp[(0, 0)] = 0.25
        body.sync_total()
        source_cell = core.Position(3, 5)
        cast = self.redemption(actor, source_cell, 10, 5)
        skill = actor.get_skill('oppressed_redemption')
        self.assertEqual({choice['code'] for choice in skill.preview(board, actor)['selection']['choices']},
                         {'3,5', '5,5'})
        for invalid in (self.redemption(actor, core.Position(4, 5), 10, 5),
                        self.redemption(actor, source_cell, 11, 5),
                        dict(cast, cells=cast['cells'][:-1])):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((actor.current_hp, skill.uses_this_battle), (2.25, 0))
        self.assertEqual((board.distance_between_units(actor, first), board.distance_between_units(actor, second)),
                         (5, 6))

        def settle_cast(world, action):
            source = world.get_unit(actor.unit_id)
            shielded_unit = world.get_unit(shielded.unit_id)
            witness = world.get_unit(outside.unit_id)
            queued = world.build_queued_action(action)
            self.assertCountEqual(queued.target_unit_ids, [first.unit_id, second.unit_id, shielded.unit_id])
            self.assertTrue(queued.payload['ignore_magic_immunity'])
            self.assertFalse(queued.payload['ignore_shield'])
            self.play(world, action)
            self.assertNotIn(first.unit_id, world.units)
            self.assertNotIn(second.unit_id, world.units)
            self.assertEqual((shielded_unit.current_hp, shielded_unit.total_shields(), witness.current_hp), (1, 0, 1))
            self.assertCountEqual(world.unit_cells(source), [core.Position(4, 5), core.Position(5, 5)])
            self.assertEqual((source.current_hp, source.current_mana), (2, 0))
            repeat = self.redemption(source, core.Position(4, 5), 10, 5)
            self.play(world, repeat)
            self.assertEqual((shielded_unit.current_hp, witness.current_hp, source.current_hp, source.current_mana),
                             (0.5, 1, 1, 0))
            self.assertEqual(source.get_skill('oppressed_redemption').uses_this_turn, 2)
            return dict(sacrifice=action['choice_code'], hits=[first.unit_id, second.unit_id],
                        hp_after_second=source.current_hp, shielded_hp_after_second=shielded_unit.current_hp)

        self.compare(board, actor, '三格本体，较弱端点可换取破坏两名魔免敌人并消耗第三个敌人的盾', cast, settle_cast)

    def final_cell_is_lost_before_damage_to_the_original_staying_recipient(self):
        actor, evader, guard, entrant = [create_hero(code, side) for code, side in (
            ('excel_r171', 1), ('excel_r168', 2), ('elite_soldier', 2), ('elite_soldier', 2))]
        board = self.make_board([(actor, 5, 5), (evader, 8, 5), (guard, 9, 5), (entrant, 7, 5)],
                                (actor, evader))
        for foe in (evader, guard, entrant):
            foe.base_stats.defense = 4
            foe.current_mana = 0
        guard.magic_immunity = True
        evader.current_mana = 0.5
        actor.traits.append(EnterAfterRedemptionEvasion(evader, entrant).bind(actor))
        observer = ObserveRedemptionSource().bind(guard)
        guard.traits.append(observer)
        cast = self.redemption(actor, actor.position, 8, 5)
        board.perform_action(cast)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [evader.unit_id, guard.unit_id])
        self.assertTrue(actor.alive)
        evade = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=8, y=4)
        self.play(board, evade)
        result = dict(cast=cast, evade=evade, actor_alive=actor.alive, actor_mana=actor.current_mana,
                      original_guard_hp=guard.current_hp, evader_hp=evader.current_hp,
                      entrant_hp=entrant.current_hp, damage_observations=observer.hits)
        atomic_json(Path('outcome.json'), result)
        self.assertNotIn(actor.unit_id, board.units)
        self.assertEqual((actor.current_hp, actor.current_mana), (0, 0))
        self.assertEqual(observer.hits, [(False, 0, 4)])
        self.assertEqual((guard.current_hp, evader.current_hp, evader.position, evader.current_mana),
                         (0.5, 1, core.Position(8, 4), 0))
        self.assertEqual((entrant.position, entrant.current_hp), (core.Position(8, 5), 1))

    def standard_retains_last_cell_instead_of_spending_it_on_an_ordinary_shield(self):
        actor = create_hero('excel_r171', 1)
        guard = create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 5, 5), (guard, 8, 5)], (actor, guard))
        self.play(board, self.skill(actor, 'revolutionary_army'))
        actor.cannot_move = True
        guard.current_mana = 0
        guard.magic_immunity = True
        guard.shields = 1
        cast = self.redemption(actor, actor.position, 8, 5)
        self.save_board(board, actor, '末格救赎只会消耗一层普通盾，留在原位可以保住主体')
        self.play(board, cast)
        self.assertNotIn(actor.unit_id, board.units)
        self.assertEqual((guard.current_hp, guard.total_shields()), (1, 0))

        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=cast, manual_lost_last_cell=True,
                    manual_guard_hp=guard.current_hp, manual_guard_shields=guard.total_shields(), standard_choice=chosen))
        self.assertNotEqual(chosen.get('skill_code'), 'oppressed_redemption')
        self.play(standard, chosen)
        saved, protected = standard.get_unit(actor.unit_id), standard.get_unit(guard.unit_id)
        self.assertEqual((saved.current_hp, protected.current_hp), (1, 1))
