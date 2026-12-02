"""R166 automatic Electric Wind through actual owner turns."""

import gzip
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ElectricAutoAudit(GreatGodChoices):
    @staticmethod
    def wind(actor, cells):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='electric_wind',
                    cells=[dict(x=x, y=y) for x, y in cells])

    @staticmethod
    def end(actor):
        return dict(type='end_turn', unit_id=actor.unit_id)

    @staticmethod
    def setup_health(*units):
        for unit in units:
            unit.max_health = unit.current_hp = 8
            unit.base_stats.defense = 4

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def owner_start_hits_both_sides_while_active_is_cooling(self):
        actor = create_hero('excel_r166', 1)
        ally = create_hero('bard', 1)
        inside, outside, prime = (create_hero('bard', 2) for _ in range(3))
        self.setup_health(ally, inside, outside, prime)
        battle = self.make_board(
            [(actor, 2, 5), (ally, 5, 7), (inside, 6, 7), (outside, 7, 7), (prime, 6, 4)],
            (actor, outside, ally),
        )
        units_at_start = len(battle.all_units())
        self.assertEqual(units_at_start, 30)
        skill = actor.get_skill('electric_wind')
        mana = actor.current_mana
        damage = battle.damage_rule.calculate_damage(actor.stat('attack'), prime.stat('defense'))
        self.assertGreater(damage, 0)
        self.assertTrue(any('自动电风' in log and '没有合法目标' in log for log in battle.logs))
        self.assertEqual((mana, skill.uses_this_battle, skill.cooldown_remaining), (4, 0, 0))
        self.assertTrue(all(unit.current_hp == 8 and not unit.has_status('电风')
                            for unit in (ally, inside, outside, prime)))

        self.play(battle, dict(type='move', unit_id=actor.unit_id, path=[dict(x=3, y=5), dict(x=4, y=5)]))
        cast = self.wind(actor, [(x, y) for x in (5, 6) for y in (4, 5, 6)])
        self.play(battle, cast)
        self.assertEqual((actor.current_mana, skill.uses_this_turn, skill.uses_this_battle,
                          skill.cooldown_remaining), (mana, 1, 1, 2))
        self.assertEqual((prime.current_hp, prime.get_status('电风').duration), (8 - damage, 2))
        for current, next_unit in ((actor, outside), (outside, ally)):
            self.play(battle, self.end(current))
            self.assertIs(battle.current_turn_unit(), next_unit)
            self.assertEqual((ally.current_hp, inside.current_hp, outside.current_hp, prime.current_hp),
                             (8, 8, 8, 8 - damage))
            self.assertEqual(skill.cooldown_remaining, 1)

        trigger = self.end(ally)
        start_wall, start_cpu = perf_counter(), process_time()
        self.play(battle, trigger)
        sample = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual((actor.current_mana, skill.uses_this_turn, skill.uses_this_battle,
                          skill.cooldown_remaining), (mana, 0, 1, 1))
        self.assertFalse(skill.can_use(battle, actor)[0])
        self.assertFalse(actor.has_status('电风'))
        self.assertEqual((actor.normal_move_actions_used, actor.attacks_used), (0, 0))
        self.assertEqual((ally.current_hp, inside.current_hp, outside.current_hp, prime.current_hp),
                         (8 - damage, 8 - damage, 8, 8 - 2 * damage))
        for unit in (ally, inside, prime):
            self.assertEqual((unit.get_status('电风').duration, unit.stat('speed')), (2, 1))
        self.assertFalse(outside.has_status('电风'))
        record = dict(active=cast, handoff=trigger, mage_mana=actor.current_mana, active_uses=skill.uses_this_battle,
                      active_cooldown=skill.cooldown_remaining, ally_hp=ally.current_hp, inner_hp=inside.current_hp,
                      outer_hp=outside.current_hp, active_target_hp=prime.current_hp)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=units_at_start, seed=self.audit_spec['seed'],
            verified_components=['AutoElectricWindTrait'], samples_wall_cpu_ms=[sample],
            selection='真实友军轮末交班，电击人主动风仍冷却，轮初自动电风结算',
            action=trigger, after=record,
        ))
        self.play(battle, self.end(actor))
        self.assertEqual(skill.cooldown_remaining, 0)
        self.assertEqual((inside.current_hp, outside.current_hp), (8 - damage, 8))
        atomic_json(Path('outcome.json'), record | dict(cooldown_after_owner_end=skill.cooldown_remaining))

    def auto_wind_offers_real_protection_before_settlement(self):
        actor = create_hero('excel_r166', 1)
        ward, preceding = (create_hero('bard', 2) for _ in range(2))
        self.setup_health(ward)
        ward.current_mana = 1
        battle = self.make_board([(actor, 5, 5), (ward, 7, 5), (preceding, 12, 5)], (preceding, actor))
        original_mana = actor.current_mana
        self.save_board(battle, actor, '给有保护且带1魔的敌将真实交班进入电击人自动电风')
        saved = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        trigger = self.end(preceding)
        battle.perform_action(trigger)
        window = battle.pending_chain
        offered = [] if window is None else [option.action_code for option in
                                              window.options_by_unit.get(ward.unit_id, ())]
        evidence = dict(handoff=trigger, offered=offered, hp_at_window=ward.current_hp,
                        sealed_at_window=ward.has_status('电风'), has_window=window is not None)
        atomic_json(Path('outcome.json'), evidence)
        self.assertIsNotNone(window, '自动电风真实伤害结算前应当开启防御连锁')
        self.assertEqual(window.queued_action.actor_id, actor.unit_id)
        self.assertIn(ward.unit_id, window.queued_action.target_unit_ids)
        self.assertIn('protection', offered)
        self.assertEqual((ward.current_hp, ward.has_status('电风')), (8, False))
        self.assertEqual(window.current_unit_id(), ward.unit_id)
        response = dict(type='chain_react', unit_id=ward.unit_id, action_code='protection')
        self.play(battle, response)
        self.assertEqual((ward.current_mana, ward.current_hp, ward.has_status('电风')), (0, 8, False))
        self.assertEqual((actor.current_mana, actor.get_skill('electric_wind').uses_this_battle), (original_mana, 0))

        skipped = CatChoiceAudit.restore(saved)
        skipped_actor, skipped_ward = (skipped.get_unit(unit.unit_id) for unit in (actor, ward))
        self.play(skipped, trigger)
        expected_loss = skipped.damage_rule.calculate_damage(skipped_actor.stat('attack'), skipped_ward.stat('defense'))
        self.assertGreater(expected_loss, 0)
        self.assertEqual((skipped_ward.current_mana, skipped_ward.current_hp, skipped_ward.has_status('电风')),
                         (1, 8 - expected_loss, True))
        self.assertEqual((skipped_actor.current_mana, skipped_actor.get_skill('electric_wind').uses_this_battle),
                         (original_mana, 0))
        atomic_json(Path('outcome.json'), evidence | dict(
            protection=response, defended_hp=ward.current_hp, defended_mana=ward.current_mana,
            skipped_hp=skipped_ward.current_hp, skipped_mana=skipped_ward.current_mana,
        ))
