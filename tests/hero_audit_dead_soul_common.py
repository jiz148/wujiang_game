"""Directed 30-unit checks for Dead Soul Echo's shared actions and Sword synergy."""

import gzip
from pathlib import Path
from types import SimpleNamespace

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class DeadSoulCommon(GoldHornAudit):
    compare = GreatGodChoices.compare

    def active_board(self, origin, placements):
        actor = create_hero('excel_r160', 1)
        board = self.make_board([(actor, *origin), *placements], (actor, *(unit for unit, _, _ in placements)))
        axe = actor.get_skill('spirit_axe')
        axe.sync_turn_scope(board)
        axe.uses_this_turn = 1
        return board, actor

    @staticmethod
    def spent(board, actor, *, machine_gun=False):
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        codes = ('forbidden_magus_sin', 'machine_gun') if machine_gun else ('forbidden_magus_sin',)
        for code in codes:
            skill = actor.get_skill(code)
            skill.sync_turn_scope(board)
            skill.uses_this_turn = 1

    @staticmethod
    def skill(actor, code, **selection):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code, **selection)

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def restore_board():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    @staticmethod
    def corridors(board, cells):
        occupied = {cell for unit in board.all_units() for cell in board.unit_cells(unit)}
        board.blocked_cells.update((x, y) for x in range(board.width) for y in range(board.height)
                                   if core.Position(x, y) not in cells and core.Position(x, y) not in occupied)

    def haste_free_choice(self):
        enemy = create_hero('bard', 2)
        battle, actor = self.active_board((3, 5), [(enemy, 10, 3)])
        actor.current_mana, enemy.current_hp = 1, 0.125
        self.corridors(battle, {core.Position(3, y) for y in (3, 4, 5)} |
                       {core.Position(x, 3) for x in range(4, 11)})
        origin, landing = actor.position, core.Position(8, 3)
        distance = actor.normal_move_distance()
        self.assertEqual((distance, actor.targeting_range()), (4, 2))
        self.assertFalse(actor.get_skill('fly_leap').preview(battle, actor)['cells'])
        control = self.skill(actor, 'shensu')
        walk = dict(type='move', unit_id=actor.unit_id, **landing.to_dict())
        with self.assertRaises(core.ActionError):
            battle.perform_action(walk)

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            skill = source.get_skill('shensu')
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.position, source.current_mana, source.normal_move_actions_used,
                              source.normal_move_distance(), skill.uses_this_turn), (origin, 0, 0, distance + 3, 1))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            board.perform_action(walk)
            self.settle(board)
            self.assertEqual((source.position, source.normal_move_distance(), source.normal_move_actions_used),
                             (landing, distance, 1))
            self.assertFalse(source.has_status('神速'))
            board.perform_action(self.attack(source, board.get_unit(enemy.unit_id)))
            self.settle(board)
            self.assertNotIn(enemy.unit_id, board.units)
            return dict(landing=landing.to_dict(), defeated=enemy.unit_id)

        self.compare(battle, actor, '曲折窄道无合法飞跃，神速使下一普移足够进入普攻范围', control, play)
        unused = self.restore_board()
        unused.perform_action(control)
        self.settle(unused)
        self.assertTrue(unused.get_unit(actor.unit_id).has_status('神速'))
        unused.perform_action({'type': 'end_turn'})
        self.settle(unused)
        self.assertFalse(unused.get_unit(actor.unit_id).has_status('神速'))

    def fly_leap_free_choice(self):
        ally, victim = create_hero('elite_soldier', 1), create_hero('bard', 2)
        battle, actor = self.active_board((4, 5), [(ally, 5, 5), (victim, 9, 5)])
        actor.current_mana, victim.current_hp = 1, 0.125
        self.corridors(battle, {core.Position(x, 5) for x in range(4, 14)})
        landing = core.Position(7, 5)
        control = self.skill(actor, 'fly_leap', **landing.to_dict())
        self.assertNotIn(landing, battle.reachable_positions(actor, max_distance=actor.normal_move_distance(),
                                                              use_movement_cost=True))
        for x, y in ((6, 5), (8, 5), (7, 6)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(control | dict(x=x, y=y))
        self.assertEqual((actor.current_mana, actor.position), (1, core.Position(4, 5)))

        def play(board, action):
            source, friend = board.get_unit(actor.unit_id), board.get_unit(ally.unit_id)
            skill = source.get_skill('fly_leap')
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.position, source.current_mana, source.normal_move_actions_used,
                              skill.uses_this_turn), (landing, 0, 0, 1))
            self.assertEqual(friend.position, core.Position(5, 5))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                board.perform_action(control | dict(x=10))
            self.assertEqual(source.current_mana, 1)
            board.perform_action(self.attack(source, board.get_unit(victim.unit_id)))
            self.settle(board)
            self.assertNotIn(victim.unit_id, board.units)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            board.perform_action(control | dict(x=10))
            self.settle(board)
            self.assertEqual((source.position, source.current_mana, skill.uses_this_turn), (core.Position(10, 5), 0, 1))
            return dict(landing=landing.to_dict(), defeated=victim.unit_id, next_landing=source.position.to_dict())

        self.compare(battle, actor, '友军堵窄道，直飞三格越过友军而抵达致命普攻位', control, play)

    def drain_mana_free_choice(self):
        charged, empty, out = (create_hero('bard', 2) for _ in range(3))
        battle, actor = self.active_board((5, 5), [(charged, 7, 5), (empty, 5, 6), (out, 7, 6)])
        self.spent(battle, actor, machine_gun=True)
        actor.current_mana, charged.current_mana, empty.current_mana, out.current_mana = 0, 3, 0, 3
        control = self.skill(actor, 'drain_mana', target_unit_id=charged.unit_id)
        with self.assertRaises(core.ActionError):
            battle.perform_action(control | dict(target_unit_id=out.unit_id))
        self.assertEqual((actor.current_mana, out.current_mana), (0, 3))
        original_hp = charged.current_hp

        def play(board, action):
            source, target, decoy = (board.get_unit(unit.unit_id) for unit in (actor, charged, empty))
            self.assertEqual(action['target_unit_id'], target.unit_id)
            skill = source.get_skill('drain_mana')
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.current_mana, target.current_mana, target.current_hp, decoy.current_mana,
                              skill.uses_this_turn), (1, 2, original_hp, 0, 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            source.current_mana = source.max_mana() - 0.25
            target.current_mana = 0.5
            board.perform_action(control)
            self.settle(board)
            self.assertEqual((source.current_mana, target.current_mana, target.current_hp, skill.uses_this_turn),
                             (source.max_mana(), 0, original_hp, 1))
            return dict(target=target.unit_id, target_hp=target.current_hp, capped_mana=source.current_mana)

        self.compare(battle, actor, '已用机枪普攻普移及禁忌，当前零魔，范内直线有有魔与零魔对照', control, play)
        shielded = self.restore_board()
        source, target = shielded.get_unit(actor.unit_id), shielded.get_unit(charged.unit_id)
        target.shields = 1
        shielded.perform_action(control)
        self.settle(shielded)
        self.assertEqual((source.current_mana, target.current_mana, target.total_shields()), (0, 3, 0))

    def protection_free_choice(self):
        actor, ally, first, second = (create_hero(code, side) for code, side in
                                     (('excel_r160', 1), ('elite_soldier', 1), ('excel_r102', 2), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (ally, 6, 5), (first, 4, 5), (second, 5, 4)],
                                 (first, second, actor, ally))
        actor.current_hp, actor.current_mana = 0.25, 2
        ally.current_hp = ally.max_health = 8
        first.base_stats.attack = second.base_stats.attack = 10
        battle.perform_action(self.skill(first, 'pierce', cells=[dict(x=5, y=5), dict(x=6, y=5)]))
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != actor.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.save_board(battle, actor, '敌穿刺同时威胁死灭与友军，标准AI可花一魔保命；下一敌将普攻复测额度')
        skipped = self.restore_board()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)
        control = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection', target_unit_id=actor.unit_id)

        def play(board, action):
            source, friend = board.get_unit(actor.unit_id), board.get_unit(ally.unit_id)
            skill = source.get_skill('protection')
            self.assertEqual(skill.chain_speed, 2)
            queued = board.pending_chain.queued_action
            with self.assertRaises(core.ActionError):
                board.perform_action(control | dict(target_unit_ids=[actor.unit_id, ally.unit_id]))
            self.assertEqual((source.current_mana, source.total_shields()), (2, 0))
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((source.current_hp, source.current_mana, source.protection_shields,
                              skill.uses_this_turn), (0.25, 1, 1, 1))
            self.assertLess(friend.current_hp, 8)
            self.assertEqual(friend.total_shields(), 0)
            self.assertFalse(skill.can_react_to(board, source, queued)[0])
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertEqual(source.total_shields(), 0)
            self.assertEqual(board.current_turn_unit().unit_id, second.unit_id)
            board.perform_action(self.attack(board.get_unit(second.unit_id), source))
            self.assertEqual(board.pending_chain.current_unit_id(), source.unit_id)
            board.perform_action(control)
            self.settle(board)
            self.assertEqual((source.current_hp, source.current_mana, source.protection_shields), (0.25, 0, 1))
            return dict(hp=source.current_hp, mana=source.current_mana, friend_hp=friend.current_hp)

        record = dict(manual=control, manual_result=play(battle, control), skipped_survives=False)
        standard = self.restore_board()
        source = standard.get_unit(actor.unit_id)
        chosen = ai.choose_chain_reaction(standard, source, standard.reaction_snapshot_for(source)['actions'], 'standard')
        record['standard_choice'] = chosen
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((chosen or {}).get('action_code'), 'protection')
        record['standard_result'] = play(standard, chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(record['manual_result'], record['standard_result'])

    def machine_gun_free_choice(self):
        first, second, third, outside = (create_hero('bard', 2) for _ in range(4))
        ally = create_hero('elite_soldier', 1)
        battle, actor = self.active_board((1, 5), [(first, 2, 5), (second, 3, 5), (third, 4, 5),
                                                  (outside, 5, 5), (ally, 0, 5)])
        self.spent(battle, actor)
        actor.current_mana = 0
        for victim in (first, second, third):
            victim.current_hp = 0.125
        ally.current_hp = ally.max_health = 12
        outside_hp = outside.current_hp
        control = self.skill(actor, 'machine_gun', cells=[dict(x=x, y=5) for x in (2, 3, 4)])
        clipped = self.skill(actor, 'machine_gun', cells=[dict(x=0, y=5)])
        with self.assertRaises(core.ActionError):
            battle.perform_action(control | dict(cells=control['cells'][:2]))

        def play(board, action):
            source, friend, bystander = (board.get_unit(unit.unit_id) for unit in (actor, ally, outside))
            skill = source.get_skill('machine_gun')
            board.perform_action(action)
            self.settle(board)
            defeated = [enemy.unit_id for enemy in (first, second, third)]
            self.assertTrue(all(unit_id not in board.units for unit_id in defeated))
            self.assertEqual((source.current_mana, skill.uses_this_turn, friend.current_hp, bystander.current_hp),
                             (0, 1, 12, outside_hp))
            with self.assertRaises(core.ActionError):
                board.perform_action(clipped)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            mana = source.current_mana
            damage = board.damage_rule.calculate_damage(source.stat('attack'), friend.stat('defense'))
            board.perform_action(clipped)
            self.settle(board)
            self.assertEqual((source.current_mana, skill.uses_this_turn, friend.current_hp), (mana, 1, 12 - damage))
            return dict(defeated=defeated, edge_friend_hp=friend.current_hp, unaffected_enemy_hp=bystander.current_hp)

        self.compare(battle, actor, '零魔可机枪扫过三名残血，格外第四名不受伤，反向边界合法截短并伤友军', control, play)

    @staticmethod
    def sword_tier(swords):
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'race', 'attribute')} for unit in swords}
        roster = [SimpleNamespace(code=unit.hero_code) for unit in swords]
        return next(entry for entry in synergy_counts(roster, tags)
                    if (entry['category'], entry['name']) == ('role', '剑士'))

    @staticmethod
    def apply_sword_tier(battle, entry):
        field = SynergyField({1: [entry]})
        battle.add_field_effect(field)
        field.apply_initial(battle)

    def sword_synergy_free_choice(self):
        foes = [create_hero('bard', 2) for _ in range(2)]
        sponsors = [create_hero(code, 1) for code in ('excel_r047', 'excel_r055')]
        battle, actor = self.active_board((5, 5), [(foes[0], 6, 5), (foes[1], 7, 5),
                                                    (sponsors[0], 2, 9), (sponsors[1], 5, 9)])
        tier_one = self.sword_tier([actor, *sponsors])
        self.assertEqual((self.sword_tier([actor, sponsors[0]])['tier'], tier_one['tier']), (0, 1))
        code = 'chess_synergy_pierce'
        original_move_quota = actor.normal_move_actions_per_turn()
        self.assertNotIn(code, actor.skill_map())
        self.apply_sword_tier(battle, tier_one)
        self.assertIn(code, actor.skill_map())
        self.assertNotIn(code, foes[0].skill_map())
        self.assertEqual(actor.normal_move_actions_per_turn(), original_move_quota)
        actor.current_mana = 0
        self.spent(battle, actor, machine_gun=True)
        for victim in foes:
            victim.current_hp = 0.125
        control = self.skill(actor, code, cells=[victim.position.to_dict() for victim in foes])

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            skill = source.get_skill(code)
            board.perform_action(action)
            self.settle(board)
            self.assertTrue(all(foe.unit_id not in board.units for foe in foes))
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, source)
            self.assertTrue(skill.can_use(board, source, control)[0])
            return dict(defeated=[foe.unit_id for foe in foes], mana=source.current_mana)

        self.compare(battle, actor, '三名己方剑士开一级，零魔且机枪已用，可用一次羁绊穿刺双击破', control, play)

    def sword_synergy_second_move(self):
        sponsors = [create_hero(code, 1) for code in ('excel_r021', 'excel_r041', 'excel_r047', 'excel_r055', 'excel_r104')]
        enemy, ally = create_hero('bard', 2), create_hero('elite_soldier', 1)
        additions = [(enemy, 13, 3), (ally, 2, 3), *((unit, 14, 2 + 2 * i) for i, unit in enumerate(sponsors))]
        battle, actor = self.active_board((5, 5), additions)
        swords = [actor, *sponsors]
        tier_two = self.sword_tier(swords)
        self.assertEqual((self.sword_tier(swords[:-1])['tier'], tier_two['tier']), (1, 2))
        original = [unit.normal_move_actions_per_turn() for unit in (actor, ally, enemy)]
        self.apply_sword_tier(battle, tier_two)
        self.assertEqual([unit.normal_move_actions_per_turn() for unit in (actor, ally, enemy)],
                         [original[0] + 1, original[1] + 1, original[2]])
        self.assertIn('chess_synergy_pierce', actor.skill_map())
        for moves, x in enumerate((6, 7), start=1):
            battle.perform_action(dict(type='move', unit_id=actor.unit_id, x=x, y=5))
            self.settle(battle)
            self.assertEqual((actor.position, actor.normal_move_actions_used), (core.Position(x, 5), moves))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=actor.unit_id, x=8, y=5))
        self.assertEqual(actor.position, core.Position(7, 5))
