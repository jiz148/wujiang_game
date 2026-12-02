"""R162 道术。星云的正式宣言、五次本人轮与延迟结算。"""

import random
from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.dao_swordsman import NebulaDelay
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class DaoNebulaAudit(GreatGodChoices):
    @staticmethod
    def payload(actor, target):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='dao_nebula', target_unit_id=target.unit_id)

    def apply(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def advance_to(self, battle, actor):
        for _ in range(len(battle.turn_order_unit_ids) + 1):
            battle.perform_action({'type': 'end_turn'})
            if battle.current_turn_unit() is actor:
                return
            self.settle(battle)
        self.fail(f'轮序未推进到 {actor.name}')

    def local_battle(self, pieces, turn_order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit in turn_order])
        battle.start_battle()
        return battle

    def nebula_standard_waits_and_pierces_at_current_attack(self):
        dao = create_hero('excel_r162', 1)
        ally = create_hero('elite_soldier', 1)
        enemy = create_hero('excel_r158', 2)
        pieces = [(dao, 3, 4), (ally, 3, 8), (enemy, 11, 4)]
        for i in range(25):
            witness = create_hero('elite_soldier', 1 + i % 2)
            witness.base_stats.defense = 12
            pieces.append((witness, 1 + i % 13, 12 + i // 13))
        battle = self.local_battle(pieces, (dao, enemy, ally))
        enemy.max_health = enemy.current_hp = 2
        enemy.base_stats.defense = 4
        enemy.current_mana = 2
        dao.current_mana = 0
        self.apply(battle, dict(type='move', unit_id=dao.unit_id, x=4, y=4))
        for x, y in ((3, 3), (4, 3)):
            self.apply(battle, dict(type='skill', unit_id=dao.unit_id, skill_code='dao_sword_summon', x=x, y=y))
        self.assertEqual(sum(unit.is_summon for unit in battle.player_units(1)), 2)
        control = self.payload(dao, enemy)
        self.assertGreater(battle.distance_between_units(dao, enemy), dao.targeting_range())

        def play(board, action):
            actor, target, friendly = (board.get_unit(unit.unit_id) for unit in (dao, enemy, ally))
            skill = actor.get_skill('dao_nebula')
            self.assertEqual(action['target_unit_id'], target.unit_id)
            self.assertTrue(skill.can_use(board, actor, control)[0])
            self.assertEqual(board.damage_rule.calculate_damage(actor.stat('attack'), target.stat('defense')), 0.5)
            board.perform_action(action)
            first_window = board.pending_chain
            self.assertIsNotNone(first_window)
            self.assertEqual((first_window.queued_action.action_type, first_window.queued_action.payload['skill_code']),
                             ('skill', 'dao_nebula'))
            self.assertEqual(first_window.queued_action.target_unit_ids, [target.unit_id])
            self.assertIn(target.unit_id, first_window.pending_reactor_ids)
            self.assertEqual(target.current_hp, 2)
            self.assertFalse(any(isinstance(effect, NebulaDelay) for effect in board.field_effects))
            self.settle(board)
            delay = next(effect for effect in board.field_effects if isinstance(effect, NebulaDelay))
            self.assertEqual((delay.remaining_owner_starts, delay.victim_id, skill.cooldown_remaining),
                             (5, target.unit_id, 5))
            self.assertEqual((target.current_hp, actor.current_mana, skill.uses_this_battle), (2, 0, 1))
            with self.assertRaisesRegex(core.ActionError, '冷却'):
                board.perform_action(control)

            self.advance_to(board, target)
            self.assertEqual((delay.remaining_owner_starts, skill.cooldown_remaining), (5, 4))
            self.apply(board, dict(type='move', unit_id=target.unit_id, x=11, y=5))
            self.advance_to(board, friendly)
            self.assertEqual((delay.remaining_owner_starts, skill.cooldown_remaining), (5, 4))
            for remaining in (4, 3, 2, 1):
                self.advance_to(board, actor)
                self.assertEqual((delay.remaining_owner_starts, skill.cooldown_remaining), (remaining, remaining))
                self.assertEqual(target.current_hp, 2)
                self.assertIsNone(board.pending_chain)
                with self.assertRaisesRegex(core.ActionError, '冷却'):
                    board.perform_action(control)
            actor.add_status(StatModifierStatus('第五轮前保有的攻值增益', attack_delta=2), source=friendly)
            self.assertEqual(actor.stat('attack'), 6)
            self.advance_to(board, actor)
            self.assertNotIn(delay, board.field_effects)
            hit = board.pending_chain
            self.assertIsNotNone(hit)
            self.assertEqual((hit.queued_action.action_type, hit.queued_action.payload['effect_code']),
                             ('skill_effect', 'dao_nebula_delayed'))
            self.assertEqual(hit.queued_action.target_unit_ids, [target.unit_id])
            self.assertEqual(hit.queued_action.target_cells, [core.Position(11, 5)])
            self.assertTrue(hit.queued_action.payload['ignore_shield'])
            self.assertEqual((target.current_hp, skill.cooldown_remaining), (2, 0))
            while board.pending_chain is not None and board.pending_chain.current_unit_id() != target.unit_id:
                board.perform_action({'type': 'chain_skip'})
            self.assertIsNotNone(board.pending_chain)
            self.apply(board, dict(type='chain_react', unit_id=target.unit_id, action_code='protection',
                                   target_unit_id=target.unit_id))
            self.assertEqual((target.current_hp, target.current_mana, target.total_shields()), (1, 1, 1))
            self.assertTrue(skill.can_use(board, actor, control)[0])
            self.assertEqual(skill.uses_this_battle, 1)
            return dict(target=target.unit_id, declaration_attack=4, current_attack=6, hp=target.current_hp,
                        target_remaining_shields=target.total_shields(), target_mana=target.current_mana,
                        fifth_turn_target_position=target.position.to_dict(), countdown=[5, 4, 3, 2, 1, 0],
                        original_reaction='skip', delayed_reaction='protection', ready_again=True)

        self.compare(battle, dao, '已摆两把剑且已移动，远方主要敌将仍可被五轮星云破盾击伤', control, play)

    def nebula_ally_magic_immunity_and_target_departure(self):
        cases = {}
        for variant in ('friendly', 'immune', 'departed'):
            with self.subTest(variant=variant):
                dao = create_hero('excel_r162', 1)
                ally = create_hero('elite_soldier', 1)
                enemy, replacement = (create_hero('elite_soldier', 2) for _ in range(2))
                battle = self.local_battle([(dao, 3, 4), (ally, 8, 6), (enemy, 9, 6), (replacement, 10, 6)],
                                           (dao, ally, enemy, replacement))
                ally.base_stats.attack = 6
                for target in (ally, enemy, replacement):
                    target.base_stats.defense = 2
                    target.max_health = target.current_hp = 2
                skill = dao.get_skill('dao_nebula')
                available = set(skill.preview(battle, dao)['target_unit_ids'])
                self.assertEqual(available, {unit.unit_id for unit in (dao, ally, enemy, replacement)})
                victim = ally if variant == 'friendly' else enemy
                enemy.magic_immunity = variant == 'immune'
                self.assertTrue(skill.can_use(battle, dao, self.payload(dao, victim))[0])
                self.apply(battle, self.payload(dao, victim))
                delay = next(effect for effect in battle.field_effects if isinstance(effect, NebulaDelay))
                self.assertEqual((delay.victim_id, delay.remaining_owner_starts), (victim.unit_id, 5))
                if variant == 'departed':
                    enemy.current_hp = 0.5
                    self.advance_to(battle, ally)
                    self.apply(battle, dict(type='attack', unit_id=ally.unit_id, target_unit_id=enemy.unit_id))
                    self.assertNotIn(enemy.unit_id, battle.units)
                    self.advance_to(battle, replacement)
                    self.apply(battle, dict(type='move', unit_id=replacement.unit_id, x=9, y=6))
                for _ in range(5):
                    self.advance_to(battle, dao)
                    self.settle(battle)
                self.assertNotIn(delay, battle.field_effects)
                self.assertEqual(skill.cooldown_remaining, 0)
                self.assertEqual(replacement.current_hp, 2)
                if variant == 'friendly':
                    self.assertEqual(ally.current_hp, 1)
                elif variant == 'immune':
                    self.assertTrue(enemy.magic_immunity)
                    self.assertEqual(enemy.current_hp, 2)
                else:
                    self.assertNotIn(enemy.unit_id, battle.units)
                    self.assertEqual(replacement.position, core.Position(9, 6))
                cases[variant] = dict(available=sorted(available), victim=victim.unit_id, victim_hp=victim.current_hp,
                                      replacement_hp=replacement.current_hp, replacement_position=replacement.position.to_dict(),
                                      expired=True, cooldown=0)
        atomic_json(Path('outcome.json'), cases)

    def nebula_shield_on_original_declaration(self):
        dao = create_hero('excel_r162', 1)
        enemy = create_hero('excel_r158', 2)
        battle = self.local_battle([(dao, 3, 4), (enemy, 10, 4)], (dao, enemy))
        enemy.current_mana = 2
        enemy.shields = 1
        action = self.payload(dao, enemy)
        queued = battle.build_queued_action(action)
        before_hp = enemy.current_hp
        battle.perform_action(action)
        exposed = battle.pending_chain
        reactors = list(exposed.pending_reactor_ids) if exposed is not None else []
        self.settle(battle)
        mark = next(effect for effect in battle.field_effects if isinstance(effect, NebulaDelay))
        atomic_json(Path('outcome.json'), dict(
            action=action, original_declared=queued.target_unit_ids,
            original_declared_piercing=bool(queued.payload.get('ignore_shield')),
            original_reaction_window=exposed is not None, original_reactors=reactors,
            original_target_remaining_shields=enemy.total_shields(), original_target_hp=enemy.current_hp,
            mark_target=mark.victim_id, mark_turns=mark.remaining_owner_starts,
        ))
        self.assertEqual((enemy.current_hp, mark.victim_id, mark.remaining_owner_starts), (before_hp, enemy.unit_id, 5))
        self.assertEqual(enemy.total_shields(), 1)
        self.assertIsNotNone(exposed)
        self.assertIn(enemy.unit_id, reactors)
