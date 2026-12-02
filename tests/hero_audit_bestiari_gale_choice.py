"""R195 Gale with actual damage, allied positioning and complete Standard decisions."""

from pathlib import Path
import random

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BestiariGaleChoice(MirrorCommonAudit):
    code = 'gladiator_gale'
    origin = core.Position(5, 5)

    def tactical_board(self, pieces, order, *, signed=False, width=16, height=16):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=width, height=height)
        board.chess_rng = random.Random(seed)
        board.fast_ai_simulation = True
        board.record_live_visual_events = False
        for unit, x, y in pieces:
            board.add_unit(unit, core.Position(x, y))
        if signed:
            for i in range(30 - len(pieces)):
                unit = create_hero('elite_soldier', 2)
                unit.current_mana = 0
                unit.cannot_attack = unit.cannot_move = True
                board.add_unit(unit, core.Position(i % 16, 13 + i // 16))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        return board

    def gale(self, owner, ally, cells):
        return self.skill(owner, self.code, choice_code=f'swap:{ally.unit_id}',
                          cells=[dict(x=x, y=y) for x, y in cells])

    @staticmethod
    def attack(owner, target):
        return dict(type='attack', unit_id=owner.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def combat_setup(unit, *, hp, defense, shield=0):
        unit.max_health = unit.current_hp = hp
        unit.base_stats.defense = defense
        unit.current_mana, unit.shields = 0, shield

    def standard_gale_selects_a_safe_line_and_a_real_followup_partner(self):
        owner, ranged, short, enemy, shielded, west = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('bard', 1), ('bard', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.tactical_board([(owner, 5, 5), (ranged, 2, 8), (short, 3, 5), (enemy, 9, 5),
                                     (shielded, 10, 5), (west, 1, 5)],
                                    (owner, ranged, short, enemy, shielded, west), signed=True)
        owner.current_mana = ranged.current_mana = 0
        owner.normal_move_actions_used = owner.normal_move_actions_per_turn()
        ranged.base_stats.attack, ranged.base_stats.attack_range = 6, 4
        short.base_stats.attack_range = 1
        self.combat_setup(short, hp=0.25, defense=2)
        self.combat_setup(enemy, hp=1.5, defense=2)
        self.combat_setup(shielded, hp=3, defense=2, shield=1)
        self.combat_setup(west, hp=4, defense=2)
        for unit in (enemy, shielded, west):
            unit.cannot_attack = unit.cannot_move = True
        east = [(x, 5) for x in range(6, 11)]
        westward = [(x, 5) for x in range(4, -1, -1)]
        good = self.gale(owner, ranged, east)
        bad_partner = self.gale(owner, short, east)
        bad_line = self.gale(owner, ranged, westward)
        self.assertFalse(board.unit_target_in_range_and_line(ranged, enemy, ranged.targeting_range()))
        self.assertFalse(board.unit_target_in_range_and_line(owner, enemy, owner.targeting_range()))
        self.assertEqual((owner.targeting_range(), owner.get_skill(self.code).mana_cost), (1, 0))
        for invalid in (self.gale(owner, ranged, east[:4]),
                        self.gale(owner, ranged, east[:4] + [(10, 6)]),
                        self.gale(owner, enemy, east)):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((owner.current_mana, owner.get_skill(self.code).uses_this_turn), (0, 0))
        self.save_board(board, owner, '30单位，东线伤敌与破盾，换长范队友能原地接力。西线虽也命中敌人，却会击破友军。')

        harmful = self.restore()
        self.assertCountEqual(harmful.build_queued_action(bad_line).target_unit_ids, [short.unit_id, west.unit_id])
        self.play(harmful, bad_line)
        self.assertNotIn(short.unit_id, harmful.units)
        self.assertEqual((harmful.get_unit(west.unit_id).current_hp, harmful.get_unit(enemy.unit_id).current_hp),
                         (3, 1.5))
        self.assertEqual(harmful.get_unit(owner.unit_id).position, core.Position(2, 8))

        def settle(world, action):
            actor, foe, blocked = (world.get_unit(unit.unit_id) for unit in (owner, enemy, shielded))
            self.assertEqual(action.get('skill_code'), self.code)
            receipt = world.build_queued_action(action)
            self.assertCountEqual(receipt.target_unit_ids, [enemy.unit_id, shielded.unit_id])
            self.assertEqual(receipt.target_cells, [core.Position(x, y) for x, y in east])
            self.assertFalse(receipt.payload['ignore_shield'])
            partner = world.get_unit(receipt.payload['gladiator_ally_id'])
            old_partner = partner.position
            self.play(world, action)
            self.assertEqual((actor.position, partner.position), (old_partner, self.origin))
            self.assertEqual((foe.current_hp, blocked.current_hp, blocked.total_shields()), (0.5, 3, 0))
            self.assertEqual((actor.current_mana, actor.max_mana(), actor.normal_move_actions_per_turn(),
                              actor.get_skill(self.code).uses_this_turn), (0, 4, 1, 1))
            self.advance(world, partner)
            followup = self.attack(partner, foe)
            if partner.unit_id == ranged.unit_id:
                self.play(world, followup)
                self.assertNotIn(foe.unit_id, world.units)
            else:
                self.assertEqual(partner.unit_id, short.unit_id)
                with self.assertRaises(core.ActionError):
                    world.perform_action(followup)
                self.assertEqual(foe.current_hp, 0.5)
            return dict(partner=partner.unit_id, owner_landing=actor.position.to_dict(),
                        partner_landing=partner.position.to_dict(), blocked_hp=blocked.current_hp,
                        shield_after=blocked.total_shields(), enemy_defeated=not foe.alive)

        expected = settle(board, good)
        alternative = settle(self.restore(), bad_partner)
        live = self.restore()
        actual_owner = live.get_unit(owner.unit_id)
        actual_units = len(live.all_units())
        chosen, sample, count = JeraTravelAudit.standard_choice(live, actual_owner)
        record = dict(manual=good, manual_result=expected, alternate_partner=bad_partner,
                      alternate_partner_result=alternative, adverse_line=bad_line,
                      adverse_ally_defeated=True, standard_choice=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertIsNotNone(chosen)
        self.assertGreater(count, 0)
        result = settle(live, chosen)
        atomic_json(Path('outcome.json'), record | dict(standard_result=result))
        self.assertEqual(result, expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=count, choice=chosen, samples_wall_cpu_ms=[sample],
                    verified_components=[self.code], selection='完整标准选无友伤直线和可实际接力的换位队友'))

    def standard_holds_when_the_only_damaging_line_kills_a_teammate(self):
        owner, safe, fragile, enemy = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('bard', 1), ('bard', 1), ('bard', 2)))
        board = self.tactical_board([(owner, 5, 5), (safe, 5, 3), (fragile, 7, 5), (enemy, 9, 5)],
                                    (owner, enemy, safe, fragile), signed=True)
        owner.current_mana = safe.current_mana = 0
        owner.normal_move_actions_used = owner.normal_move_actions_per_turn()
        safe.base_stats.attack_range = fragile.base_stats.attack_range = 1
        self.combat_setup(fragile, hp=0.25, defense=2)
        self.combat_setup(enemy, hp=4, defense=3)
        enemy.cannot_attack = enemy.cannot_move = True
        damaging = self.gale(owner, safe, [(x, 5) for x in range(6, 11)])
        self.assertCountEqual(board.build_queued_action(damaging).target_unit_ids, [enemy.unit_id, fragile.unit_id])
        self.save_board(board, owner, '30单位，唯一伤敌的暴风同时击破友军，换位也无法开放原地追击。')
        self.play(board, damaging)
        self.assertNotIn(fragile.unit_id, board.units)
        self.assertEqual((enemy.current_hp, owner.position, safe.position),
                         (3.5, core.Position(5, 3), self.origin))

        live = self.restore()
        actor, vulnerable, foe = (live.get_unit(unit.unit_id) for unit in (owner, fragile, enemy))
        chosen, sample, count = JeraTravelAudit.standard_choice(live, actor)
        record = dict(manual=damaging, manual_ally_defeated=True, manual_enemy_hp=enemy.current_hp,
                      standard_choice=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertIsNotNone(chosen)
        self.play(live, chosen)
        actual = (vulnerable.current_hp, foe.current_hp, actor.get_skill(self.code).uses_this_battle)
        atomic_json(Path('outcome.json'), record | dict(standard_result=actual))
        self.assertEqual(chosen['type'], 'end_turn')
        self.assertEqual(actual, (0.25, 4, 0))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(live.all_units()),
                    seed=self.audit_spec['seed'], candidates=count, choice=chosen, samples_wall_cpu_ms=[sample],
                    verified_components=[self.code], selection='完整标准避免以击破自己人换取0.5伤害'))

    def clipped_gale_hits_then_uses_the_nearest_jointly_legal_large_swap(self):
        owner, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('excel_r190', 1), ('bard', 2)))
        board = self.tactical_board([(owner, 1, 4), (ally, 7, 7), (enemy, 0, 4)],
                                    (owner, enemy), width=12, height=11)
        board.blocked_cells.add((2, 5))
        owner.current_mana = 0
        self.combat_setup(enemy, hp=4, defense=2)
        old_owner, old_ally = owner.position, ally.position
        self.assertEqual((ally.footprint_width, ally.footprint_height), (2, 2))
        self.assertFalse(board.can_place_unit(ally, old_owner, ignore=ally, mover=ally))
        cast = self.gale(owner, ally, [(0, 4)])
        queued = board.build_queued_action(cast)
        self.assertEqual((queued.target_cells, queued.target_unit_ids),
                         ([core.Position(0, 4)], [enemy.unit_id]))
        self.play(board, cast)
        atomic_json(Path('outcome.json'), dict(action=cast, enemy_hp=enemy.current_hp,
                    owner=owner.position.to_dict(), ally=ally.position.to_dict(),
                    footprint=[cell.to_dict() for cell in board.unit_cells(ally)]))
        self.assertEqual((enemy.current_hp, owner.position, ally.position),
                         (3, old_ally, core.Position(1, 3)))
        self.assertTrue(board.can_place_unit(ally, ally.position, ignore=ally, mover=ally))
        self.assertFalse(set(board.unit_cells(ally)) & set(board.unit_cells(owner)))
        self.assertEqual((owner.current_mana, owner.get_skill(self.code).uses_this_turn), (0, 1))
