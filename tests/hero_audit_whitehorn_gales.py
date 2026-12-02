"""Exact R190 gale choices, original recipients and ordinary multibody damage."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class GaleEntrantAfterEvasion(core.Trait):
    def __init__(self, entrant, destination):
        super().__init__('真实回避后的新占格对照')
        self.entrant = entrant.unit_id
        self.destination = destination

    def on_unit_moved(self, battle, context):
        if context.unit is self.owner and 'evasion' in context.tags:
            entrant = battle.get_unit(self.entrant)
            if entrant.position != self.destination:
                battle.move_unit(entrant, self.destination, via_skill=True, forced=True,
                                 triggered_by_reaction=True, straight_only=True, exact_distance=1)


class WhiteHornGalesAudit(MirrorCommonAudit):
    silver = 'silver_gale'
    black = 'black_gale'

    def gale(self, actor, code, dx=1, dy=0):
        return self.skill(actor, code, direction=dict(dx=dx, dy=dy))

    @staticmethod
    def health(world, unit):
        body = world.units.get(unit.unit_id)
        return body.current_hp if body is not None and body.alive else 0

    @staticmethod
    def standard(world):
        return ai.choose_turn_bundle_action(world, world.current_turn_bundle_units(), 'standard')[0]

    @staticmethod
    def east_area(left, top):
        body = {(x, y) for x in (left, left + 1) for y in (top, top + 1)}
        ring = {(x, y) for x in range(left - 1, left + 3) for y in range(top - 1, top + 3)} - body
        front = {(x, y) for x in range(left + 2, left + 6) for y in range(top - 1, top + 3)}
        return {core.Position(x, y) for x, y in ring | front if 0 <= x < 16 and 0 <= y < 16}

    def gale_board(self, attack, hp):
        actor = create_hero('excel_r190', 1)
        ring, far, shield, immune, outside = (create_hero('elite_soldier', 2) for _ in range(5))
        friend = create_hero('elite_soldier', 1)
        world = self.make_board([(actor, 5, 5), (ring, 4, 5), (far, 10, 5), (shield, 9, 4),
                                 (immune, 8, 7), (outside, 11, 5), (friend, 5, 10)], (actor, outside, friend))
        actor.current_mana, actor.base_stats.attack = 0, attack
        for enemy in (ring, far):
            enemy.current_hp, enemy.base_stats.defense = hp, 4
        for unit in (outside, shield, immune, friend):
            unit.current_hp = unit.max_health = 3
            unit.base_stats.defense = 4
        shield.shields, immune.magic_immunity = 1, True
        return world, actor, (ring, far, shield, immune, outside, friend)

    def compare_gales(self, code, attack, initial_hp):
        world, actor, units = self.gale_board(attack, initial_hp)
        ring, far, shield, immune, outside, friend = units
        miracle = actor.get_skill('white_miracle')
        miracle.sync_turn_scope(world)
        miracle.uses_this_turn = 1
        opposite = self.silver if code == self.black else self.black
        manual = self.gale(actor, code)
        alternate = self.gale(actor, opposite)
        self.assertEqual(set(world.unit_cells(actor)),
                         {core.Position(x, y) for x in (5, 6) for y in (5, 6)})
        with self.assertRaises(core.ActionError):
            world.perform_action(self.gale(actor, code, 1, 1))
        self.save_board(world, actor, f'30单位，攻{attack}，东向覆盖西侧环格和最远前方；另招达不到相同击破结果。')

        def play(board, action):
            owner = board.get_unit(actor.unit_id)
            queued = board.build_queued_action(action)
            self.assertEqual(set(queued.target_cells), self.east_area(5, 5))
            self.assertCountEqual(queued.target_unit_ids, [unit.unit_id for unit in units[:4]])
            self.play(board, action)
            return dict(hp=[self.health(board, unit) for unit in units], mana=owner.current_mana,
                        attack=owner.stat('attack'), shield=board.get_unit(shield.unit_id).total_shields(),
                        uses=[owner.get_skill(key).uses_this_battle for key in (code, opposite)])

        other = play(self.restore(), alternate)
        hand = play(world, manual)
        standard = self.restore()
        choice = self.standard(standard)
        proof = dict(alternate=alternate, alternate_outcome=other, manual=manual, manual_outcome=hand, standard_choice=choice)
        atomic_json(Path('outcome.json'), proof)
        self.assertTrue(all(value > 0 for value in other['hp'][:2]))
        self.assertEqual(hand, dict(hp=[0, 0, 3, 3, 3, 3], mana=0, attack=attack, shield=0, uses=[1, 0]))
        self.assertEqual({key: (choice or {}).get(key) for key in manual}, manual)
        selected = play(standard, choice)
        self.assertEqual(selected, hand)
        if code == self.black:
            owner = standard.get_unit(actor.unit_id)
            self.advance(standard, owner)
            with self.assertRaises(core.ActionError):
                standard.perform_action(manual)
            self.play(standard, alternate)
            self.assertEqual((owner.get_skill(code).uses_this_battle, owner.get_skill(opposite).uses_this_battle,
                              owner.stat('attack'), owner.current_mana), (1, 1, attack, 0))
            self.assertEqual(self.health(standard, shield), 2.5)
        proof['resolved_standard'] = selected
        atomic_json(Path('outcome.json'), proof)

    def standard_uses_low_attack_silver_to_defeat_outer_and_ring_enemies(self):
        self.compare_gales(self.silver, 1, 0.375)

    def standard_uses_high_attack_black_and_both_battle_limits_are_independent(self):
        self.compare_gales(self.black, 6, 0.75)

    def real_evasion_does_not_add_a_new_gale_recipient(self):
        actor, evader, entrant, still = (create_hero(code, side) for code, side in (
            ('excel_r190', 1), ('excel_r168', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        world = self.make_board([(actor, 5, 5), (evader, 10, 5), (entrant, 11, 6), (still, 9, 5)],
                                (actor, still, evader))
        for unit in (evader, entrant, still):
            unit.max_health = unit.current_hp = 3
            unit.base_stats.defense = 4
        actor.current_mana, actor.base_stats.attack = 0, 4
        evader.current_mana = 0.5
        evader.traits.append(GaleEntrantAfterEvasion(entrant, core.Position(10, 6)).bind(evader))
        self.save_board(world, actor, '30单位，受体从第五格通过真实回避出区，受控反应同时移动区外见证者进入已声明的区域。')
        results = {}
        for code in (self.silver, self.black):
            board = self.restore()
            caster, dodger, later, witness = (board.get_unit(unit.unit_id) for unit in (actor, evader, entrant, still))
            cast = self.gale(caster, code)
            self.assertCountEqual(board.build_queued_action(cast).target_unit_ids, [dodger.unit_id, witness.unit_id])
            board.perform_action(cast)
            for _ in range(30):
                if board.pending_chain is None or board.pending_chain.current_unit_id() == dodger.unit_id:
                    break
                board.perform_action(dict(type='chain_skip'))
            self.assertIsNotNone(board.pending_chain)
            self.assertEqual(board.pending_chain.current_unit_id(), dodger.unit_id)
            self.assertIn('evasion', {row['action_code'] for row in board.reaction_snapshot_for(dodger)['actions']})
            reaction = dict(type='chain_react', unit_id=dodger.unit_id, action_code='evasion', x=11, y=5)
            self.play(board, reaction)
            results[code] = dict(hp=[dodger.current_hp, later.current_hp, witness.current_hp],
                                 positions=[unit.position.to_dict() for unit in (dodger, later, witness)],
                                 evasion_mana=dodger.current_mana)
        atomic_json(Path('outcome.json'), results)
        for code in (self.silver, self.black):
            self.assertEqual(results[code], dict(hp=[3, 3, 2.5], positions=[dict(x=11,y=5),dict(x=10,y=6),dict(x=9,y=5)],
                                                  evasion_mana=0))

    def edge_clipping_keeps_the_compound_area_and_each_extra_occupied_cell_adds_power(self):
        actor, single, wide, friend, outside = (create_hero(code, side) for code, side in (
            ('excel_r190', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 1), ('elite_soldier', 2)))
        wide.set_footprint_offsets(((0, 0), (1, 0)))
        world = self.make_board([(actor, 11, 5), (single, 13, 4), (wide, 14, 6), (friend, 10, 5), (outside, 14, 8)],
                                (actor, outside, friend))
        actor.base_stats.attack, actor.current_mana = 4, 0
        for unit in (single, wide, friend, outside):
            unit.current_hp = unit.max_health = 3
            unit.base_stats.defense = 4
        self.save_board(world, actor, '30单位，右棋边裁去前方4×4最后一列。两个受体同守4，分别命中1格和2格，另有身后友军和线外敌人。')
        results = {}
        for code in (self.silver, self.black):
            board = self.restore()
            owner, foil = (board.get_unit(unit.unit_id) for unit in (actor, outside))
            cast = self.gale(owner, code)
            area = set(board.build_queued_action(cast).target_cells)
            self.assertEqual(area, self.east_area(11, 5))
            self.assertEqual((len(area), len(area & set(board.unit_cells(board.get_unit(wide.unit_id))))), (20, 2))
            self.play(board, cast)
            actual = [self.health(board, unit) for unit in (single, wide, friend, outside)]
            guard_after = owner.stat('defense')
            self.advance(board, foil)
            first_end = owner.stat('defense')
            self.advance(board, owner)
            next_open = owner.stat('defense')
            self.advance(board, foil)
            results[code] = dict(hp=actual, guard=[guard_after, first_end, next_open, owner.stat('defense')])
        atomic_json(Path('outcome.json'), results)
        for code in (self.silver, self.black):
            self.assertEqual(results[code], dict(hp=[2.5, 2, 2.5, 3], guard=[7, 7, 7, 4]))
