"""Raider's two-cell finish and the two stages of its mana wager."""

import gzip
from pathlib import Path
import random

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class RaiderAudit(Factory):
    def board(self, *, wager, paired=False):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        raider = create_hero('excel_r145', 1)
        target = create_hero('bard' if wager else 'excel_r031', 2)
        battle.add_unit(raider, core.Position(4, 4))
        battle.add_unit(target, core.Position(5, 4))
        for i in range(28):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            cell = core.Position(6, 4) if paired and i == 0 else core.Position(1 + i % 12, 12 + i // 12)
            battle.add_unit(unit, cell)
        battle.configure_turn_order([raider.unit_id, target.unit_id])
        battle.start_battle()
        raider.current_mana = 4
        target.max_health = 8
        target.current_hp = 8 if wager else 1.75
        if wager:
            target.magic_immunity = True
            target.current_mana = target.max_mana()
            target.shields = 1
        else:
            target.base_stats.defense = 8
        self.assertIs(battle.current_turn_unit(), raider)
        return battle, raider, target

    @staticmethod
    def targeted(actor, code, target):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code, target_unit_id=target.unit_id)

    @staticmethod
    def dust(actor, *cells):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='raider_dust_claw',
                    cells=[dict(x=x, y=y) for x, y in cells])

    @staticmethod
    def restore():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    @staticmethod
    def free_action(battle):
        return ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')[0]

    def dust_free_finish(self):
        battle, raider, target = self.board(wager=False, paired=True)
        second = battle.units_at(core.Position(6, 4))[0]
        target.base_stats.defense = second.base_stats.defense = 4
        target.current_hp = 0.75
        second.current_hp = 0.5
        self.save_board(battle, raider, '两名守4敌将相邻，普攻只能打到近敌，尘埃之爪可同时命中并击破远敌')
        direct = self.restore()
        direct.perform_action(dict(type='attack', unit_id=raider.unit_id, target_unit_id=target.unit_id))
        self.settle(direct)
        baseline_hp = direct.get_unit(target.unit_id).current_hp
        self.assertGreater(baseline_hp, 0)

        cast = self.dust(raider, (5, 4), (6, 4))
        queued = battle.build_queued_action(cast)
        self.assertCountEqual(queued.target_unit_ids, [target.unit_id, second.unit_id])
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual(target.current_hp, baseline_hp)
        self.assertFalse(second.alive)
        self.assertEqual(raider.current_mana, 4)
        restored = self.restore()
        chosen = self.free_action(restored)
        record = dict(basic_attack_remaining_hp=baseline_hp, manual=cast, manual_kill=True, standard=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('skill_code'), 'raider_dust_claw')
        self.assertCountEqual(chosen['cells'], cast['cells'])
        restored.perform_action(chosen)
        self.settle(restored)
        self.assertNotIn(second.unit_id, restored.units)
        self.assertEqual(restored.get_unit(target.unit_id).current_hp, baseline_hp)
        atomic_json(Path('outcome.json'), record | dict(standard_kill=True))

    def sphinx_free_wager(self):
        battle, raider, target = self.board(wager=True)
        self.assertTrue(target.magic_immunity)
        target.shields = 2
        battle.perform_action(dict(type='attack', unit_id=raider.unit_id, target_unit_id=target.unit_id))
        self.settle(battle)
        self.assertEqual((raider.attacks_used, target.current_hp, target.shields), (1, 8, 1))
        self.save_board(battle, raider, '突袭者已普攻，贴身敌将仍有魔免和一层盾，四魔可随后用隐身改变末轮魔')
        cast = self.targeted(raider, 'raider_sphinx_claw', target)
        predicted = self.wager(battle, raider, target, cast, use_ai=False)

        restored = self.restore()
        chosen = self.free_action(restored)
        record = dict(manual=cast, manual_result=predicted, standard_choice=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('skill_code'), 'raider_sphinx_claw')
        self.assertEqual(chosen.get('target_unit_id'), target.unit_id)
        state = self.wager(restored, restored.get_unit(raider.unit_id), restored.get_unit(target.unit_id), chosen,
                           use_ai=True)
        atomic_json(Path('outcome.json'), record | dict(standard_result=state))
        self.assertEqual(state, predicted)

    def wager(self, battle, raider, target, cast, *, use_ai):
        starting_target = (target.current_hp, target.current_mana, target.shields)
        battle.perform_action(cast)
        for _ in range(12):
            if battle.pending_damage_choice is not None or battle.pending_chain is None:
                break
            battle.perform_action(dict(type='chain_skip'))
        self.assertIsNotNone(battle.pending_damage_choice)
        prompt = battle.pending_damage_choice
        self.assertEqual(prompt['unit_id'], target.unit_id)
        self.assertEqual((target.current_hp, target.current_mana, target.shields), starting_target)
        choice = ai.choose_damage_choice_action(battle) if use_ai else dict(
            type='damage_choice', unit_id=target.unit_id, target_unit_id='4')
        self.assertEqual(choice.get('target_unit_id'), '4')
        battle.perform_action(choice)
        self.settle(battle)
        self.assertTrue(raider.has_status('斯芬克斯之爪预言'))
        self.assertEqual(raider.current_mana, 4)
        for _ in range(2):
            battle.perform_action({'type': 'end_turn'})
            self.settle(battle)
            self.assertEqual((target.current_hp, target.current_mana), starting_target[:2])
        self.assertIs(battle.current_turn_unit(), raider)
        self.assertFalse(raider.get_skill('raider_sphinx_claw').can_use(battle, raider, cast)[0])
        battle.perform_action(dict(type='skill', unit_id=raider.unit_id, skill_code='stealth'))
        self.settle(battle)
        self.assertEqual(raider.current_mana, 2.5)
        self.assertTrue(raider.is_stealthed())
        target.shields = 1
        battle.perform_action({'type': 'end_turn'})
        self.assertIsNotNone(battle.pending_chain)
        declared = battle.pending_chain.queued_action
        self.assertEqual(declared.display_name, '斯芬克斯之爪惩戒')
        self.assertTrue(declared.payload['ignore_shield'])
        self.assertTrue(declared.payload['ignore_magic_immunity'])
        self.settle(battle)
        self.assertEqual(target.current_hp, starting_target[0] - 1)
        self.assertEqual(target.current_mana, 0)
        self.assertFalse(raider.has_status('斯芬克斯之爪预言'))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), raider)
        self.assertTrue(raider.get_skill('raider_sphinx_claw').can_use(battle, raider, cast)[0])
        return dict(guess=choice['target_unit_id'], actual_mana=raider.current_mana,
                    recipient_hp=target.current_hp, recipient_mana=target.current_mana)
