"""Formal reaction receipts for the Moon Spirit's Arcana points."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from hero_audit_moon_spirit_arcana import ArcanaDamageTrace
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MoonSpiritChainPoints(MirrorCommonAudit):
    def points_board(self):
        actor, ally, victim, first, second = (create_hero(code, side) for code, side in (
            ('excel_r168', 1), ('bard', 1), ('elite_soldier', 2),
            ('excel_r165', 2), ('excel_r165', 2),
        ))
        board = self.make_board(
            [(actor, 4, 4), (ally, 5, 4), (victim, 7, 4), (first, 7, 2), (second, 7, 6)],
            (actor, victim, ally),
        )
        first.current_mana = second.current_mana = 3
        victim.max_health = victim.current_hp = 8
        self.assertIs(board.current_turn_unit(), actor)
        return board, actor, ally, victim, first, second

    def public_points(self, board, actor):
        return next(trait['arcana_points'] for trait in actor.to_public_dict(board)['traits']
                    if 'arcana_points' in trait)

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def resolve_walls(self, board, action, victim, *casters):
        board.perform_action(action)
        window = board.pending_chain
        self.assertIsNotNone(window)
        self.assertEqual(window.queued_action.actor_id, action['unit_id'])
        caster_ids = {unit.unit_id for unit in casters}
        for caster in casters:
            self.assertIn('light_wall', {option.action_code for option in window.options_by_unit[caster.unit_id]})
        while board.pending_chain is window:
            reactor_id = window.current_unit_id()
            if reactor_id in caster_ids:
                board.perform_action(dict(type='chain_react', unit_id=reactor_id, action_code='light_wall',
                                          target_unit_ids=[victim.unit_id]))
            else:
                board.perform_action({'type': 'chain_skip'})
        self.settle(board)
        self.assertCountEqual([reaction.actor_id for reaction in window.chosen_reactions], caster_ids)
        self.assertTrue(all(reaction.source_player_id == victim.player_id
                            for reaction in window.chosen_reactions))
        return [reaction.actor_id for reaction in window.chosen_reactions]

    def one_attack_two_paid_enemy_reactions(self):
        board, actor, _, victim, first, second = self.points_board()
        action = self.attack(actor, victim)
        before = self.public_points(board, actor)
        wall_start, cpu_start = perf_counter(), process_time()
        casters = self.resolve_walls(board, action, victim, first, second)
        elapsed = [(perf_counter() - wall_start) * 1000, (process_time() - cpu_start) * 1000]
        after = self.public_points(board, actor)
        first_hp = victim.current_hp
        charge_logs = [event for event in board.logs if '奥义计数点变为' in event]
        self.assertEqual(before, 0)
        self.assertEqual(after, 1)
        self.assertEqual(charge_logs, [f'{actor.name} 的攻击被敌方连锁，奥义计数点变为 1。'])
        self.assertEqual((actor.attacks_used, first_hp, victim.total_shields()), (1, 8, 0))
        self.assertEqual((first.current_mana, second.current_mana), (2, 2))
        self.assertEqual((first.get_skill('light_wall').uses_this_battle,
                          second.get_skill('light_wall').uses_this_battle), (1, 1))
        skill = actor.get_skill('moon_arcana')
        self.assertTrue(skill.can_use(board, actor)[0])
        preview = next(action['preview'] for action in board.action_snapshot_for(actor)['actions']
                       if action['code'] == skill.code)
        self.assertEqual(preview['hit_count'], 1)
        self.advance(board, actor)
        second_attack = self.attack(actor, victim)
        second_casters = self.resolve_walls(board, second_attack, victim, first)
        self.assertEqual((actor.attacks_used, first.current_mana), (1, 1))
        self.assertEqual(self.public_points(board, actor), 2)
        self.assertEqual(skill.preview(board, actor)['hit_count'], 2)

        trace = ArcanaDamageTrace()
        board.add_field_effect(trace)
        cast = self.skill(actor, 'moon_arcana', target_unit_id=victim.unit_id)
        self.play(board, cast)
        self.assertEqual([index for index, *_ in trace.segments], [1, 2])
        self.assertTrue(all(damage > 0 for _, damage, _, _ in trace.segments))
        self.assertEqual((self.public_points(board, actor), skill.uses_this_battle), (0, 1))
        atomic_json(Path('outcome.json'), dict(
            action=action, chosen_enemies=casters, points_before=before, points_after=after,
            attacks_spent=actor.attacks_used, target_hp_after_first_attack=first_hp, public_charge_log=charge_logs,
            next_attack=second_attack, next_responders=second_casters, next_points=2,
            arcana=cast, public_points_after_cast=0, actual_segments=trace.segments,
        ))
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=len(board.all_units()), seed=self.audit_spec['seed'],
            candidates=len(casters), choice=action, verified_components=['MoonSpiritAttackTrait'],
            samples_wall_cpu_ms=[elapsed], selection='一次正式普攻遭两名敌人各付费光墙',
        ))

    def skips_other_actions_and_own_turn_clock(self):
        board, actor, ally, victim, first, _ = self.points_board()
        action = self.attack(actor, victim)

        # A real defender was offered a response and explicitly passed.
        self.resolve_walls(board, action, victim)
        self.assertLess(victim.current_hp, 8)
        self.assertEqual(self.public_points(board, actor), 0)

        # The same real defensive skill counters a hostile skill without charging Arcana.
        piercing = self.skill(actor, 'remote_pierce', cells=[dict(x=7, y=4), dict(x=8, y=4)])
        hp = victim.current_hp
        self.resolve_walls(board, piercing, victim, first)
        self.assertEqual(victim.current_hp, hp)
        self.assertEqual(self.public_points(board, actor), 0)
        self.assertEqual(actor.get_skill('remote_pierce').uses_this_battle, 1)

        # The identical enemy response earns one point on the actual owner's attack.
        self.advance(board, actor)
        self.resolve_walls(board, action, victim, first)
        self.assertEqual(self.public_points(board, actor), 1)

        # Another allied attacker gets its own enemy response, which cannot add to this owner's points.
        self.advance(board, ally)
        allied_attack = self.attack(ally, victim)
        self.resolve_walls(board, allied_attack, victim, first)
        self.assertEqual(self.public_points(board, actor), 1)
        self.advance(board, actor)
        self.assertEqual(self.public_points(board, actor), 1)
        self.assertEqual(first.get_skill('light_wall').uses_this_battle, 3)
        atomic_json(Path('outcome.json'), dict(
            source_attack=action, source_skill=piercing, allied_attack=allied_attack,
            points_after_skip=0, points_after_source_skill=0, points_after_owner_attack=1,
            points_after_allied_attack=1, points_at_next_owner_start=self.public_points(board, actor),
            actual_wall_uses=first.get_skill('light_wall').uses_this_battle,
        ))
