"""R206 standard must use a real free team sword grant instead of equivalent paid Pierce."""

from types import SimpleNamespace

from hero_audit_counter_boxer_choices import CounterBoxerChoices, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class CounterBoxerSword(CounterBoxerChoices):
    def standard_chooses_free_sword_grant_and_preserves_mana_for_real_protection(self):
        owner = create_hero('excel_r206', 1)
        swords = [create_hero('excel_r' + code, 1) for code in ('041', '047', '055')]
        near, far, shielded, ranged = [create_hero('bard', 2) for _ in range(4)]
        ally_one, ally_two = [create_hero('bard', 1) for _ in range(2)]
        pieces = [(owner, 5, 5), (near, 4, 5), (far, 3, 5), (shielded, 5, 7), (ranged, 9, 5),
                  (ally_one, 5, 4), (ally_two, 6, 6)]
        pieces.extend((member, 10 + index * 2, 8) for index, member in enumerate(swords))
        board = self.board(pieces, (owner, ranged, shielded, near, far))
        native, grant = 'pierce', 'chess_synergy_pierce'
        self.assertEqual(owner.role, '勇者')
        self.assertIn(native, owner.skill_map())
        self.assertNotIn(grant, owner.skill_map())
        team = [owner, *swords]
        catalog = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')} for unit in team}
        members = [SimpleNamespace(code=unit.hero_code) for unit in team]

        def entry(available):
            return next(row for row in synergy_counts(available, catalog)
                        if (row['category'], row['name']) == ('role', '剑士'))

        below, active = entry(members[:-1]), entry(members)
        self.assertEqual((below['tier'], below['count'], active['tier'], active['count']), (0, 2, 1, 3))
        field = SynergyField({1: [active]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertNotIn(grant, near.skill_map())
        self.assertEqual((owner.get_skill(native).mana_cost, owner.get_skill(grant).mana_cost,
                          owner.get_skill(grant).max_uses_per_turn), (1.5, 0, 1))

        owner.current_hp, owner.current_mana, owner.cannot_move = 0.25, 1.5, True
        for unit in (near, far, shielded, ranged, ally_one, ally_two):
            unit.current_mana = 0
            unit.base_stats.defense = 4
        for unit in (near, far, ally_one, ally_two):
            unit.current_hp = 0.25
        near.physical_immunity = far.physical_immunity = True
        shielded.current_hp = shielded.max_health = 4
        shielded.shields = 1
        ranged.current_hp = ranged.max_health = 5
        ranged.base_stats.attack, ranged.base_stats.attack_range = 8, 4
        west = [unit.position.to_dict() for unit in (near, far)]
        south = [dict(x=5, y=6), shielded.position.to_dict()]
        free = self.skill(owner, grant, cells=west)
        paid = self.skill(owner, native, cells=west)
        free_repeat = self.skill(owner, grant, cells=south)
        paid_other = self.skill(owner, native, cells=south)
        incoming = self.strike(ranged, owner)
        protection = self.reaction(owner, 'protection') | dict(target_unit_ids=[owner.unit_id])
        for command in (free, paid):
            self.assertCountEqual(board.build_queued_action(command).target_unit_ids, [near.unit_id, far.unit_id])
        self.save_board(board, owner, '三个其他真剑士。付费与免费西向穿刺都可实际双杀，只有0费留魔挡下一次远射。')

        def double_kill(world, action, skill_code, remainder):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('unit_id')),
                             ('skill', skill_code, source.unit_id))
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (near, far)))
            self.assertEqual((source.current_mana, source.current_hp, source.attacks_used), (remainder, 0.25, 0))
            self.assertEqual((source.get_skill(grant).uses_this_turn, source.get_skill(native).uses_this_turn),
                             (1, 0) if skill_code == grant else (0, 1))
            return source

        paid_only = self.restore()
        double_kill(paid_only, paid, native, 0)
        self.advance(paid_only, paid_only.get_unit(ranged.unit_id))
        self.play(paid_only, incoming)
        self.assertNotIn(owner.unit_id, paid_only.units)

        clocks = self.restore()
        caster = double_kill(clocks, free, grant, 1.5)
        with self.assertRaises(core.ActionError):
            clocks.perform_action(free_repeat)
        self.play(clocks, paid_other)
        defender = clocks.get_unit(shielded.unit_id)
        self.assertEqual((caster.current_mana, caster.get_skill(grant).uses_this_turn,
                          caster.get_skill(native).uses_this_turn, defender.current_hp, defender.total_shields()),
                         (0, 1, 1, 4, 0))

        def finish(world, command):
            source = double_kill(world, command, grant, 1.5)
            self.advance(world, world.get_unit(ranged.unit_id))
            world.perform_action(incoming)
            self.assertEqual(world.pending_chain.current_unit_id(), source.unit_id)
            self.play(world, protection)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 0.5, 1))
            self.advance(world, source)
            self.assertTrue(source.get_skill(grant).can_use(world, source, free_repeat)[0])
            return dict(kills=2, retained_for_reaction=1.5, paid_protection=True, paid_and_free_counters_independent=True,
                        next_own_free_renewed=True)

        expected = finish(board, free)
        trial = self.restore()
        observed = []
        with prediction_observer(observed.append):
            selected = self.choose(trial)
        rows = [row for report in observed for row in report['candidates'] if row['actor'] == owner.unit_id]
        choices = [entry for entry in rows[-1]['actions'] if entry['payload'].get('skill_code') in (native, grant)]
        self.evidence(manual=free, manual_result=expected, paid_control_defeated_boxer=True,
                      standard=selected, compared_standard_candidates=choices, bond=active)
        actual = finish(trial, selected)
        self.assertEqual(actual, expected)
        self.evidence(manual=free, manual_result=expected, paid_control_defeated_boxer=True,
                      standard=selected, actual=actual, compared_standard_candidates=choices, bond=active)
