"""Yinglong's formal Rage opportunity and Scale Noise settlement."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class YinglongSpecialAudit(GreatGodChoices):
    rage = 'yinglong_rage'
    noise = 'yinglong_scale_noise'

    @staticmethod
    def skill(unit, code, **targets):
        return dict(type='skill', unit_id=unit.unit_id, skill_code=code, **targets)

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def rage_prevents_lethal_attack(self):
        dragon, fighter = create_hero('excel_r161', 1), create_hero('excel_r158', 2)
        battle = self.make_board([(dragon, 4, 5), (fighter, 8, 5)], (dragon, fighter))
        dragon.current_hp, dragon.current_mana = 0.75, 0
        fighter.base_stats.attack, fighter.base_stats.attack_range = 4, 4
        fighter.physical_immunity = fighter.magic_immunity = True
        assigned = {unit.position for unit in battle.all_units()}
        assigned.add(core.Position(4, 4))
        battle.blocked_cells = {(x, y) for x in range(battle.width) for y in range(battle.height)
                                if core.Position(x, y) not in assigned}
        self.assertEqual(set(dragon.skill_map()), {'shensu', 'split', 'remote_dragon_breath',
                         self.rage, 'knockback', self.noise})
        self.save_board(battle, dragon, '低血应龙无法击破双免敌将，敌将下轮有真实致命普攻，当前开局可以暴怒')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        toggle = self.skill(dragon, self.rage)
        incoming = dict(type='attack', unit_id=fighter.unit_id, target_unit_id=dragon.unit_id)

        def apply(board, action):
            source = board.get_unit(dragon.unit_id)
            skill = source.get_skill(self.rage)
            self.assertEqual((source.stat('attack'), source.stat('defense')), (3, 3))
            self.play(board, action)
            self.assertEqual((source.stat('attack'), source.stat('defense'), source.physical_immunity,
                              source.current_mana, skill.uses_this_turn), (4, 2, True, 0, 1))
            with self.assertRaises(core.ActionError):
                board.perform_action(toggle)
            self.advance(board, board.get_unit(fighter.unit_id))
            self.play(board, incoming)
            self.assertEqual((source.alive, source.current_hp, source.physical_immunity), (True, 0.75, True))
            self.advance(board, source)
            self.assertTrue(source.physical_immunity)
            self.play(board, toggle)
            self.assertEqual((source.stat('attack'), source.stat('defense'), source.physical_immunity,
                              skill.uses_this_turn), (3, 3, False, 1))
            return dict(hp=source.current_hp, lifetime_uses=skill.uses_this_battle)

        manual = apply(battle, toggle)
        skipped = CatChoiceAudit.restore(raw)
        self.advance(skipped, skipped.get_unit(fighter.unit_id))
        self.play(skipped, incoming)
        self.assertNotIn(dragon.unit_id, skipped.units)
        moved = CatChoiceAudit.restore(raw)
        self.play(moved, dict(type='move', unit_id=dragon.unit_id, x=4, y=4))
        with self.assertRaises(core.ActionError):
            moved.perform_action(toggle)
        self.assertFalse(moved.get_unit(dragon.unit_id).physical_immunity)
        standard = CatChoiceAudit.restore(raw)
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(manual=toggle, manual_result=manual, standard_choice=chosen, skipped_survives=False)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('skill_code'), self.rage)
        record['standard_result'] = apply(standard, chosen)
        self.assertEqual(record['standard_result'], manual)
        atomic_json(Path('outcome.json'), record)

    def scale_noise_choice_and_cooldown(self):
        dragon = create_hero('excel_r161', 1)
        enemies = [create_hero('elite_soldier', 2) for _ in range(5)]
        first, second, third, shielded, outside = enemies
        ally = create_hero('elite_soldier', 1)
        placements = list(zip(enemies, ((3, 3), (7, 3), (7, 7), (3, 7), (8, 5))))
        pieces = [(dragon, 4, 4), (ally, 4, 5), *((unit, *cell) for unit, cell in placements)]
        battle = self.make_board(pieces, (dragon, outside, ally))
        dragon.current_mana = 0
        for target in (first, second, third):
            target.base_stats.defense = 2
            target.current_hp = 0.5
            target.magic_immunity = True
        ally.max_health = ally.current_hp = 7
        ally.base_stats.defense = 3
        shielded.shields = 1
        outside.physical_immunity = True
        outside_hp = outside.current_hp
        self.play(battle, dict(type='move', unit_id=dragon.unit_id, x=5, y=5))
        self.play(battle, dict(type='attack', unit_id=dragon.unit_id,
                               cells=[dict(x=6, y=5), dict(x=5, y=4)]))
        control = self.skill(dragon, self.noise)

        def apply(board, action):
            source = board.get_unit(dragon.unit_id)
            gun = source.get_skill(self.noise)
            recipient_ids = {unit.unit_id for unit in [first, second, third, shielded, ally]}
            queued = board.build_queued_action(action)
            self.assertEqual(set(queued.target_unit_ids), recipient_ids)
            self.assertTrue(queued.payload['ignore_magic_immunity'])
            self.assertEqual(len(queued.target_cells), 25)
            self.play(board, action)
            self.assertTrue(all(unit.unit_id not in board.units for unit in (first, second, third)))
            self.assertEqual(board.get_unit(ally.unit_id).current_hp, 6.5)
            self.assertEqual((board.get_unit(shielded.unit_id).current_hp,
                              board.get_unit(shielded.unit_id).total_shields()), (shielded.max_health, 0))
            self.assertEqual(board.get_unit(outside.unit_id).current_hp, outside_hp)
            self.assertEqual((source.targeting_range(), source.stat('defense'), source.current_mana), (5, 2, 0))
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            self.advance(board, source)
            self.assertEqual((source.targeting_range(), source.stat('defense')), (5, 2))
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            self.advance(board, source)
            self.assertEqual((source.targeting_range(), source.stat('defense')), (4, 3))
            self.play(board, control)
            self.assertEqual((gun.uses_this_battle, source.targeting_range(), source.stat('defense')), (2, 5, 2))
            return dict(defeated=sorted(unit.unit_id for unit in (first, second, third)),
                        friend_initial_after=6.5, shield_layers=0, source_casts=gun.uses_this_battle)

        self.compare(battle, dragon, '应龙实移实攻后，三个残血魔免敌军与一盾敌集中在5×5，范围内另有一名友军',
                     control, apply)

    def scale_noise_keeps_declared_recipients_and_defense_floor(self):
        dragon = create_hero('excel_r161', 1)
        leaves, enters = (create_hero('excel_r156', 2) for _ in range(2))
        stays = create_hero('elite_soldier', 2)
        battle = core.Battle(width=12, height=12)
        placements = [(dragon, 5, 5), (leaves, 7, 3), (enters, 8, 7), (stays, 5, 4)]
        for unit, x, y in placements:
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit, _, _ in placements])
        battle.start_battle()
        dragon.base_stats.defense = 1
        for enemy in (leaves, enters, stays):
            enemy.base_stats.defense = 2
            enemy.max_health = enemy.current_hp = 12
        action = self.skill(dragon, self.noise)
        battle.perform_action(action)
        self.assertIsNotNone(battle.pending_chain)
        declared = set(battle.pending_chain.queued_action.target_unit_ids)
        self.assertEqual(declared - {dragon.unit_id}, {leaves.unit_id, stays.unit_id})
        destinations = {leaves.unit_id: core.Position(8, 3), enters.unit_id: core.Position(7, 7)}
        reacted = set()
        while battle.pending_chain is not None:
            uid = battle.pending_chain.current_unit_id()
            if uid in destinations and uid not in reacted:
                battle.perform_action(dict(type='chain_react', unit_id=uid, action_code='hisoka_reactive_move',
                                           **destinations[uid].to_dict()))
                reacted.add(uid)
            else:
                battle.perform_action({'type': 'chain_skip'})
        self.settle(battle)
        self.assertEqual(reacted, set(destinations))
        self.assertEqual((leaves.position, enters.position), (destinations[leaves.unit_id], destinations[enters.unit_id]))
        record = dict(declared=sorted(declared), reacted=sorted(reacted), left_hp=leaves.current_hp,
                      stayed_hp=stays.current_hp, entered_hp=enters.current_hp,
                      defense=dragon.stat('defense'), caster_range=dragon.targeting_range())
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((leaves.current_hp, stays.current_hp, dragon.targeting_range()), (12, 11, 5))
        with self.subTest('声明不包括自身'):
            self.assertNotIn(dragon.unit_id, declared)
        with self.subTest('新入原区域者保血'):
            self.assertEqual(enters.current_hp, 12)
        with self.subTest('自身守不低于1'):
            self.assertEqual(dragon.stat('defense'), 1)
