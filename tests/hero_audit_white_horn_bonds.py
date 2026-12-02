"""R190 sword-bond rules and standard choice on a signed compact board."""

from pathlib import Path
from types import SimpleNamespace

from hero_audit_white_horn_traits import WhiteHornTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts
from wujiang.tools.ai_stress import atomic_json


class WhiteHornSwordBondAudit(WhiteHornTraitsAudit):
    bond = 'chess_synergy_pierce'

    def three_swords_grant_an_independent_free_pierce_on_the_large_body(self):
        actor, sword_one, sword_two = [create_hero(code, 1) for code in ('excel_r190', 'excel_r041', 'excel_r047')]
        first, second, shielded = [create_hero('bard', 2) for _ in range(3)]
        board = self.make_board([(actor, 4, 5), (first, 6, 5), (second, 7, 5), (shielded, 4, 4),
                                (sword_one, 3, 9), (sword_two, 7, 9)], (actor, shielded))
        roster = (actor, sword_one, sword_two)
        self.assertEqual([unit.role for unit in roster], ['剑士'] * 3)
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'race', 'attribute')}
                for unit in roster}
        members = [SimpleNamespace(code=unit.hero_code) for unit in roster]

        def sword_row(team):
            return next(row for row in synergy_counts(team, tags)
                        if (row['category'], row['name']) == ('role', '剑士'))

        inactive, active = sword_row(members[1:]), sword_row(members)
        self.assertEqual((inactive['count'], inactive['tier'], active['count'], active['tier']), (2, 0, 3, 1))
        self.assertNotIn(self.bond, actor.skill_map())
        field = SynergyField({1: [active]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertTrue(all(self.bond in unit.skill_map() for unit in roster))
        self.assertNotIn(self.bond, shielded.skill_map())
        self.spend_specials(board, actor)
        actor.current_mana, actor.current_hp, actor.max_health = 0, 1, 4
        actor.cannot_move = True
        for foe in (first, second, shielded):
            foe.current_mana, foe.base_stats.defense = 0, 1
        first.current_hp = second.current_hp = 0.25
        shielded.current_hp, shielded.max_health, shielded.shields = 4, 4, 1
        paid = actor.get_skill('pierce')
        grant = actor.get_skill(self.bond)
        self.assertEqual((paid.mana_cost, paid.max_uses_per_turn, grant.mana_cost, grant.max_uses_per_turn), (1.5, 2, 0, 1))
        double_cells = [dict(x=x, y=5) for x in (6, 7)]
        foil_cells = [dict(x=4, y=y) for y in (3, 4)]
        control = self.skill(actor, self.bond, cells=double_cells)
        alternative = self.skill(actor, self.bond, cells=foil_cells)
        paid_alternative = self.skill(actor, 'pierce', cells=foil_cells)
        self.assertFalse(paid.can_use(board, actor, self.skill(actor, 'pierce', cells=double_cells))[0])
        self.assertTrue(grant.can_use(board, actor, alternative)[0])
        self.assertEqual(board.build_queued_action(alternative).target_unit_ids, [shielded.unit_id])

        def settle(world, action, *, automatic):
            owner, foil = world.get_unit(actor.unit_id), world.get_unit(shielded.unit_id)
            free, native = owner.get_skill(self.bond), owner.get_skill('pierce')
            self.assertEqual(action.get('skill_code'), self.bond)
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((owner.current_mana, free.uses_this_turn, native.uses_this_turn,
                              owner.current_hp, owner.stat('defense')), (0, 1, 0, 1.5, 6))
            with self.assertRaises(core.ActionError):
                world.perform_action(alternative)
            owner.gain_mana(1.5)
            self.play(world, paid_alternative)
            self.assertEqual((owner.current_mana, free.uses_this_turn, native.uses_this_turn,
                              foil.current_hp, foil.total_shields()), (0, 1, 1, 4, 0))
            self.advance(world, owner)
            mana_before = owner.current_mana
            self.assertTrue(free.can_use(world, owner, alternative)[0])
            self.play(world, alternative)
            self.assertEqual((owner.current_mana, free.uses_this_turn, native.uses_this_turn, foil.current_hp),
                             (mana_before, 1, 0, 3.5))
            return dict(defeated=[first.unit_id, second.unit_id], same_turn_free_rejected=True,
                        independently_paid=True, next_turn_free_hp=foil.current_hp)

        selected, sample, count = self.compare_native(board, actor,
            '30单位，白角龙自己与另外两名原装剑士构成三剑羁绊；零魔双杀与单目标有盾线可选。',
            control, settle)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=count, choice=selected, samples_wall_cpu_ms=[sample],
                    verified_components=[self.bond], selection='标准选择羁绊免费穿刺双杀，与付费原生穿刺独立'))
