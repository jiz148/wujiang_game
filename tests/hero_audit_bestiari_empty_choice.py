"""R195 uses empty Gale as a rescue and a concrete next-turn counterattack."""

from pathlib import Path

from hero_audit_bestiari_gale_choice import BestiariGaleChoice
from hero_audit_jera_travel import JeraTravelAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BestiariEmptyChoice(BestiariGaleChoice):
    def standard_empty_gale_rescues_bestiari_and_sets_up_a_counterattack(self):
        owner, durable, unsafe, threat = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('bard', 1), ('bard', 1), ('excel_r168', 2)))
        board = self.tactical_board([(owner, 5, 5), (durable, 1, 8), (unsafe, 4, 7), (threat, 7, 6)],
                                    (owner, threat, durable, unsafe), signed=True)
        self.combat_setup(owner, hp=0.25, defense=1)
        self.combat_setup(durable, hp=4, defense=6)
        self.combat_setup(unsafe, hp=4, defense=3)
        self.combat_setup(threat, hp=0.75, defense=3)
        owner.normal_move_actions_used = owner.normal_move_actions_per_turn()
        threat.base_stats.attack = 6
        threat.cannot_move = threat.cannot_use_skills = True
        durable.base_stats.attack, durable.base_stats.attack_range = 5, 2

        gale = owner.get_skill(self.code)
        self.assertEqual({unit.unit_id for unit in gale.allies(board, owner)},
                         {durable.unit_id, unsafe.unit_id})
        self.assertTrue(all(not board.effect_units_at_cells(pattern) for pattern in gale.patterns(board, owner)))
        self.assertFalse(board.unit_target_in_range_and_line(threat, owner, threat.targeting_range()))
        self.assertIn(owner.unit_id, board.basic_attack_target_ids_for_payload(threat))
        self.assertGreater(board.distance_between_units(durable, threat),
                           durable.normal_move_distance() + durable.targeting_range())
        east = [(x, 5) for x in range(6, 11)]
        manual = self.gale(owner, durable, east)
        wrong = self.gale(owner, unsafe, east)
        self.save_board(board, owner, '30单位；八方向暴风均无受体，能换走必死的贝斯特罗里并换耐打友军入位。')

        def swap(world, action):
            actor = world.get_unit(owner.unit_id)
            before = {unit.unit_id: (unit.current_hp, unit.total_shields()) for unit in world.all_units()}
            self.assertEqual(action.get('skill_code'), self.code)
            queued = world.build_queued_action(action)
            self.assertEqual(queued.target_unit_ids, [])
            partner = world.get_unit(queued.payload['gladiator_ally_id'])
            previous = partner.position
            self.play(world, action)
            self.assertEqual((actor.position, partner.position), (previous, self.origin))
            self.assertEqual({unit.unit_id: (unit.current_hp, unit.total_shields()) for unit in world.all_units()},
                             before)
            self.assertEqual((actor.current_mana, actor.max_mana(), actor.get_skill(self.code).uses_this_battle),
                             (0, 4, 1))
            return partner

        def loses_owner(world, action=None):
            actor, attacker = (world.get_unit(unit.unit_id) for unit in (owner, threat))
            if action is not None:
                self.assertEqual(swap(world, action).unit_id, unsafe.unit_id)
            self.advance(world, attacker)
            reply = self.attack(attacker, actor)
            self.play(world, reply)
            self.assertNotIn(actor.unit_id, world.units)
            self.assertEqual(attacker.current_hp, 0.75)
            return dict(reply=reply, rescued=False, threats_defeated=0)

        def rescued(world, action):
            actor, attacker = (world.get_unit(unit.unit_id) for unit in (owner, threat))
            shield = swap(world, action)
            self.assertEqual(shield.unit_id, durable.unit_id)
            self.advance(world, attacker)
            with self.assertRaises(core.ActionError):
                world.perform_action(self.attack(attacker, actor))
            reply = self.attack(attacker, shield)
            self.play(world, reply)
            self.assertEqual((actor.current_hp, shield.current_hp, attacker.current_hp), (0.25, 3.5, 0.75))
            self.advance(world, shield)
            self.play(world, dict(type='move', unit_id=shield.unit_id, x=5, y=6))
            self.assertEqual(shield.position, core.Position(5, 6))
            followup = self.attack(shield, attacker)
            self.play(world, followup)
            self.assertNotIn(attacker.unit_id, world.units)
            return dict(reply=reply, followup=followup, rescued=True, threats_defeated=1,
                        owner_hp=actor.current_hp, ally_hp=shield.current_hp)

        proven = rescued(board, manual)
        skipped = loses_owner(self.restore())
        mispositioned = loses_owner(self.restore(), wrong)
        live = self.restore()
        actor = live.get_unit(owner.unit_id)
        actual_units = len(live.all_units())
        chosen, sample, count = JeraTravelAudit.standard_choice(live, actor)
        outcome = dict(manual=manual, manual_result=proven, skip_result=skipped,
                       wrong_partner=wrong, wrong_result=mispositioned, standard_choice=chosen)
        atomic_json(Path('outcome.json'), outcome)
        self.assertIsNotNone(chosen)
        self.assertGreater(count, 0)
        result = rescued(live, chosen)
        atomic_json(Path('outcome.json'), outcome | dict(standard_result=result))
        self.assertEqual(result, proven)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=count, choice=chosen, samples_wall_cpu_ms=[sample],
                    verified_components=[self.code], selection='空线只换位即避开致命普攻并让厚守友军接力'))
