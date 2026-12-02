"""R190 rulings for actual Miracle growth and the permanent Black Gale lock."""

from pathlib import Path

from hero_audit_white_horn_common import WhiteHornCommonAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class WhiteHornAnsweredAudit(WhiteHornCommonAudit):
    def black_gale_keeps_attack_through_real_miracle_and_drill(self):
        actor, north, east = (create_hero(code, side) for code, side in (
            ('excel_r190', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 4, 5), (north, 4, 3), (east, 7, 5)], (actor, north, east))
        actor.base_stats.attack, actor.current_mana = 4, 0
        north.current_hp = north.max_health = 3
        east.current_hp = east.max_health = 4
        for target in (north, east):
            target.base_stats.defense, target.current_mana = 4, 0
        east.base_stats.attack, east.shields = 2, 1
        black = self.skill(actor, 'black_gale', direction=dict(dx=0, dy=-1))
        miracle = self.skill(actor, 'white_miracle', cells=self.area((6, 7, 8, 9), (4, 5, 6, 7)))
        drill = self.skill(actor, 'fatal_horn_drill', direction=dict(dx=1, dy=0))
        self.assertEqual(board.build_queued_action(black).target_unit_ids, [north.unit_id])
        self.play(board, black)
        black_after = actor.stat('attack'), north.current_hp
        self.assertEqual(black_after, (4, 2.5))
        self.assertEqual(board.build_queued_action(miracle).target_unit_ids, [east.unit_id])
        self.play(board, miracle)
        miracle_after = actor.stat('attack'), east.stat('attack'), east.current_hp, east.total_shields()
        self.advance(board, actor)
        self.play(board, drill)
        drill_after = actor.stat('attack'), east.stat('attack'), east.current_hp
        atomic_json(Path('outcome.json'), dict(black=black, miracle=miracle, drill=drill,
                    black_after=black_after, miracle_after=miracle_after, drill_after=drill_after))
        self.assertEqual(miracle_after, (4, 2, 2, 0))
        self.assertEqual(drill_after, (4, 2, 1.5))

    def black_gale_locks_the_current_stat_even_as_real_allied_buffs_arrive_and_expire(self):
        observations = {}
        for before_black in (True, False):
            with self.subTest(before_black=before_black):
                actor, donor, north, east = (create_hero(code, side) for code, side in (
                    ('excel_r190', 1), ('excel_r193', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
                order = (donor, actor, north, east) if before_black else (actor, donor, north, east)
                board = self.make_board([(actor, 4, 5), (donor, 3, 5), (north, 4, 3), (east, 7, 5)], order)
                actor.base_stats.attack, actor.current_mana = 4, 0
                donor.max_health = donor.current_hp = 8
                for target in (north, east):
                    target.current_hp = target.max_health = 4
                    target.base_stats.defense, target.current_mana, target.shields = 4, 0, 0
                cap = actor.max_mana()
                black = self.skill(actor, 'black_gale', direction=dict(dx=0, dy=-1))
                support = self.skill(donor, 'gladiator_soul')
                drill = self.skill(actor, 'fatal_horn_drill', direction=dict(dx=1, dy=0))
                if not before_black:
                    self.play(board, black)
                    self.advance(board, donor)
                self.assertIn(actor.unit_id, board.build_queued_action(support).target_unit_ids)
                self.play(board, support)
                supported = actor.stat('attack'), actor.max_mana()
                if before_black:
                    self.advance(board, actor)
                    self.play(board, black)
                else:
                    self.advance(board, actor)
                for _ in range(3):
                    self.advance(board, actor)
                expired = actor.stat('attack'), actor.max_mana()
                self.play(board, drill)
                after_drill = actor.stat('attack'), east.current_hp
                observations[str(before_black)] = dict(support=support, supported=supported,
                        expired=expired, after_drill=after_drill, north_hp=north.current_hp)
                atomic_json(Path('outcome.json'), observations)
                expected = 5 if before_black else 4
                self.assertEqual(supported, (expected, cap + 1))
                self.assertEqual(expired, (expected, cap))
                self.assertEqual(after_drill, (expected, 3 if before_black else 3.5))

    def standard_takes_the_drill_when_a_real_lock_removes_its_attack_cost(self):
        actor, north, east = (create_hero(code, side) for code, side in (
            ('excel_r190', 1), ('elite_soldier', 2), ('bard', 2)))
        board = self.make_board([(actor, 4, 4), (north, 4, 2), (east, 8, 4)], (actor, north, east))
        actor.base_stats.attack, actor.current_mana, actor.cannot_move = 5, 0, True
        actor.get_skill('white_miracle').sync_turn_scope(board)
        actor.get_skill('white_miracle').uses_this_turn = 1
        actor.get_skill('silver_gale').uses_this_battle = 1
        north.current_hp, north.base_stats.defense, north.current_mana = 0.25, 0, 0
        east.max_health = east.current_hp = 4
        east.base_stats.defense, east.current_mana, east.shields = 8, 0, 0
        black = self.skill(actor, 'black_gale', direction=dict(dx=0, dy=-1))
        self.play(board, black)
        self.assertNotIn(north.unit_id, board.units)
        self.assertEqual((actor.stat('attack'), east.current_hp), (5, 4))
        self.assertTrue(actor.has_status('黑色狂风锁攻'))
        board.add_unit(create_hero('elite_soldier', 2), east.position.offset(7, 11))
        actor.current_hp = 0.25
        self.save_board(board, actor, '30单位，真正黑风后已锁5攻。东侧8守敌只可由角钻略伤，且能为本体回复0.25血。')
        drill = self.skill(actor, 'fatal_horn_drill', direction=dict(dx=1, dy=0))

        dry = self.restore()
        unlocked = dry.get_unit(actor.unit_id)
        unlocked.remove_status(unlocked.get_status('黑色狂风锁攻'), dry)
        weak_choice, _, _ = self.choose(dry, unlocked)
        self.assertIn((weak_choice or {}).get('type'), (None, 'end_turn', 'pass_unit'))
        self.play(board, drill)
        self.assertEqual((actor.stat('attack'), east.current_hp, actor.current_hp), (5, 3.9375, 0.5))

        standard = self.restore()
        owner = standard.get_unit(actor.unit_id)
        chosen, _, count = self.choose(standard, owner)
        observed = dict(control=weak_choice, standard=chosen, manual=drill, candidates=count)
        atomic_json(Path('outcome.json'), observed)
        self.assertEqual(chosen, drill)
        self.play(standard, chosen)
        observed.update(attack=owner.stat('attack'), enemy_hp=standard.get_unit(east.unit_id).current_hp,
                        owner_hp=owner.current_hp)
        atomic_json(Path('outcome.json'), observed)
        self.assertEqual((observed['attack'], observed['enemy_hp'], observed['owner_hp']), (5, 3.9375, 0.5))
