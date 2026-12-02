"""R191 zero-cost Sword bond on a signed 30-unit opportunity."""

from pathlib import Path
from types import SimpleNamespace

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts
from wujiang.tools.ai_stress import atomic_json


class LaquariSwordBondAudit(MirrorCommonAudit):
    bond = 'chess_synergy_pierce'

    def third_sword_grants_an_independent_free_pierce_that_standard_uses_to_defeat_two(self):
        owner, first_sword, second_sword = [create_hero(code, 1) for code in ('excel_r191', 'excel_r041', 'excel_r047')]
        first, second, foil = [create_hero('bard', 2) for _ in range(3)]
        board = self.make_board([(owner, 5, 5), (first, 6, 5), (second, 7, 5), (foil, 5, 4),
                                (first_sword, 3, 9), (second_sword, 7, 9)], (owner, foil))
        roster = (first_sword, second_sword, owner)
        self.assertEqual([unit.role for unit in roster], ['剑士'] * 3)
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'race', 'attribute')} for unit in roster}
        members = [SimpleNamespace(code=unit.hero_code) for unit in roster]

        def swords(team):
            return next(row for row in synergy_counts(team, tags) if (row['category'], row['name']) == ('role', '剑士'))

        below, active = swords(members[:2]), swords(members)
        self.assertEqual((below['count'], below['tier'], active['count'], active['tier']), (2, 0, 3, 1))
        self.assertNotIn(self.bond, owner.skill_map())
        field = SynergyField({1: [active]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertTrue(all(self.bond in unit.skill_map() for unit in roster))
        self.assertNotIn(self.bond, foil.skill_map())
        owner.current_mana = 0
        owner.cannot_move = True
        claw = owner.get_skill('gladiator_claw')
        claw.sync_turn_scope(board)
        claw.uses_this_turn = 1
        self.assertFalse(claw.can_use(board, owner)[0])
        for target in (first, second, foil):
            target.current_mana, target.base_stats.defense = 0, 4
        first.current_hp = second.current_hp = 0.25
        foil.current_hp, foil.max_health, foil.shields = 4, 4, 1
        native, free = owner.get_skill('pierce'), owner.get_skill(self.bond)
        self.assertEqual((free.name, free.mana_cost, free.max_uses_per_turn, native.mana_cost, native.max_uses_per_turn),
                         ('穿刺（剑士羁绊）', 0, 1, 1.5, 2))
        east = [dict(x=x, y=5) for x in (6, 7)]
        north = [dict(x=5, y=y) for y in (4, 3)]
        control = self.skill(owner, self.bond, cells=east)
        alternative = self.skill(owner, self.bond, cells=north)
        paid = self.skill(owner, 'pierce', cells=north)
        self.assertFalse(native.can_use(board, owner, self.skill(owner, 'pierce', cells=east))[0])
        self.assertTrue(free.can_use(board, owner, alternative)[0])
        self.assertEqual(board.build_queued_action(alternative).target_unit_ids, [foil.unit_id])
        self.save_board(board, owner, '30单位。拉克艾鲁是第三名剑士，0魔且力爪本轮已用，东线双杀优于北线只破盾。')

        def settle(world, action):
            actor, witness = world.get_unit(owner.unit_id), world.get_unit(foil.unit_id)
            grant, base = actor.get_skill(self.bond), actor.get_skill('pierce')
            self.assertEqual(action.get('skill_code'), self.bond)
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((actor.current_mana, grant.uses_this_turn, base.uses_this_turn), (0, 1, 0))
            with self.assertRaises(ActionError):
                world.perform_action(alternative)
            actor.gain_mana(1.5)
            self.play(world, paid)
            self.assertEqual((actor.current_mana, grant.uses_this_turn, base.uses_this_turn,
                              witness.current_hp, witness.total_shields()), (0, 1, 1, 4, 0))
            self.advance(world, actor)
            mana = actor.current_mana
            self.assertTrue(grant.can_use(world, actor, alternative)[0])
            self.play(world, alternative)
            self.assertEqual((actor.current_mana, grant.uses_this_turn, base.uses_this_turn, witness.current_hp),
                             (mana, 1, 0, 3.5))
            return dict(defeated=[first.unit_id, second.unit_id], paid_mana=1.5, next_own_free_hit=0.5)

        control_result = settle(board, control)
        actual = self.restore()
        action, sample, count = JeraTravelAudit.standard_choice(actual, actual.get_unit(owner.unit_id))
        out = dict(manual_choice=control, manual=control_result, standard_choice=action)
        atomic_json(Path('outcome.json'), out)
        self.assertIsNotNone(action)
        self.assertGreater(count, 0)
        actual_result = settle(actual, action)
        self.assertEqual(actual_result, control_result)
        atomic_json(Path('outcome.json'), out | dict(standard=actual_result))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=count, choice=action, samples_wall_cpu_ms=[sample],
                    verified_components=[self.bond], selection='真实羁绊下的第三剑士用独立免费穿刺双杀'))
