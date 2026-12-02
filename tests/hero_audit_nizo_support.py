"""R183's registered Harden and Shensu in complete standard-AI turns."""

from hero_audit_yaichi_fence import YaichiFenceAudit
from hero_audit_ziyan_common import ZiyanCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class NizoSupportAudit(YaichiFenceAudit):
    compare = ZiyanCommonAudit.compare

    def harden_survives_real_physical_damage_and_expires_on_owner_clock(self):
        actor, attacker = create_hero('excel_r183', 1), create_hero('bard', 2)
        spare = create_hero('bard', 1)
        board = self.board([(actor, 4, 4), (attacker, 7, 4), (spare, 0, 1)],
                           (actor, attacker), width=12, height=11, thirty=True)
        actor.current_hp, actor.current_mana, actor.cannot_move = 0.5, 1, True
        attacker.base_stats.attack, attacker.base_stats.attack_range, attacker.current_mana = 4, 3, 0
        for code in ('nizo_burst', 'nizo_justice'):
            actor.get_skill(code).cooldown_remaining = 2
        cast = self.skill(actor, 'harden')
        attack = self.attack(attacker, actor)
        self.assertEqual(actor.stat('defense'), 4)

        def resolve(world, choice):
            owner, enemy = (world.get_unit(unit.unit_id) for unit in (actor, attacker))
            self.assertEqual(choice.get('skill_code'), 'harden')
            self.play(world, choice)
            status = owner.get_status('变硬')
            self.assertEqual((owner.current_mana, owner.stat('defense'), status.duration), (0, 5, 2))
            owner.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.assertEqual(owner.current_mana, 1)
            owner.current_mana = 0
            self.advance(world, enemy)
            self.play(world, attack)
            self.assertEqual((owner.current_hp, status.duration), (0.25, 2))
            self.advance(world, owner)
            self.assertEqual((owner.stat('defense'), status.duration), (5, 1))
            owner.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.advance(world, owner)
            self.assertEqual((owner.stat('defense'), owner.has_status('变硬'), owner.current_mana), (4, False, 1))
            self.play(world, cast)
            self.assertEqual((owner.stat('defense'), owner.current_mana, owner.get_skill('harden').uses_this_turn),
                             (5, 0, 1))
            return dict(surviving_hp=owner.current_hp, recast=True)

        self.compare(board, actor, '30单位，守4与0.5血会被下一真实威力4普攻击破。先加守可保0.25血。', cast, resolve)
        skipped = self.restore()
        defender, enemy = (skipped.get_unit(unit.unit_id) for unit in (actor, attacker))
        self.advance(skipped, enemy)
        self.play(skipped, attack)
        self.assertNotIn(defender.unit_id, skipped.units)

    def shensu_opens_the_unreachable_kill_and_refreshes_after_the_turn(self):
        actor, enemy = create_hero('excel_r183', 1), create_hero('elite_soldier', 2)
        spare = create_hero('bard', 1)
        start, landing = core.Position(2, 4), core.Position(8, 4)
        board = self.board([(actor, start.x, start.y), (enemy, 9, 4), (spare, 0, 1)],
                           (actor, enemy), width=12, height=11, thirty=True)
        permitted = {unit.position for unit in board.all_units()}
        permitted.update(core.Position(x, 4) for x in range(start.x, 10))
        board.blocked_cells.update((x, y) for x in range(board.width) for y in range(board.height)
                                   if core.Position(x, y) not in permitted)
        actor.current_mana, enemy.current_hp, enemy.current_mana = 1, 0.25, 0
        enemy.base_stats.defense = 1
        for code in ('nizo_burst', 'nizo_justice'):
            actor.get_skill(code).cooldown_remaining = 2
        cast = self.skill(actor, 'shensu')
        move = self.walk(actor, landing.x, landing.y)
        attack = self.attack(actor, enemy)
        base = actor.normal_move_distance()
        self.assertEqual(base, 3)
        with self.assertRaises(core.ActionError):
            board.perform_action(move)

        def resolve(world, choice):
            owner = world.get_unit(actor.unit_id)
            self.assertEqual(choice.get('skill_code'), 'shensu')
            self.play(world, choice)
            self.assertEqual((owner.position, owner.current_mana, owner.normal_move_distance(),
                              owner.normal_move_actions_used), (start, 0, base + 3, 0))
            owner.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.assertEqual(owner.current_mana, 1)
            self.play(world, move)
            self.assertEqual((owner.position, owner.normal_move_distance(), owner.normal_move_actions_used),
                             (landing, base, 1))
            self.play(world, attack)
            self.assertNotIn(enemy.unit_id, world.units)
            return dict(landed=landing.to_dict(), enemy_defeated=enemy.unit_id)

        self.compare(board, actor, '30单位，窄道必须额外走三格才有实际普攻击破机会。先神速不移动。', cast, resolve)
        unused = self.restore()
        owner, target = (unused.get_unit(unit.unit_id) for unit in (actor, enemy))
        self.play(unused, cast)
        self.assertEqual((owner.position, owner.normal_move_distance()), (start, 6))
        self.advance(unused, target)
        self.assertEqual((owner.position, owner.normal_move_distance(), owner.has_status('神速')), (start, 3, False))
        self.advance(unused, owner)
        owner.gain_mana(1)
        self.play(unused, cast)
        self.assertEqual((owner.current_mana, owner.normal_move_distance(), owner.get_skill('shensu').uses_this_turn),
                         (0, 6, 1))
