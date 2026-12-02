"""R174 attack rewards and mana drain through formal combat."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.engine.army import is_army_soldier
from wujiang.tactical.heroes.corpse_knight import CorpseSoldier
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ScorpionTraitsAudit(MirrorCommonAudit):
    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def standard(board):
        return ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')[0]

    def standard_uses_new_attacks_immediately_and_stacks_them(self):
        actor = create_hero('excel_r174', 1)
        first, second, tough, witness = [create_hero('bard', 2) for _ in range(4)]
        initial_mana = {first.unit_id: 1, second.unit_id: 0.5}
        board = self.make_board([(actor, 5, 5), (first, 6, 5), (second, 5, 6),
                                 (tough, 4, 5), (witness, 11, 5)], (actor, witness))
        actor.current_mana = 2
        actor.cannot_move = actor.cannot_use_skills = True
        for target in (first, second):
            target.current_hp = 0.25
            target.current_mana = initial_mana[target.unit_id]
        tough.max_health = tough.current_hp = 6
        tough.current_mana = 0
        self.assertEqual((actor.attack_actions_per_turn(), actor.attacks_used), (1, 0))
        self.save_board(board, actor, '两名近身残血真将可连杀，另一名守4高血对照可兑现新得的第三次普攻')

        def resolve(world, choose, record):
            source = world.get_unit(actor.unit_id)
            healthy = world.get_unit(tough.unit_id)
            ready = {first.unit_id, second.unit_id}
            mana = 2
            actions = []
            for earned in (1, 2):
                choice = choose(world, (first, second)[earned - 1])
                actions.append(choice)
                atomic_json(Path('outcome.json'), dict(stage=earned, actual=actions))
                self.assertEqual(choice.get('type'), 'attack')
                target_id = choice.get('target_unit_id')
                self.assertIn(target_id, ready)
                target = world.get_unit(target_id)
                if record and earned == 1:
                    legal = world.basic_attack_target_ids_for_payload(source, {})
                    started, cpu_started = perf_counter(), process_time()
                self.play(world, choice)
                if record and earned == 1:
                    sample = [(perf_counter() - started) * 1000, (process_time() - cpu_started) * 1000]
                    atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30,
                                seed=self.audit_spec['seed'], candidates=len(legal), choice=choice,
                                verified_components=['ScorpionHeroKillTrait', 'AttackManaDrainTrait'],
                                samples_wall_cpu_ms=[sample], selection='零额外攻次时实杀真将，同一普攻结算吸魔并获得额外攻击'))
                ready.remove(target_id)
                mana += initial_mana[target_id]
                self.assertNotIn(target_id, world.units)
                self.assertEqual((target.current_hp, target.current_mana, source.current_mana), (0, 0, mana))
                self.assertEqual((source.attack_actions_per_turn(), source.attacks_used), (1 + earned, earned))
            choice = choose(world, tough)
            actions.append(choice)
            self.assertEqual((choice.get('type'), choice.get('target_unit_id')), ('attack', tough.unit_id))
            self.play(world, choice)
            self.assertEqual((healthy.current_hp, source.attack_actions_per_turn(), source.attacks_used), (5.5, 3, 3))
            fourth = self.attack(source, healthy)
            with self.assertRaises(core.ActionError):
                world.perform_action(fourth)

            self.advance(world, source)
            self.assertEqual((source.attack_actions_per_turn(), source.attacks_used), (3, 0))
            for expected_hp in (5, 4.5, 4):
                self.play(world, fourth)
                self.assertEqual(healthy.current_hp, expected_hp)
            with self.assertRaises(core.ActionError):
                world.perform_action(fourth)
            return dict(actions=actions, final_hp=healthy.current_hp, final_mana=source.current_mana,
                        following_turn_attacks=source.attacks_used)

        manual = resolve(board, lambda _board, target: self.attack(actor, target), False)
        standard = resolve(self.restore(), lambda world, _target: self.standard(world), True)
        self.assertEqual((manual['final_hp'], manual['final_mana'], manual['following_turn_attacks']),
                         (standard['final_hp'], standard['final_mana'], standard['following_turn_attacks']))
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=standard))

    def only_own_real_enemy_hero_destructions_add_attacks(self):
        actor = create_hero('excel_r174', 1)
        teammate, friendly = [create_hero('bard', 1) for _ in range(2)]
        rival, skill_victim, witness = [create_hero('bard', 2) for _ in range(3)]
        summon = CorpseSoldier(2, witness.unit_id)
        clone = StandardCloneSummon(2, witness)
        soldier = create_hero('strategy_infantry', 2)
        board = self.make_board([(actor, 5, 5), (soldier, 4, 5), (summon, 6, 5), (clone, 5, 6),
                                 (friendly, 4, 4), (teammate, 7, 4), (rival, 6, 4),
                                 (skill_victim, 6, 6), (witness, 12, 5)], (actor, teammate, witness))
        soldier.current_hp = summon.current_hp = friendly.current_hp = skill_victim.current_hp = 0.25
        rival.current_hp = 0.125
        for target in (soldier, summon, clone, friendly, rival, skill_victim):
            target.current_mana = 0
        actor.current_mana = 4
        self.assertTrue(is_army_soldier(soldier))
        self.assertTrue(summon.is_summon and not summon.is_clone)
        self.assertTrue(clone.is_clone)
        self.assertEqual(actor.attack_actions_per_turn(), 1)

        outcomes = []
        for victim in (soldier, summon, clone, friendly):
            self.play(board, self.attack(actor, victim))
            self.assertNotIn(victim.unit_id, board.units)
            self.assertEqual((actor.attack_actions_per_turn(), actor.attacks_used), (1, 1))
            self.assertEqual(victim._last_destroying_source_unit_id, actor.unit_id)
            with self.assertRaises(core.ActionError):
                board.perform_action(self.attack(actor, skill_victim))
            outcomes.append(dict(target=victim.unit_id, attacks=actor.attack_actions_per_turn()))
            self.advance(board, actor)

        self.advance(board, teammate)
        self.play(board, self.attack(teammate, rival))
        self.assertNotIn(rival.unit_id, board.units)
        self.assertEqual(rival._last_destroying_source_unit_id, teammate.unit_id)
        self.assertEqual(actor.attack_actions_per_turn(), 1)
        outcomes.append(dict(target=rival.unit_id, source=teammate.unit_id, attacks=actor.attack_actions_per_turn()))

        self.advance(board, actor)
        pierce = self.skill(actor, 'pierce', cells=[dict(x=6, y=6), dict(x=7, y=7)])
        self.play(board, pierce)
        self.assertNotIn(skill_victim.unit_id, board.units)
        self.assertEqual(skill_victim._last_destroying_source_unit_id, actor.unit_id)
        self.assertEqual((actor.attack_actions_per_turn(), actor.attacks_used, actor.current_mana), (2, 0, 2.5))
        atomic_json(Path('outcome.json'), dict(exclusions=outcomes, skill=pierce,
                    qualification=dict(target=skill_victim.unit_id, attacks=actor.attack_actions_per_turn())))

    def only_real_enemy_basic_damage_drains_mana(self):
        actor, victim, immune, friendly, witness = (create_hero(code, side) for code, side in (
            ('excel_r174', 1), ('bard', 2), ('excel_r025', 2), ('bard', 1), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (victim, 6, 5), (immune, 5, 6),
                                 (friendly, 4, 5), (witness, 12, 5)], (actor, witness))
        for target in (victim, immune, friendly):
            target.max_health = target.current_hp = 8
            target.base_stats.defense = 4
        actor.current_mana, victim.current_mana, immune.current_mana, friendly.current_mana = 2, 1.5, 2, 2
        attack = self.attack(actor, victim)
        victim.shields = 1
        self.play(board, attack)
        self.assertEqual((victim.current_hp, victim.total_shields(), victim.current_mana, actor.current_mana),
                         (8, 0, 1.5, 2))

        self.advance(board, actor)
        victim.dodge_charges = 1
        self.play(board, attack)
        self.assertEqual((victim.current_hp, victim.dodge_charges, victim.current_mana, actor.current_mana),
                         (8, 0, 1.5, 2))

        for health, target_mana, source_mana in ((7.5, 0.5, 3), (7, 0, 3.5), (6.5, 0, 3.5)):
            self.advance(board, actor)
            self.play(board, attack)
            self.assertEqual((victim.current_hp, victim.current_mana, actor.current_mana),
                             (health, target_mana, source_mana))

        self.advance(board, actor)
        victim.current_mana = 2
        self.play(board, attack)
        self.assertEqual((victim.current_hp, victim.current_mana, actor.current_mana, actor.max_mana()),
                         (6, 1, 4, 4))

        self.advance(board, actor)
        pierce = self.skill(actor, 'pierce', cells=[dict(x=6, y=5), dict(x=7, y=5)])
        self.play(board, pierce)
        self.assertEqual((victim.current_hp, victim.current_mana, actor.current_mana), (5.5, 1, 2.5))

        self.play(board, self.attack(actor, immune))
        self.assertEqual((immune.current_hp, immune.current_mana, actor.current_mana), (7.5, 2, 2.5))

        self.advance(board, actor)
        self.play(board, self.attack(actor, friendly))
        self.assertEqual((friendly.current_hp, friendly.current_mana, actor.current_mana), (7.5, 2, 2.5))
        atomic_json(Path('outcome.json'), dict(attack=attack, skill=pierce, source_mana=actor.current_mana,
                    victim_hp=victim.current_hp, victim_mana=victim.current_mana,
                    immune_hp=immune.current_hp, immune_mana=immune.current_mana,
                    friend_hp=friendly.current_hp, friend_mana=friendly.current_mana))
