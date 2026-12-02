"""R168 basic attack geometry, pursuit and full standard-AI targeting."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.moon_spirit import MoonSpiritAttackTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_impact_scoring import attack_payload_has_effective_enemy_impact, payload_is_legal
from wujiang.tools.ai_stress import atomic_json


class EnterAfterEvasion(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('月下追踪实测换位')
        self.evader_id = evader.unit_id
        self.entrant_id = entrant.unit_id
        self.destination = evader.position
        self.moved = False

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.action_type != 'attack' or reaction.actor_id != self.evader_id
                or reaction.payload.get('action_code') != 'evasion'):
            return
        entrant = battle.get_unit(self.entrant_id)
        move = battle.move_unit(entrant, self.destination, via_skill=True, forced=True,
                                triggered_by_reaction=True, straight_only=True, max_distance=1)
        self.moved = not move.cancelled and entrant.position == self.destination


class MoonSpiritShotAudit(MirrorCommonAudit):
    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def arcana(actor):
        return next(trait for trait in actor.traits if isinstance(trait, MoonSpiritAttackTrait))

    def standard_finishes_an_enemy_off_the_attack_lines(self):
        actor, off_line, shielded, outside = (create_hero(code, side) for code, side in (
            ('excel_r168', 1), ('bard', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        battle = self.make_board([(actor, 5, 5), (off_line, 9, 8), (shielded, 6, 5), (outside, 10, 8)],
                                 (actor, off_line))
        actor.current_mana, actor.cannot_move = 1, True
        off_line.current_hp = 0.25
        off_line.current_mana = 0
        shielded.shields = 1
        shielded.cannot_move = shielded.cannot_attack = True
        self.assertEqual(set(actor.skill_map()), {'evasion', 'remote_pierce', 'moon_arcana', 'silver_moon_wings'})
        self.assertEqual(actor.stat('attack_range'), 4)
        self.assertIsNone(actor.mounted_on_unit_id)
        self.assertFalse(battle.unit_target_in_range_and_line(actor, off_line, 4))
        targets = battle.basic_attack_preview_for_payload(actor)['target_unit_ids']
        self.assertIn(off_line.unit_id, targets)
        self.assertNotIn(outside.unit_id, targets)
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.attack(actor, outside))
        self.assertEqual(actor.attacks_used, 0)
        self.save_board(battle, actor, '本体9×9，非横竖斜的单次击破与近处无生命收益的盾目标')

        bad = self.restore()
        self.play(bad, self.attack(actor, shielded))
        guard = bad.get_unit(shielded.unit_id)
        self.assertEqual((guard.current_hp, guard.total_shields()), (shielded.max_health, 0))
        manual = self.attack(actor, off_line) | dict(x=9, y=8)
        self.play(battle, manual)
        self.assertNotIn(off_line.unit_id, battle.units)
        self.assertEqual((actor.attacks_used, actor.current_mana, self.arcana(actor).arcana_points), (1, 1, 0))
        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        outcome = dict(manual=manual, other_choice=self.attack(actor, shielded), standard=chosen)
        if chosen.get('target_unit_id') != off_line.unit_id:
            source = standard.get_unit(actor.unit_id)
            profile = ai.difficulty_profile('standard')
            attack_entry = next(item for item in standard.action_snapshot_for(source)['actions']
                                if item['kind'] == 'attack' and item['available'])
            outcome['attack_candidates'] = [dict(payload=candidate.payload, score=candidate.score)
                                            for candidate in ai.build_attack_candidates(standard, source, attack_entry, profile)]
            outcome['attack_probe'] = [dict(payload=payload, legal=payload_is_legal(standard, payload),
                                            useful=standard.basic_attack_has_effect_beyond_action_cost(payload),
                                            effective=attack_payload_has_effective_enemy_impact(standard, source, payload),
                                            score=ai.score_attack_payload(standard, source, payload, profile))
                                       for payload in ai.attack_payloads_for_action(standard, source, attack_entry)]
        atomic_json(Path('outcome.json'), outcome)
        self.assertEqual((chosen.get('type'), chosen.get('target_unit_id')), ('attack', off_line.unit_id))
        self.play(standard, chosen)
        attacker = standard.get_unit(actor.unit_id)
        self.assertNotIn(off_line.unit_id, standard.units)
        self.assertEqual((standard.get_unit(shielded.unit_id).total_shields(), attacker.attacks_used,
                          attacker.current_mana, self.arcana(attacker).arcana_points), (1, 1, 1, 0))

    def tracks_a_real_evasion_beyond_range_with_or_without_a_late_entrant(self):
        for with_entrant in (False, True):
            with self.subTest(with_entrant=with_entrant):
                actor, victim, entrant = (create_hero(code, side) for code, side in (
                    ('excel_r168', 1), ('excel_r168', 2), ('elite_soldier', 2)))
                battle = self.make_board([(actor, 5, 5), (victim, 9, 5), (entrant, 9, 4)], (actor, victim, entrant))
                for unit in (victim, entrant):
                    unit.current_hp = unit.max_health = 8
                    unit.base_stats.defense = 4
                victim.current_mana = 1
                observer = EnterAfterEvasion(victim, entrant).bind(actor)
                if with_entrant:
                    actor.traits.append(observer)
                action = self.attack(actor, victim)
                battle.perform_action(action)
                self.assertEqual(battle.pending_chain.current_unit_id(), victim.unit_id)
                self.assertEqual(battle.pending_chain.queued_action.target_cells, [core.Position(9, 5)])
                self.assertEqual(self.arcana(actor).arcana_points, 0)
                evade = dict(type='chain_react', unit_id=victim.unit_id, action_code='evasion', x=10, y=5)
                self.play(battle, evade)
                atomic_json(Path('outcome.json'), dict(action=action, evade=evade, with_entrant=with_entrant,
                            victim_hp=victim.current_hp, entrant_hp=entrant.current_hp, attacks_used=actor.attacks_used,
                            points=self.arcana(actor).arcana_points, entrant_reached_original_square=observer.moved))
                self.assertEqual((victim.position, victim.current_mana), (core.Position(10, 5), 0.5))
                self.assertEqual(battle.distance_between_units(actor, victim), 5)
                self.assertEqual((victim.current_hp, actor.attacks_used, self.arcana(actor).arcana_points), (7.75, 1, 1))
                self.assertEqual(observer.moved, with_entrant)
                self.assertEqual(entrant.current_hp, 8)
                self.advance(battle, actor)
                self.assertEqual(self.arcana(actor).arcana_points, 1)
