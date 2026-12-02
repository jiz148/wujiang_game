"""The native R193 Soul changes an actual next-slot attack on either side."""

from pathlib import Path

from hero_audit_strawman_haste_harden import StrawmanHasteHardenAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SektoruSoulChoiceAudit(StrawmanHasteHardenAudit):
    soul = 'gladiator_soul'

    def attack_board(self, *, friendly_attacks):
        owner = create_hero('excel_r193', 1)
        attacker, victim = [create_hero('bard', side) for side in ((1, 2) if friendly_attacks else (2, 1))]
        board = self.make_board([(owner, 4, 4), (attacker, 5, 4), (victim, 6, 4)], (owner, attacker, victim))
        owner.current_mana = attacker.current_mana = victim.current_mana = 0
        owner.attacks_used = owner.attack_actions_per_turn()
        owner.normal_move_actions_used = owner.normal_move_actions_per_turn()
        attacker.base_stats.attack, attacker.base_stats.mana = 2, 3
        victim.current_hp, victim.base_stats.defense = 0.75, 2
        cast = self.skill(owner, self.soul)
        self.assertTrue(owner.get_skill(self.soul).can_use(board, owner, cast)[0])
        self.assertEqual(board.build_queued_action(cast).target_unit_ids, [attacker.unit_id])
        return board, owner, attacker, victim, cast

    def resolve_followup(self, world, action, owner_id, attacker_id, victim_id, *, boosted):
        owner, attacker, victim = [world.get_unit(uid) for uid in (owner_id, attacker_id, victim_id)]
        if boosted:
            self.assertEqual(action.get('skill_code'), self.soul)
            self.assertEqual(world.build_queued_action(action).target_unit_ids, [attacker_id])
        else:
            self.assertEqual(action.get('type'), 'end_turn')
        self.play(world, action)
        self.assertEqual((owner.stat('attack'), owner.max_mana(), owner.get_skill(self.soul).uses_this_battle),
                         (2, 5, int(boosted)))
        self.assertFalse(victim.has_status('剑斗之魂'))
        self.assertEqual((attacker.stat('attack'), attacker.max_mana(), attacker.current_mana),
                         (3, 4, 0) if boosted else (2, 3, 0))
        if world.current_turn_unit() is not attacker:
            self.advance(world, attacker)
        hit = self.attack(attacker, victim)
        self.assertIn(victim_id, world.basic_attack_target_ids_for_payload(attacker))
        self.play(world, hit)
        self.assertEqual((victim_id not in world.units, victim.current_hp),
                         (True, 0) if boosted else (False, 0.25))
        return dict(attack=hit, attacker_side=attacker.player_id, attack_power=attacker.stat('attack'),
                    mana_cap=attacker.max_mana(), victim_hp=victim.current_hp, defeated=boosted)

    def standard_casts_to_enable_the_only_friendly_one_hit_defeat(self):
        board, owner, attacker, victim, cast = self.attack_board(friendly_attacks=True)
        ids = (owner.unit_id, attacker.unit_id, victim.unit_id)

        def plain_attack(world):
            return self.resolve_followup(world, {'type': 'end_turn'}, *ids, boosted=False)

        def with_soul(world, action, *, automatic):
            return self.resolve_followup(world, action, *ids, boosted=True)

        self.compare_buff(board, owner, '30单位，仅友军在魂技环内。实际普攻由攻2升3，先施魂才能一击解决0.75血守2的敌军。',
                          cast, with_soul, plain_attack)

    def standard_declines_when_only_the_enemy_would_gain_a_lethal_attack(self):
        board, owner, attacker, victim, cast = self.attack_board(friendly_attacks=False)
        ids = (owner.unit_id, attacker.unit_id, victim.unit_id)
        self.save_board(board, owner, '30单位，仅敌人在魂技环内。给敌人增攻会让环外0.75血友军被实际击破。')
        harmed = self.resolve_followup(self.restore(), cast, *ids, boosted=True)
        manual = dict(type='end_turn')
        saved = self.resolve_followup(board, manual, *ids, boosted=False)
        live = self.restore()
        choice, sample, count = self.choose(live, live.get_unit(owner.unit_id))
        outcome = dict(bad_cast=cast, bad_cast_result=harmed, manual=manual, manual_result=saved,
                       standard_choice=choice, full_choice_wall_cpu_ms=sample, candidates=count)
        atomic_json(Path('outcome.json'), outcome)
        self.assertIsNotNone(choice)
        self.assertEqual(choice.get('type'), 'end_turn')
        actual = self.resolve_followup(live, choice, *ids, boosted=False)
        self.assertEqual(actual, saved)
        atomic_json(Path('outcome.json'), outcome | dict(standard_result=actual))
