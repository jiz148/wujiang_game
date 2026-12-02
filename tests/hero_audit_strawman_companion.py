"""R189's real R061-granted Companion Travel on a signed 30-unit opportunity."""
from pathlib import Path

from hero_audit_jera_travel import JeraTravelAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class StrawmanCompanionAudit(JeraTravelAudit):
    def standard_uses_the_farther_companion_landing_and_its_real_hit_refunds_mana(self):
        actor, donor, opposing_donor, victim, hunter = (
            create_hero(code, side) for code, side in (
                ('excel_r189', 1), ('excel_r061', 1), ('excel_r061', 2), ('bard', 2), ('bard', 2)))
        self.assertNotIn(self.travel_code, actor.skill_map())
        pieces = (actor, donor, opposing_donor, victim, hunter)
        board = self.make_board([(actor, 0, 4), (donor, 7, 4), (opposing_donor, 1, 0),
                                 (victim, 9, 4), (hunter, 7, 1)],
                                (actor, hunter, donor, opposing_donor, victim))
        for unit in board.all_units():
            unit.current_mana = 0
            if unit not in pieces:
                unit.cannot_attack = True
        actor.get_skill('corn_bomb').cooldown_remaining = 3
        self.play(board, self.skill(actor, 'harvest_autumn'))
        self.assertEqual((actor.stat('attack'), actor.targeting_range(), actor.current_mana), (3, 1, 0))
        far, near = core.Position(8, 4), core.Position(6, 4)
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(donor.position)
                                   if cell not in (far, near))
        victim.current_hp, victim.base_stats.defense = 0.75, 2
        donor.current_hp = 0.25
        hunter.base_stats.attack, hunter.base_stats.attack_range = 12, 3
        self.assertNotIn(self.travel_code, donor.skill_map())
        self.assertIn(self.travel_code, actor.skill_map())
        self.assertEqual(len(board.all_units()), 30)

        def travel(anchor, destination):
            return self.skill(actor, self.travel_code, target_unit_id=anchor.unit_id,
                              dest_x=destination.x, dest_y=destination.y)

        forward, back = travel(donor, far), travel(donor, near)
        strike = self.attack(actor, victim)
        self.assertEqual(board.distance_between_units(actor, donor), 7)
        with self.assertRaises(core.ActionError):
            board.perform_action(forward)
        self.assertEqual(actor.get_skill(self.travel_code).uses_this_turn, 0)
        self.play(board, self.walk(actor, core.Position(1, 4)))
        self.assertEqual((actor.normal_move_actions_used, board.distance_between_units(actor, donor)), (1, 6))
        self.assertTrue(board.unit_target_in_range_and_line(actor, opposing_donor, 6))
        preview = next(item['preview'] for item in board.action_snapshot_for(actor)['actions']
                       if item['code'] == self.travel_code)
        self.assertEqual((preview['selection']['mode'], preview['target_unit_ids']),
                         ('unit_then_destination', [donor.unit_id]))
        self.assertCountEqual(preview['destinations_by_target'][donor.unit_id], [near.to_dict(), far.to_dict()])
        for rejected in (travel(opposing_donor, core.Position(2, 0)), travel(donor, donor.position),
                         travel(donor, core.Position(7, 3)), strike):
            with self.assertRaises(core.ActionError):
                board.perform_action(rejected)
        self.save_board(board, actor, '30单位。已真实丰收、范1，普移已使用。东侧较远落点能接普攻击破并回魔，西侧较近落点够不到。')
        alternative = self.restore()
        self.play(alternative, back)
        alternative_actor = alternative.get_unit(actor.unit_id)
        self.assertEqual((alternative_actor.position, alternative_actor.current_mana), (near, 0))
        with self.assertRaises(core.ActionError):
            alternative.perform_action(strike)
        self.assertEqual(alternative.get_unit(victim.unit_id).current_hp, 0.75)

        def resolve(world, chosen, *, automatic):
            owner, anchor, enemy = (world.get_unit(unit.unit_id) for unit in (actor, donor, hunter))
            grant = owner.get_skill(self.travel_code)
            self.assertEqual((chosen.get('skill_code'), chosen.get('target_unit_id')), (self.travel_code, anchor.unit_id))
            self.play(world, chosen)
            self.assertEqual((owner.position, owner.current_mana, owner.normal_move_actions_used,
                              owner.normal_move_steps_used, grant.uses_this_turn), (far, 0, 1, 1, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            self.assertIn(victim.unit_id, world.basic_attack_target_ids_for_payload(owner))
            follow = self.standard_choice(world, owner)[0] if automatic else strike
            self.assertIsNotNone(follow)
            self.assertEqual((follow.get('type'), follow.get('target_unit_id')), ('attack', victim.unit_id))
            self.play(world, follow)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual((owner.current_mana, owner.attacks_used), (1, 1))
            self.advance(world, owner)
            self.assertEqual(grant.uses_this_turn, 0)
            self.play(world, back)
            self.assertEqual((owner.position, owner.current_mana, owner.normal_move_actions_used,
                              grant.uses_this_turn), (near, 1, 0, 1))
            self.advance(world, enemy)
            self.play(world, self.attack(enemy, anchor))
            self.assertNotIn(anchor.unit_id, world.units)
            self.assertFalse(grant.choices(world, owner))
            self.advance(world, owner)
            self.assertNotIn(self.travel_code, owner.skill_map())
            with self.assertRaises(core.ActionError):
                world.perform_action(forward)
            self.assertEqual((owner.position, owner.current_mana), (near, 1))
            return dict(landing=far.to_dict(), farther_distance=7, shorter_distance=5,
                        follow=dict(type=follow['type'], target_unit_id=follow['target_unit_id']), actual_refund=1, defeated=victim.unit_id, grant_ended=True)

        hand = resolve(board, forward, automatic=False)
        standard = self.restore()
        chosen, elapsed, candidates = self.standard_choice(standard, standard.get_unit(actor.unit_id))
        atomic_json(Path('outcome.json'), dict(manual=forward, control=hand, standard_choice=chosen))
        self.assertIsNotNone(chosen)
        self.assertGreater(candidates, 0)
        result = resolve(standard, chosen, automatic=True)
        self.assertEqual(result, hand)
        atomic_json(Path('outcome.json'), dict(manual=forward, control=hand, standard_choice=chosen, standard=result))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=candidates, verified_components=[self.travel_code], choice=chosen,
                    samples_wall_cpu_ms=[elapsed], selection='标准AI到达较远同伴落点，再实际普攻击破并回魔'))
