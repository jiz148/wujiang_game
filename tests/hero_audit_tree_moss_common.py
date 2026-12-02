"""R170 protection, genuine piercing lifesteal and Super Harden."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class TreeMossCommonAudit(MirrorCommonAudit):
    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    def protection_stops_the_lethal_first_attacks_of_two_enemy_turns(self):
        actor, first, second = [create_hero(code, player) for code, player in (
            ('excel_r170', 1), ('bard', 2), ('bard', 2))]
        first.base_attack_actions_per_turn = 2
        battle = self.make_board([(actor, 5, 5), (first, 8, 5), (second, 5, 8)], (first, second, actor))
        actor.current_hp = 0.25
        first.base_stats.attack = second.base_stats.attack = 8
        battle.perform_action(self.attack(first, actor))
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        self.assertEqual((actor.get_skill('protection').chain_speed, actor.stat('defense')), (2, 3))
        self.save_board(battle, actor, '两个敌方武将先后致命普攻，只有正式保护可保住光藓首击')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)
        protect = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection')

        def resolve(board, action):
            owner, enemy, another = [board.get_unit(unit.unit_id) for unit in (actor, first, second)]
            skill = owner.get_skill('protection')
            self.assertEqual(action['action_code'], 'protection')
            self.play(board, action)
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(), skill.uses_this_battle),
                             (0.25, 1, 1, 1))
            self.assertFalse(skill.can_use(board, owner)[0])
            self.play(board, self.attack(enemy, owner))
            self.assertEqual((owner.current_hp, owner.stat('defense'), owner.current_mana, skill.uses_this_battle),
                             (0.25, 3, 1, 1))
            self.play(board, {'type': 'end_turn'})
            self.assertIs(board.current_turn_unit(), another)
            self.assertEqual(owner.total_shields(), 0)
            board.perform_action(self.attack(another, owner))
            self.assertEqual(owner.stat('defense'), 2)
            self.play(board, protect)
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(), skill.uses_this_battle),
                             (0.25, 0, 1, 2))
            return dict(hp=owner.current_hp, mana=owner.current_mana, charges=skill.uses_this_battle)

        manual = resolve(battle, protect)
        standard = self.restore()
        owner = standard.get_unit(actor.unit_id)
        chosen = ai.choose_chain_reaction(standard, owner, standard.reaction_snapshot_for(owner)['actions'], 'standard')
        self.assertIsNotNone(chosen)
        result = resolve(standard, chosen)
        self.assertEqual(result, manual)
        atomic_json(Path('outcome.json'), dict(manual=protect, standard=chosen, result=result))

    def piercing_attack_heals_only_after_actual_life_damage(self):
        actor, victim, immune = [create_hero(code, player) for code, player in (
            ('excel_r170', 1), ('elite_soldier', 2), ('elite_soldier', 2))]
        battle = self.make_board([(actor, 5, 5), (victim, 6, 5), (immune, 5, 6)], (actor, victim))
        actor.current_hp, actor.cannot_move = 0.25, True
        actor.get_skill('world_tree').uses_this_battle = 1
        victim.shields = 1
        victim.current_mana = immune.current_mana = 0
        immune.physical_immunity = True
        self.save_board(battle, actor, '低血光藓可普攻近侧一个有普通盾的敌人或一个物免敌人')
        alternate = self.restore()
        self.play(alternate, self.attack(actor, immune))
        self.assertEqual((alternate.get_unit(immune.unit_id).current_hp, alternate.get_unit(actor.unit_id).current_hp), (1, 0.25))
        manual = self.attack(actor, victim)

        def resolve(board, action):
            owner, target = board.get_unit(actor.unit_id), board.get_unit(victim.unit_id)
            self.assertTrue(board.build_queued_action(action).payload['ignore_shield'])
            self.play(board, action)
            self.assertEqual((target.current_hp, target.total_shields(), owner.current_hp, owner.attacks_used),
                             (0.5, 0, 0.5, 1))
            return dict(target_hp=target.current_hp, target_shields=target.total_shields(), healed_to=owner.current_hp)

        control = resolve(battle, manual)
        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        self.assertEqual((chosen.get('type'), chosen.get('target_unit_id')), ('attack', victim.unit_id))
        wall, cpu = perf_counter(), process_time()
        result = resolve(standard, chosen)
        samples = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual(result, control)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()),
                    seed=self.audit_spec['seed'], candidates=1, choice=chosen,
                    verified_components=['BasicAttackPierceTrait', 'AttackLifeStealTrait'],
                    samples_wall_cpu_ms=[samples], selection='正式破魔普攻消耗普通盾且造成生命伤害并吸血'))
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=chosen, result=result))

    def harden_is_free_and_carries_through_the_second_own_turn(self):
        actor, enemy = create_hero('excel_r170', 1), create_hero('bard', 2)
        blockers = [create_hero('elite_soldier', 1) for _ in range(8)]
        adjacent = [(x, y) for x in (4, 5, 6) for y in (4, 5, 6) if (x, y) != (5, 5)]
        battle = self.make_board([(actor, 5, 5), (enemy, 8, 5),
                                  *((friend, *cell) for friend, cell in zip(blockers, adjacent))], (actor, enemy))
        actor.current_hp, actor.current_mana, actor.cannot_move = 0.5, 0, True
        enemy.base_stats.attack = 4
        skill_code = 'super_harden'
        cast = self.skill(actor, skill_code)
        self.assertFalse(actor.get_skill('world_tree').can_use(battle, actor)[0])
        self.save_board(battle, actor, '零魔、周边无召树落格，敌人下轮可以正式普攻击破，超变硬可保命')
        skipped = self.restore()
        self.play(skipped, {'type': 'end_turn'})
        self.play(skipped, self.attack(enemy, actor))
        self.assertNotIn(actor.unit_id, skipped.units)

        def resolve(board, action):
            owner, threat = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            skill = owner.get_skill(skill_code)
            self.play(board, action)
            self.assertEqual((owner.stat('defense'), owner.current_mana, skill.cooldown_remaining), (6, 0, 4))
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            self.play(board, {'type': 'end_turn'})
            self.assertIs(board.current_turn_unit(), threat)
            self.assertEqual((owner.stat('defense'), skill.cooldown_remaining), (6, 3))
            self.play(board, self.attack(threat, owner))
            self.assertEqual((owner.stat('defense'), owner.current_hp), (5, 0.25))
            self.advance(board, owner)
            self.assertEqual((owner.stat('defense'), skill.cooldown_remaining), (5, 3))
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            for defense, cooldown in ((3, 2), (3, 1), (3, 0)):
                self.advance(board, owner)
                self.assertEqual((owner.stat('defense'), skill.cooldown_remaining), (defense, cooldown))
                if cooldown:
                    with self.assertRaises(core.ActionError):
                        board.perform_action(cast)
            self.play(board, cast)
            self.assertEqual((owner.stat('defense'), skill.cooldown_remaining, owner.current_mana), (5, 4, 0))
            return dict(hp=owner.current_hp, defense=owner.stat('defense'), mana=owner.current_mana)

        control = resolve(battle, cast)
        standard = self.restore()
        choice, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        self.assertEqual(choice.get('skill_code'), skill_code)
        result = resolve(standard, choice)
        self.assertEqual(result, control)
        atomic_json(Path('outcome.json'), dict(manual=cast, standard=choice, result=result))
