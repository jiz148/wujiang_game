"""R187's observed conditional Sword bond, formal choice, and live control."""

from pathlib import Path
from types import SimpleNamespace

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import SynergyField, SynergyStatus, synergy_counts
from wujiang.tools.ai_stress import atomic_json


class DemonLeaderSwordBondAudit(MirrorCommonAudit):
    bond_code = 'chess_synergy_pierce'

    def signed_sword_board(self):
        actor = create_hero('excel_r187', 1)
        swords = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        first, second, north, outside, controller = (create_hero(code, 2) for code in (
            'bard', 'bard', 'bard', 'bard', 'excel_r078'))
        placed = [(actor, 5, 5), (first, 6, 5), (second, 7, 5), (north, 5, 3),
                  (outside, 8, 5), (controller, 5, 8)]
        placed.extend((unit, 2 + 3 * i, 9) for i, unit in enumerate(swords))
        board = self.make_board(placed, (actor, controller, outside))

        self.assertEqual((actor.role, [unit.role for unit in swords]), ('勇者', ['剑士'] * 3))
        members = [SimpleNamespace(code=unit.hero_code) for unit in (actor, *swords)]
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'race', 'attribute')}
                for unit in (actor, *swords)}

        def sword_bond(roster):
            return next(row for row in synergy_counts(roster, tags)
                        if (row['category'], row['name']) == ('role', '剑士'))

        below, active = sword_bond(members[:-1]), sword_bond(members)
        self.assertEqual((below['count'], below['tier'], active['count'], active['tier']), (2, 0, 3, 1))
        self.assertNotIn(self.bond_code, actor.skill_map())
        field = SynergyField({1: [active]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(self.bond_code, actor.skill_map())
        self.assertNotIn('pierce', actor.skill_map())
        self.assertNotIn(self.bond_code, first.skill_map())
        self.assertTrue(all(self.bond_code in sword.skill_map() for sword in swords))

        actor.current_mana = 0
        actor.cannot_move = True
        actor.attacks_used = actor.attack_actions_per_turn()
        controller.current_mana = 1
        for target in (first, second, north):
            target.current_mana, target.current_hp, target.base_stats.defense = 0, 0.75, 3
        exclusion_hp = outside.current_hp
        self.play(board, self.skill(actor, 'pandemonium'))
        self.assertEqual((actor.current_mana, actor.get_skill('pandemonium').uses_this_battle, actor.stat('attack')), (0, 1, 4))
        return board, actor, first, second, north, outside, controller, exclusion_hp

    def three_sword_allies_grant_a_free_pierce_that_standard_uses_on_two_targets(self):
        board, actor, first, second, north, outside, _, exclusion_hp = self.signed_sword_board()
        code = self.bond_code
        good = self.skill(actor, code, cells=[first.position.to_dict(), second.position.to_dict()])
        lesser = self.skill(actor, code, cells=[north.position.to_dict(), core.Position(5, 4).to_dict()])
        self.assertTrue(actor.get_skill(code).can_use(board, actor, lesser)[0])
        self.assertEqual(board.build_queued_action(lesser).target_unit_ids, [north.unit_id])
        self.assertEqual(len(board.all_units()), 30)

        def resolve(world, choice):
            owner = world.get_unit(actor.unit_id)
            skill = owner.get_skill(code)
            survivor = world.get_unit(outside.unit_id)
            self.assertEqual((choice['skill_code'], skill.mana_cost, skill.max_uses_per_turn), (code, 0, 1))
            self.assertCountEqual(world.build_queued_action(choice).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, choice)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((owner.current_mana, skill.uses_this_turn, survivor.current_hp,
                              world.get_unit(north.unit_id).current_hp), (0, 1, exclusion_hp, 0.75))
            with self.assertRaises(core.ActionError):
                world.perform_action(lesser)
            self.advance(world, owner)
            self.assertTrue(skill.can_use(world, owner, lesser)[0])
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 0))
            self.play(world, lesser)
            self.assertNotIn(north.unit_id, world.units)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 1))
            return dict(defeated=[first.unit_id, second.unit_id], outside_hp=survivor.current_hp,
                        renewed=True, mana=owner.current_mana)

        self.compare(board, actor, '30单位，三位已确认剑士，首领已开万魔殿，东线实击破两敌而北线只能击破一敌。', good, resolve)

    def real_control_preserves_the_bond_source_and_explicit_loss_removes_the_action(self):
        board, actor, first, second, _, _, controller, _ = self.signed_sword_board()
        code = self.bond_code
        original_slot = board.unit_turn_slot_id(actor)
        cast = self.skill(controller, 'soul_control', target_unit_id=actor.unit_id)
        previously_legal = self.skill(actor, code, cells=[first.position.to_dict(), second.position.to_dict()])
        self.assertTrue(actor.get_skill(code).can_use(board, actor, previously_legal)[0])
        self.save_board(board, actor, '开局剑士羁绊有效；对方实际操纵首领，检查原赞助方，再正式移除授技状态。')
        self.advance(board, controller)
        mana_before = controller.current_mana
        self.play(board, cast)
        self.assertEqual((actor.player_id, controller.current_mana, board.unit_turn_slot_id(actor)),
                         (2, mana_before - 1, original_slot))
        self.assertTrue(actor.has_status('操纵'))
        granted = next(status for status in actor.statuses if isinstance(status, SynergyStatus)
                       and (status.category, status.key) == ('role', '剑士'))
        self.assertEqual((granted.sponsor_side, granted.tier, actor.get_skill(code).mana_cost), (1, 1, 0))
        self.advance(board, actor)
        self.assertTrue(actor.get_skill(code).can_use(board, actor, previously_legal)[0])
        actor.remove_status(granted, board)
        self.assertNotIn(code, actor.skill_map())
        with self.assertRaises(core.ActionError):
            board.perform_action(previously_legal)
        self.assertEqual((first.current_hp, second.current_hp, actor.current_mana), (0.75, 0.75, 0))
        atomic_json(Path('outcome.json'), dict(control=cast, prior_sponsor=granted.sponsor_side,
                    controlled_player=actor.player_id, preserved_slot=original_slot,
                    grant_removed=True, rejected_action=previously_legal))
