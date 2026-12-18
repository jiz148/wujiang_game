"""R182 real blast points, shields, and standard-AI detonation choices."""

from pathlib import Path

from hero_audit_yaichi_fence import YaichiFenceAudit
from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.firegate import FiregateBlastPoint, blast_points
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FiregateDetonationAudit(YaichiFenceAudit):
    chain = 'firegate_chain_blast'
    focus = 'firegate_focus_blast'
    cells = staticmethod(ZiyanCommonAudit.cells)
    compare = ZiyanCommonAudit.compare

    @staticmethod
    def stage(board, source, *cells):
        start = max((point.point_id for point in blast_points(board)), default=0) + 1
        for point_id, (x, y) in enumerate(cells, start):
            board.add_field_effect(FiregateBlastPoint(source.unit_id, core.Position(x, y), point_id), source=source)

    @staticmethod
    def health(unit, value):
        unit.max_health = unit.current_hp = value
        unit.current_mana = 0

    @staticmethod
    def restrict(board, actor, *spent):
        actor.current_mana = 0
        actor.cannot_move = True
        for code in ('firegate_bomb_whip', 'firegate_divine_fire', *spent):
            skill = actor.get_skill(code)
            skill.sync_turn_scope(board)
            skill.uses_this_turn = 1

    def chain_stacks_real_hits_breaks_only_one_shield_and_clears_global_points(self):
        actor = create_hero('excel_r182', 1)
        stacked, distant, immune = (create_hero('elite_soldier', 2) for _ in range(3))
        board = self.board([(actor, 1, 3), (stacked, 5, 3), (distant, 8, 3), (immune, 8, 4)],
                           (actor, stacked), width=10, height=10, thirty=True)
        self.restrict(board, actor)
        for unit, hp in ((stacked, 1.75), (distant, 1), (immune, 8)):
            self.health(unit, hp)
        stacked.shields = immune.shields = 1
        immune.magic_immunity = True
        self.stage(board, actor, (5, 3), (5, 3), (8, 3), (8, 4), (8, 5))
        cast = self.skill(actor, self.chain)
        local = self.skill(actor, self.focus, x=5, y=3)
        declared = board.build_queued_action(cast)
        self.assertCountEqual(declared.target_unit_ids, (stacked.unit_id, distant.unit_id, immune.unit_id))
        self.assertEqual(len(board.all_units()), 30)
        self.save_board(board, actor, '30单位，近靶双爆点一盾、超出集中范的远靶、魔免和空格各有独立点。')
        alternative = self.restore()
        self.play(alternative, local)
        alternate_near, alternate_far = (alternative.get_unit(unit.unit_id) for unit in (stacked, distant))
        self.assertEqual((alternate_near.current_hp, alternate_near.total_shields(), alternate_far.current_hp),
                         (1.75, 0, 1))
        self.assertEqual([point.point_id for point in blast_points(alternative)], [3, 4, 5])

        def resolve(world, action):
            owner, near, magic = (world.get_unit(unit.unit_id) for unit in (actor, stacked, immune))
            skill = owner.get_skill(self.chain)
            self.assertEqual(action.get('skill_code'), self.chain)
            self.play(world, action)
            self.assertEqual((near.current_hp, near.total_shields()), (0.75, 0))
            self.assertNotIn(distant.unit_id, world.units)
            self.assertEqual((magic.current_hp, magic.total_shields()), (8, 1))
            self.assertEqual((owner.current_mana, skill.uses_this_turn, blast_points(world)), (0, 1, []))
            self.stage(world, owner, (5, 3))
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.assertEqual((near.current_hp, len(blast_points(world))), (0.75, 1))
            self.advance(world, owner)
            self.play(world, cast)
            self.assertNotIn(stacked.unit_id, world.units)
            self.assertEqual((owner.current_mana, skill.uses_this_turn, blast_points(world)), (0, 1, []))
            return dict(near_hp_after_first=0.75, far_defeated=True, both_points_expended=True, renewed=True)

        self.compare(board, actor, '30单位：连锁可用两次独立爆点拆盾后伤近靶，同时炸毁范外一名敌人。', cast, resolve)

    def focus_prefers_the_unshielded_equal_target_and_clears_only_its_neighborhood(self):
        actor = create_hero('excel_r182', 1)
        decoy, target = (create_hero('elite_soldier', 2) for _ in range(2))
        nearby_ally = create_hero('elite_soldier', 1)
        board = self.board([(actor, 1, 3), (decoy, 5, 1), (target, 5, 4), (nearby_ally, 5, 5)],
                           (actor, decoy), width=10, height=10, thirty=True)
        self.restrict(board, actor, self.chain)
        for unit in (decoy, target, nearby_ally):
            self.health(unit, 1)
        decoy.shields = 1
        # Distinct groups: the third target point is diagonally adjacent and outside 范4.
        self.stage(board, actor, (5, 4), (5, 4), (6, 5), (5, 1), (4, 0), (6, 2), (8, 5))
        good = self.skill(actor, self.focus, x=5, y=4)
        bad = self.skill(actor, self.focus, x=5, y=1)
        invalid = self.skill(actor, self.focus, x=6, y=4)
        with self.assertRaises(core.ActionError):
            board.perform_action(invalid)
        self.assertEqual((len(board.all_units()), len(blast_points(board)), actor.current_mana), (30, 7, 0))
        skill = actor.get_skill(self.focus)
        self.assertEqual([len(skill.nearby_points(board, unit.position)) for unit in (target, decoy)], [3, 3])
        self.assertListEqual(board.build_queued_action(good).target_unit_ids, [target.unit_id])
        self.save_board(board, actor, '30单位，两敌同血同等级同爆点数；只有一名有盾。相邻友军不在所选格内。')
        alternate = self.restore()
        self.play(alternate, bad)
        guard, survivor = (alternate.get_unit(unit.unit_id) for unit in (decoy, target))
        self.assertEqual((guard.current_hp, guard.total_shields(), survivor.current_hp), (1, 0, 1))
        self.assertEqual([point.point_id for point in blast_points(alternate)], [1, 2, 3, 7])

        def resolve(world, action):
            owner, other, bystander = (world.get_unit(unit.unit_id) for unit in (actor, decoy, nearby_ally))
            focus = owner.get_skill(self.focus)
            self.assertEqual((action.get('skill_code'), action.get('x'), action.get('y')), (self.focus, 5, 4))
            self.play(world, action)
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual((other.current_hp, other.total_shields(), bystander.current_hp), (1, 1, 1))
            self.assertEqual([point.point_id for point in blast_points(world)], [4, 5, 6, 7])
            self.play(world, bad)
            self.assertEqual((other.current_hp, other.total_shields(), owner.current_mana, focus.uses_this_turn),
                             (1, 0, 0, 2))
            self.assertEqual([point.point_id for point in blast_points(world)], [7])
            return dict(defeated=target.unit_id, ally_hp=bystander.current_hp, preserved=[7])

        self.compare(board, actor, '30单位，只有无盾受体的三点集中爆破能实际击破。', good, resolve)

    def standard_avoids_spending_excess_chain_damage_at_the_cost_of_a_friendly_loss(self):
        actor, victim, ally = (create_hero(code, side) for code, side in (
            ('excel_r182', 1), ('elite_soldier', 2), ('bard', 1)))
        board = self.board([(actor, 1, 3), (victim, 5, 2), (ally, 6, 4)],
                           (actor, victim), width=10, height=10, thirty=True)
        self.restrict(board, actor)
        self.health(victim, 1)
        self.health(ally, 0.5)
        self.stage(board, actor, (5, 2), (5, 2), (5, 2), (6, 4))
        safe = self.skill(actor, self.focus, x=5, y=2)
        wasteful = self.skill(actor, self.chain)
        self.assertEqual(len(board.all_units()), 30)
        self.save_board(board, actor, '30单位，三点压在一名一血敌人身上；全场爆破还会杀死无盾友军。')
        alternate = self.restore()
        self.play(alternate, wasteful)
        self.assertNotIn(victim.unit_id, alternate.units)
        self.assertNotIn(ally.unit_id, alternate.units)
        self.assertFalse(blast_points(alternate))

        def resolve(world, action):
            friend = world.get_unit(ally.unit_id)
            self.assertEqual((action.get('skill_code'), action.get('x'), action.get('y')), (self.focus, 5, 2))
            self.play(world, action)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual((friend.current_hp, [point.point_id for point in blast_points(world)]), (0.5, [4]))
            return dict(defeated=victim.unit_id, friend_hp=0.5, preserved=[4])

        self.compare(board, actor, '30单位，手动集中能击破同一敌人，不伤友军并留下远端点。', safe, resolve)

    def planted_points_stack_across_sides_and_outlive_the_original_caster(self):
        actor, other, killer, victim, reserve = (create_hero(code, side) for code, side in (
            ('excel_r182', 1), ('excel_r182', 2), ('bard', 1), ('elite_soldier', 2), ('bard', 2)))
        board = self.board([(actor, 1, 2), (other, 7, 2), (killer, 8, 2), (victim, 4, 2), (reserve, 9, 6)],
                           (actor, other, killer, victim, reserve), width=10, height=7)
        self.health(victim, 12)
        self.health(other, 0.25)
        killer.base_stats.attack = 10
        self.play(board, self.skill(actor, 'firegate_bomb_whip', cells=self.cells((2, 2), (3, 2), (4, 2))))
        self.assertEqual((victim.current_hp, actor.get_skill('firegate_bomb_whip').uses_this_turn), (11, 1))
        self.assertEqual([(point.source_id, point.cell) for point in blast_points(board)],
                         [(actor.unit_id, core.Position(x, 2)) for x in (2, 3, 4)])
        self.advance(board, other)
        self.play(board, self.skill(other, 'firegate_bomb_whip', cells=self.cells((6, 2), (5, 2), (4, 2))))
        self.assertEqual((victim.current_hp, len(blast_points(board))), (10, 6))
        middle = [point for point in blast_points(board) if point.cell == victim.position]
        self.assertEqual({point.source_id for point in middle}, {actor.unit_id, other.unit_id})
        self.assertEqual(len({point.point_id for point in middle}), 2)
        markers = [field for field in board.to_public_dict()['field_effects'] if field['name'] == '爆炸点']
        self.assertEqual([field['board_marker'] for field in markers], ['爆'] * 6)
        self.advance(board, killer)
        self.play(board, self.attack(killer, other))
        self.assertNotIn(other.unit_id, board.units)
        self.advance(board, actor)
        self.advance(board, actor)
        self.assertEqual((len(blast_points(board)), victim.current_hp), (6, 10))
        self.assertEqual(sum(point.source_id == other.unit_id for point in blast_points(board)), 3)
        self.play(board, self.skill(actor, self.focus, x=4, y=2))
        self.assertNotIn(victim.unit_id, board.units)
        remaining = [(point.source_id, point.cell) for point in blast_points(board)]
        self.assertCountEqual(remaining, [(actor.unit_id, core.Position(2, 2)), (other.unit_id, core.Position(6, 2))])
        self.play(board, self.skill(actor, self.chain))
        self.assertFalse(blast_points(board))
        atomic_json(Path('outcome.json'), dict(stacked_sources=sorted(point.source_id for point in middle),
                    original_source_defeated=True, focus_defeated=victim.unit_id,
                    focus_preserved=[cell.to_dict() for _, cell in remaining], chain_cleared=True))
