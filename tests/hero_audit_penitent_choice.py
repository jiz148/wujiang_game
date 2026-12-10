"""R380: same-board manual and full standard AI decisions for Declaration and Moon."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


DECLARATION = 'god_declaration'
MOON = 'moon_dark_side'
ATTACK_DOWN = '神的宣言·攻-2'


class PenitentChoiceAudit(MirrorCommonAudit):
    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def walks(actor, x, y):
        return dict(type='move', unit_id=actor.unit_id, x=x, y=y)

    def declaration(self, actor, race, stat, direction):
        return self.skill(actor, DECLARATION, option_code=f'{race}|{stat}|{direction}')

    def moon(self, actor, target, race):
        return self.skill(actor, MOON, target_unit_id=target.unit_id, option_code=race)

    def standard_choice(self, board):
        self.assertEqual(len(board.all_units()), 30)
        wall, cpu = perf_counter(), process_time()
        chosen, owner = ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')
        timing = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        return chosen, None if owner is None else owner.unit_id, timing

    def run_forks(self, board, actor, label, manual, replay, *, setup=None):
        self.save_board(board, actor, label, seed=self.audit_spec['seed'], **(setup or {}))
        record = dict(requested_units=30, actual_units=len(board.all_units()), seed=self.audit_spec['seed'],
                      manual=manual, manual_result=replay(board, manual))
        restored = self.restore()
        choice, chosen_owner, elapsed = self.standard_choice(restored)
        record.update(standard_choice=choice, standard_owner=chosen_owner, tactical_choice_wall_cpu_ms=elapsed)
        atomic_json(Path('outcome.json'), record)
        record['standard_result'] = replay(restored, choice)
        atomic_json(Path('outcome.json'), record)
        return record

    def declaration_chooses_orc_attack_down_with_real_enemy_defenses(self):
        actor = create_hero('excel_r380', 1)
        orcs = [create_hero('excel_r043', 2) for _ in range(5)]
        positions = [(8, 4), (9, 4), (10, 4), (11, 4), (12, 4)]
        battle = self.make_board([(actor, 4, 4), *((unit, *point) for unit, point in zip(orcs, positions))],
                                 (actor, *orcs))
        guard, shielded, immune, weakest, strong = orcs
        for unit in orcs:
            self.assertEqual(unit.race, '兽人')
            unit.base_stats.attack = 5
            unit.base_stats.defense = unit.base_stats.speed = 2
            unit.current_mana = 0
        guard.current_mana = 2
        weakest.base_stats.attack = 2
        shielded.shields = 1
        immune.magic_immunity = True
        actor.current_mana = 0
        manual = self.declaration(actor, '兽人', 'attack', 'minus')

        def replay(world, action):
            source = world.get_unit(actor.unit_id)
            targets = [world.get_unit(unit.unit_id) for unit in orcs]
            self.assertEqual(action.get('skill_code'), DECLARATION)
            self.assertEqual(action.get('option_code'), manual['option_code'])
            hp = [unit.current_hp for unit in targets]
            world.perform_action(action)
            chain = world.pending_chain
            self.assertIsNotNone(chain)
            self.assertCountEqual(chain.queued_action.target_unit_ids, [unit.unit_id for unit in targets])
            self.assertEqual(chain.current_unit_id(), guard.unit_id)
            self.assertIn('protection', {entry.action_code for entry in chain.options_by_unit[guard.unit_id]})
            protection = dict(type='chain_react', unit_id=guard.unit_id, action_code='protection')
            self.play(world, protection)
            effective = [unit.stat('attack') for unit in targets]
            applied = [unit.has_status(ATTACK_DOWN) for unit in targets]
            shields = [unit.total_shields() for unit in targets[:3]]
            self.assertEqual((effective, applied, shields), ([5, 5, 5, 1, 3], [False, False, False, True, True], [1, 0, 0]))
            self.assertEqual([unit.current_hp for unit in targets], hp)
            self.assertEqual((source.current_mana, source.get_skill(DECLARATION).uses_this_turn), (0, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(action)
            self.advance(world, targets[0])
            self.assertEqual([unit.has_status(ATTACK_DOWN) for unit in targets[-2:]], [True, True])
            self.advance(world, targets[-2])
            expiry_at_first_recipient_start = not targets[-2].has_status(ATTACK_DOWN)
            self.assertTrue(expiry_at_first_recipient_start)
            self.assertEqual(targets[-2].stat('attack'), 2)
            self.advance(world, source)
            self.assertTrue(source.get_skill(DECLARATION).can_use(world, source, action)[0])
            self.play(world, action)
            self.assertEqual((targets[-2].stat('attack'), source.get_skill(DECLARATION).uses_this_battle), (1, 2))
            return dict(protection=protection, affected=applied, attack=effective, shields=shields,
                        expiry_at_first_recipient_start=expiry_at_first_recipient_start, next_cast_legal=True)

        record = self.run_forks(battle, actor, '远处五名兽人，神宣有净收益；保护、原盾、魔免与降至1对照',
                                manual, replay, setup={'target_ids': [unit.unit_id for unit in orcs]})
        self.assertEqual(record['manual_result'], record['standard_result'])

    def declaration_holds_when_only_race_gives_equal_ally_and_enemy_value(self):
        actor, outsider = create_hero('excel_r380', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 4, 4), (outsider, 9, 4)], (actor, outsider))
        self.play(battle, self.walks(actor, 5, 4))
        for unit in battle.all_units():
            self.assertEqual(unit.race, '人类')
            for attribute in ('attack', 'defense', 'speed', 'attack_range'):
                setattr(unit.base_stats, attribute, 3)
            unit.current_mana = 0
        manual = self.declaration(actor, '人类', 'attack', 'plus')
        skill = actor.get_skill(DECLARATION)
        self.assertTrue(skill.can_use(battle, actor, manual)[0])
        scores = [skill.ai_payload_value(battle, actor, {'option_code': option['code']})
                  for option in skill.options(battle)]
        self.assertEqual(scores, [-12.0] * 8)

        def replay(world, action):
            source = world.get_unit(actor.unit_id)
            self.play(world, action)
            changed = {side: sum(unit.stat('attack') == 5 for unit in world.player_units(side))
                       for side in (1, 2)}
            uses = source.get_skill(DECLARATION).uses_this_battle
            if action['type'] == 'skill':
                self.assertEqual((changed, uses), ({1: 15, 2: 15}, 1))
            else:
                self.assertEqual((action['type'], changed, uses), ('end_turn', {1: 0, 2: 0}, 0))
            return dict(changed=changed, skill_uses=uses, all_option_scores=scores)

        record = self.run_forks(battle, actor, '30人同种族同面板，神宣八项对双方收益抵消，移动已实际用完',
                                manual, replay)
        self.assertEqual(record['standard_choice']['type'], 'end_turn')

    def moon_opportunity(self, *, hold):
        actor = create_hero('excel_r380', 1)
        target, immune = create_hero('bard', 2), create_hero('bard', 2)
        orcs = [create_hero('excel_r043', 2) for _ in range(3)]
        far_pieces = [(unit, x, 4) for unit, x in zip(orcs, (10, 11, 12))]
        board = self.make_board([(actor, 3, 4), (target, 7, 4), (immune, 4, 7), *far_pieces],
                                (actor, target, immune, *orcs))
        for unit in (target, immune, *orcs):
            unit.max_health = unit.current_hp = 6
            unit.current_mana = 0
            unit.base_stats.attack = 3
        target.shields = 1
        target.magic_immunity = hold
        immune.magic_immunity = immune.physical_immunity = True
        self.play(board, self.walks(actor, 4, 4))
        self.play(board, self.attack(actor, immune))
        self.play(board, self.declaration(actor, '兽人', 'defense', 'minus'))
        drain = actor.get_skill('drain_mana')
        drain.sync_turn_scope(board)
        drain.uses_this_turn = 1
        self.assertEqual((actor.normal_move_actions_used, actor.attacks_used,
                          actor.get_skill(DECLARATION).uses_this_turn), (1, 1, 1))
        self.assertFalse(immune.has_status('忏悔待决'))
        self.assertTrue(all(unit.race == '兽人' for unit in orcs))
        return board, actor, target

    def moon_chooses_piercing_rewrite_and_real_followup_declaration(self):
        battle, actor, target = self.moon_opportunity(hold=False)
        manual = self.moon(actor, target, '兽人')

        def replay(world, action):
            source, victim = (world.get_unit(unit.unit_id) for unit in (actor, target))
            self.assertEqual((action.get('skill_code'), action.get('target_unit_id'), action.get('option_code')),
                             (MOON, victim.unit_id, '兽人'))
            skill = source.get_skill(MOON)
            queued = world.build_queued_action(action)
            self.assertEqual(queued.target_unit_ids, [victim.unit_id])
            self.assertTrue(queued.payload['ignore_shield'])
            health, mana = victim.current_hp, source.current_mana
            self.play(world, action)
            self.assertEqual((victim.race, victim.total_shields(), victim.current_hp), ('兽人', 0, health))
            self.assertFalse(victim.has_status('神的宣言·守-2'))
            self.assertTrue(any(unit.has_status('神的宣言·守-2') for unit in world.player_units(2)))
            self.assertEqual((skill.uses_this_battle, source.current_mana), (1, mana))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.moon(source, victim, '人类'))
            self.advance(world, source)
            with self.assertRaises(core.ActionError):
                world.perform_action(self.moon(source, victim, '人类'))
            follow = self.declaration(source, '兽人', 'attack', 'minus')
            declared = world.build_queued_action(follow)
            self.assertIn(victim.unit_id, declared.target_unit_ids)
            self.play(world, follow)
            self.assertEqual((victim.race, victim.stat('attack'), victim.has_status(ATTACK_DOWN)), ('兽人', 1, True))
            self.assertFalse(source.has_status(ATTACK_DOWN))
            return dict(race=victim.race, hp=victim.current_hp, shards=victim.total_shields(), uses=skill.uses_this_battle,
                        next_action=follow, next_declared=declared.target_unit_ids, attack_after=victim.stat('attack'))

        record = self.run_forks(battle, actor, '行动与神宣已用，破盾转种族让下一次兽人攻-2确实覆盖额外敌将',
                                manual, replay, setup={'preferred_target': target.unit_id})
        self.assertEqual(record['manual_result'], record['standard_result'])

    def moon_holds_when_hostiles_are_immune_and_self_rewrite_would_backfire(self):
        battle, actor, target = self.moon_opportunity(hold=True)
        manual = self.moon(actor, actor, '兽人')
        self.assertTrue(actor.get_skill(MOON).can_use(battle, actor, manual)[0])

        def replay(world, action):
            source, defended = (world.get_unit(unit.unit_id) for unit in (actor, target))
            converted = action['type'] == 'skill'
            self.play(world, action)
            self.assertEqual(defended.race, '人类')
            uses = source.get_skill(MOON).uses_this_battle
            if converted:
                self.assertEqual((source.race, uses, defended.total_shields()), ('兽人', 1, 1))
            else:
                self.assertEqual((action['type'], source.race, uses), ('end_turn', '人类', 0))
            self.advance(world, source)
            follow = self.declaration(source, '兽人', 'attack', 'minus')
            declared = world.build_queued_action(follow)
            self.assertEqual(source.unit_id in declared.target_unit_ids, converted)
            self.play(world, follow)
            self.assertEqual((source.stat('attack'), source.has_status(ATTACK_DOWN)), (1, True) if converted else (3, False))
            return dict(race=source.race, uses=uses, defended=defended.race, next_action=follow,
                        next_declared=declared.target_unit_ids, attack_after=source.stat('attack'))

        record = self.run_forks(battle, actor, '可改种族的近敌魔免；唯一可落地改种族会使下次敌群降攻波及自身',
                                manual, replay)
        self.assertEqual(record['standard_choice']['type'], 'end_turn')
