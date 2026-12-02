"""R193 Light Wall and natural mana through real actions and handoffs."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SektoruDefensesAudit(MirrorCommonAudit):
    @staticmethod
    def light_wall(caster, *recipients):
        return dict(type='chain_react', unit_id=caster.unit_id, action_code='light_wall',
                    target_unit_ids=[unit.unit_id for unit in recipients])

    @staticmethod
    def attack_command(attacker, target):
        return dict(type='attack', unit_id=attacker.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def light_wall_options(board, caster):
        return board.reaction_snapshot_for(caster)['actions']

    def standard_light_wall_protects_actual_recipients_and_pays_each(self):
        caster, first, second, enemy, bystander = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('elite_soldier', 1), ('elite_soldier', 1),
            ('excel_r164', 2), ('elite_soldier', 1)))
        board = self.make_board([(caster, 5, 3), (first, 5, 4), (second, 6, 4),
                                 (enemy, 7, 4), (bystander, 4, 4)], (enemy, caster, first))
        for ally in (first, second, bystander):
            ally.current_hp, ally.current_mana, ally.shields = 0.25, 0, 0
        caster.current_mana, enemy.current_mana, enemy.base_stats.attack = 3, 1.5, 10
        incoming = self.skill(enemy, 'pierce', cells=[dict(x=x, y=4) for x in (6, 5)])
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), caster.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids,
                              [first.unit_id, second.unit_id])
        self.assertEqual(caster.get_skill('light_wall').chain_speed, 2)
        manual = self.light_wall(caster, first, second)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.light_wall(caster, first, bystander))
        self.assertEqual((caster.current_mana, caster.get_skill('light_wall').uses_this_battle), (3, 0))
        self.save_board(board, caster, '30单位。真实敌方穿刺会击破两名友军，光墙可以分别保全两人。')

        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(first.unit_id, skipped.units)
        self.assertNotIn(second.unit_id, skipped.units)
        self.assertEqual(skipped.get_unit(bystander.unit_id).current_hp, 0.25)

        def protect(world, command):
            mage, a, b, unaffected, source = (world.get_unit(u.unit_id)
                                               for u in (caster, first, second, bystander, enemy))
            light_wall = mage.get_skill('light_wall')
            self.assertEqual(command['action_code'], 'light_wall')
            self.assertCountEqual(command['target_unit_ids'], [a.unit_id, b.unit_id])
            self.play(world, command)
            after_area = (mage.current_mana, light_wall.uses_this_battle,
                          tuple((unit.current_hp, unit.total_shields()) for unit in (a, b, unaffected)))
            self.assertEqual(after_area, (1, 1, ((0.25, 0), (0.25, 0), (0.25, 0))))
            self.assertIs(world.current_turn_unit(), source)
            followup = self.attack_command(source, b)
            world.perform_action(followup)
            self.assertEqual(world.pending_chain.current_unit_id(), mage.unit_id)
            self.assertIn('light_wall', [option['action_code'] for option in self.light_wall_options(world, mage)])
            self.play(world, self.light_wall(mage, b))
            after_followup = (mage.current_mana, light_wall.uses_this_battle, light_wall.uses_this_turn,
                              b.current_hp, b.total_shields(), source.attacks_used)
            self.assertEqual(after_followup, (0, 2, 2, 0.25, 0, 1))
            return dict(area=after_area, followup=followup, after_followup=after_followup)

        expected = protect(board, manual)
        world = self.restore()
        mage = world.get_unit(caster.unit_id)
        options = self.light_wall_options(world, mage)
        actual_units = len(world.all_units())
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(world, mage, options, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        record = dict(incoming=incoming, manual=manual, standard=chosen, manual_result=expected)
        atomic_json(Path('outcome.json'), record)
        self.assertIsNotNone(chosen)
        actual = protect(world, chosen)
        self.assertEqual(actual, expected)
        atomic_json(Path('outcome.json'), record | dict(standard_result=actual))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    candidates=len(options), seed=self.audit_spec['seed'], choice=chosen,
                    verified_components=['light_wall'], samples_wall_cpu_ms=[sample],
                    selection='穿刺真实连锁，标准光墙为两名实际受体各挡一击'))

    def standard_saves_the_mana_when_light_wall_only_prevents_a_minor_hit(self):
        caster, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('elite_soldier', 1), ('bard', 2)))
        board = self.make_board([(caster, 4, 5), (ally, 7, 5), (enemy, 7, 4)],
                                (enemy, caster, ally))
        caster.current_mana = 1
        ally.max_health, ally.current_hp, ally.shields, ally.base_stats.defense = 3, 3, 0, 3
        enemy.base_stats.attack = 1
        incoming = self.attack_command(enemy, ally)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), caster.unit_id)
        self.assertIn('light_wall', [option['action_code'] for option in self.light_wall_options(board, caster)])
        self.save_board(board, caster, '30单位，三格边缘的满血盟友面对轻微普攻，可实际选择光墙。')
        manual = self.light_wall(caster, ally)
        self.play(board, manual)
        self.assertEqual((caster.current_mana, ally.current_hp, ally.total_shields()), (0, 3, 0))

        skipped = self.restore()
        self.settle(skipped)
        skip_result = (skipped.get_unit(caster.unit_id).current_mana, skipped.get_unit(ally.unit_id).current_hp)
        self.assertEqual(skip_result, (1, 2.875))

        live = self.restore()
        mage, target = (live.get_unit(unit.unit_id) for unit in (caster, ally))
        options = self.light_wall_options(live, mage)
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(live, mage, options, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        if chosen is not None:
            live.perform_action(chosen)
        self.settle(live)
        actual = (mage.current_mana, target.current_hp)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, shield=manual, shield_result=[0, 3],
                    skip_result=skip_result, standard=chosen, standard_result=actual))
        self.assertIsNone(chosen)
        self.assertEqual(actual, skip_result)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(live.all_units()),
                    candidates=len(options), seed=self.audit_spec['seed'], choice=chosen,
                    verified_components=['light_wall'], samples_wall_cpu_ms=[sample],
                    selection='范边界内能挡一次轻伤，标准实际保留1魔'))

    def light_wall_rejects_invalid_targets_and_an_unused_shield_expires(self):
        for x, y, mana in ((8, 5, 1), (6, 6, 1), (7, 5, 0.5)):
            caster, ally, enemy = (create_hero(code, side) for code, side in (
                ('excel_r193', 1), ('elite_soldier', 1), ('bard', 2)))
            board = self.make_board([(caster, 4, 5), (ally, x, y), (enemy, x, y - 1)], (enemy, caster))
            caster.current_mana, ally.current_hp, ally.shields, enemy.base_stats.attack = mana, 0.25, 0, 10
            board.perform_action(self.attack_command(enemy, ally))
            self.assertNotIn('light_wall', [option['action_code'] for option in self.light_wall_options(board, caster)])
            self.settle(board)
            self.assertEqual(caster.current_mana, mana)
            self.assertNotIn(ally.unit_id, board.units)

        caster, enemy = create_hero('excel_r193', 1), create_hero('bard', 2)
        board = self.make_board([(caster, 4, 5), (enemy, 5, 5)], (enemy, caster))
        caster.current_hp, caster.current_mana, caster.shields, enemy.base_stats.attack = 0.25, 1, 0, 10
        board.perform_action(self.attack_command(enemy, caster))
        self.assertEqual(board.pending_chain.current_unit_id(), caster.unit_id)
        self.play(board, self.light_wall(caster, caster))
        self.assertEqual((caster.current_hp, caster.current_mana, caster.total_shields()), (0.25, 0, 0))

        caster, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('excel_r164', 1), ('excel_r165', 2)))
        board = self.make_board([(caster, 5, 5), (ally, 8, 5), (enemy, 10, 5)], (enemy, caster, ally))
        caster.current_mana, ally.current_mana, enemy.current_mana, ally.shields = 1, 1, 2, 0
        incoming = self.skill(enemy, 'remote_dragon_breath',
                              cells=[dict(x=x, y=y) for x in (8, 9) for y in (5, 6)])
        board.perform_action(incoming)
        wall = self.light_wall(caster, ally)
        evasion = dict(type='chain_react', unit_id=ally.unit_id, action_code='evasion', x=8, y=4)
        hp = ally.current_hp
        commands = {caster.unit_id: wall, ally.unit_id: evasion}
        order = []
        while commands:
            self.assertIsNotNone(board.pending_chain)
            reactor_id = board.pending_chain.current_unit_id()
            self.assertIn(reactor_id, commands)
            command = commands.pop(reactor_id)
            order.append(command['action_code'])
            board.perform_action(command)
        self.settle(board)
        self.assertTrue(any(f'{ally.name} 获得了 1 层临时护盾' in log for log in board.logs))
        self.assertEqual((caster.current_mana, ally.current_hp, ally.total_shields(), ally.position),
                         (0, hp, 0, core.Position(8, 4)))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, wall=wall, evasion=evasion,
                    response_order=order, ally_hp=hp, shields_after=ally.total_shields()))

    def natural_mana_only_on_own_turn_start_and_capped(self):
        caster, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('bard', 1), ('bard', 2)))
        board = self.make_board([(caster, 4, 5), (ally, 7, 5), (enemy, 10, 5)],
                                (caster, ally, enemy))
        caster.current_mana = 3.5
        self.assertEqual((caster.current_mana, caster.max_mana()), (3.5, 5))
        self.advance(board, ally)
        self.assertEqual(caster.current_mana, 3.5)
        self.advance(board, enemy)
        self.assertEqual(caster.current_mana, 3.5)
        self.save_board(board, caster, '30单位，敌方交班给塞克托鲁后正式触发自然回复。')
        handoff = dict(type='end_turn')
        wall, cpu = perf_counter(), process_time()
        self.play(board, handoff)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertIs(board.current_turn_unit(), caster)
        self.assertEqual(caster.current_mana, 4.5)
        self.advance(board, ally)
        self.assertEqual(caster.current_mana, 4.5)
        self.advance(board, enemy)
        self.assertEqual(caster.current_mana, 4.5)
        self.advance(board, caster)
        self.assertEqual((caster.current_mana, caster.max_mana()), (5, 5))
        self.advance(board, caster)
        self.assertEqual(caster.current_mana, 5)
        atomic_json(Path('outcome.json'), dict(start=3.5, other_turns=[3.5, 3.5, 4.5, 4.5],
                    own_turn_mana=[4.5, 5, 5], max_mana=caster.max_mana()))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], verified_components=['NaturalManaRecoveryTrait'],
                    candidates=None, samples_wall_cpu_ms=[sample], selection='敌方交班给本人后自然回复1魔',
                    before=3.5, after=4.5, action=handoff))
