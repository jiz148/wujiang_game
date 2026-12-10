"""R196 native common skill and ordinary attack opportunities on signed boards."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_nizo_common import NizoKnockbackReceipt
from hero_audit_strawman_haste_harden import StrawmanHasteHardenAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import MagicImmunityStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class KnockbackLateImmunityWitness(core.Trait):
    def __init__(self, target):
        super().__init__('真实震开后才添加魔免的控制组')
        self.target_id = target.unit_id

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('skill_code') == 'machine_gun' and reaction.actor_id == self.target_id
                and reaction.payload.get('action_code') == 'knockback'):
            battle.get_unit(self.target_id).add_status(MagicImmunityStatus(duration=2), source=self.owner)


class SpartacusCommonAudit(StrawmanHasteHardenAudit):
    @staticmethod
    def spent_shatter(owner):
        # This board represents a later position in a battle after the one-use ultimate.
        owner.get_skill('earth_shatter').uses_this_battle = 1

    @staticmethod
    def arc(owner, direction):
        return dict(type='attack', unit_id=owner.unit_id, choice_code=direction)

    def settle_declining_swap(self, board, actor, command):
        board.perform_action(command)
        choices = []
        for _ in range(32):
            if offer := board.pending_damage_choice:
                self.assertEqual((offer['kind'], offer['unit_id']), ('optional_swap', actor.unit_id))
                choices.append(offer['kind'])
                board.perform_action(dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='decline'))
            elif board.pending_chain is not None:
                board.perform_action(dict(type='chain_skip'))
            else:
                return choices
        self.fail('斯巴达克斯的正式动作未完成结算')

    def native_pierce_double_kills_and_respects_cost_count_and_clipped_edge(self):
        owner = create_hero('excel_r196', 1)
        first, second, shielded = [create_hero('bard', 2) for _ in range(3)]
        board = self.make_board([(owner, 0, 5), (first, 1, 6), (second, 2, 7), (shielded, 0, 4)],
                                (owner, shielded))
        self.spent_shatter(owner)
        for enemy in (first, second, shielded):
            enemy.current_mana, enemy.base_stats.defense, enemy.shields, enemy.dodge_charges = 0, 4, 0, 0
        first.current_hp = second.current_hp = 0.25
        shielded.current_hp, shielded.max_health, shielded.shields = 4, 4, 1
        owner.current_mana = 1
        pierce = owner.get_skill('pierce')
        self.assertEqual((pierce.mana_cost, pierce.max_uses_per_turn), (1.5, 2))
        diagonal = self.skill(owner, 'pierce', cells=[dict(x=1, y=6), dict(x=2, y=7)])
        clipped = self.skill(owner, 'pierce', cells=[dict(x=0, y=4)])
        with self.assertRaises(core.ActionError):
            board.perform_action(diagonal)
        self.assertEqual((owner.current_mana, pierce.uses_this_turn), (1, 0))
        owner.current_mana = 3
        for invalid in (self.skill(owner, 'pierce', target_unit_id=first.unit_id),
                        self.skill(owner, 'pierce', cells=[dict(x=1, y=6)]),
                        self.skill(owner, 'pierce', cells=[dict(x=2, y=7), dict(x=3, y=8)])):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((owner.current_mana, pierce.uses_this_turn), (3, 0))

        def poor_line(world):
            caster, foil = [world.get_unit(unit.unit_id) for unit in (owner, shielded)]
            self.assertEqual(world.build_queued_action(clipped).target_unit_ids, [foil.unit_id])
            self.play(world, clipped)
            self.assertEqual((caster.current_mana, foil.current_hp, foil.total_shields()), (1.5, 4, 0))
            self.assertEqual([world.get_unit(unit.unit_id).current_hp for unit in (first, second)], [0.25, 0.25])
            return dict(action=clipped, both_targets_survive=True, shield_removed=True)

        def settle(world, action, *, automatic):
            caster, foil = [world.get_unit(unit.unit_id) for unit in (owner, shielded)]
            skill = caster.get_skill('pierce')
            self.assertEqual(action.get('skill_code'), 'pierce')
            declared = world.build_queued_action(action)
            self.assertCountEqual(declared.target_unit_ids, [first.unit_id, second.unit_id])
            self.assertCountEqual(declared.target_cells, [core.Position(1, 6), core.Position(2, 7)])
            self.assertFalse(declared.payload['ignore_shield'])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((caster.current_mana, skill.uses_this_turn, caster.attacks_used), (1.5, 1, 0))
            self.play(world, clipped)
            self.assertEqual((caster.current_mana, skill.uses_this_turn, foil.current_hp, foil.total_shields()),
                             (0, 2, 4, 0))
            caster.gain_mana(1.5)
            with self.assertRaises(core.ActionError):
                world.perform_action(clipped)
            self.assertEqual((caster.current_mana, skill.uses_this_turn), (1.5, 2))
            self.advance(world, caster)
            mana = caster.current_mana
            self.play(world, clipped)
            self.assertEqual((caster.current_mana, skill.uses_this_turn, foil.current_hp), (mana - 1.5, 1, 3.5))
            return dict(defeated=[first.unit_id, second.unit_id], third_rejected=True, next_turn_hp=foil.current_hp)

        self.compare_buff(board, owner, '30单位横纵移动及弧形普攻仍可用，斜向原生穿刺实际双杀，裁边反例只破盾。',
                          diagonal, settle, poor_line)

    def native_chain_pulls_only_first_and_creates_a_real_arc_finish(self):
        owner = create_hero('excel_r196', 1)
        first, second, foil = [create_hero('bard', 2) for _ in range(3)]
        board = self.make_board([(owner, 5, 5), (first, 9, 5), (second, 10, 5), (foil, 2, 5)],
                                (owner, second))
        self.spent_shatter(owner)
        owner.current_mana = 0
        for enemy in (first, second, foil):
            enemy.current_mana, enemy.base_stats.defense, enemy.shields, enemy.dodge_charges = 0, 4, 0, 0
        first.current_hp = 0.25
        foil.shields = 1
        chain = owner.get_skill('chain_pull')
        self.assertEqual((chain.mana_cost, chain.max_uses_per_turn), (0.5, 1))
        east = [dict(x=x, y=5) for x in range(6, 11)]
        west = [dict(x=x, y=5) for x in range(4, -1, -1)]
        good = self.skill(owner, 'chain_pull', cells=east)
        bad = self.skill(owner, 'chain_pull', cells=west)
        attack = self.arc(owner, 'right')
        with self.assertRaises(core.ActionError):
            board.perform_action(good)
        self.assertEqual((owner.current_mana, chain.uses_this_turn), (0, 0))
        owner.current_mana = 0.5
        for invalid in (self.skill(owner, 'chain_pull', cells=east[:-1]),
                        self.skill(owner, 'chain_pull', cells=east[:-1] + [dict(x=10, y=6)]), attack):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)

        def protections(world):
            caster, target, rear, shielded = [world.get_unit(unit.unit_id) for unit in (owner, first, second, foil)]
            self.assertEqual(world.build_queued_action(bad).target_unit_ids, [shielded.unit_id])
            self.play(world, bad)
            self.assertEqual((shielded.position, shielded.total_shields(), caster.current_mana),
                             (core.Position(2, 5), 0, 0))
            self.assertEqual((target.position, rear.position), (core.Position(9, 5), core.Position(10, 5)))

            guarded = self.restore()
            target = guarded.get_unit(first.unit_id)
            target.current_mana = 1
            guarded.perform_action(good)
            self.assertEqual(guarded.pending_chain.current_unit_id(), target.unit_id)
            self.assertIn('protection', [option['action_code'] for option in guarded.reaction_snapshot_for(target)['actions']])
            self.play(guarded, dict(type='chain_react', unit_id=target.unit_id, action_code='protection'))
            self.assertEqual((target.position, target.current_mana, target.protection_shields, target.current_hp),
                             (core.Position(9, 5), 0, 1, 0.25))

            blocked = self.restore()
            blocked.blocked_cells.add((6, 5))
            self.assertEqual(blocked.build_queued_action(good).target_unit_ids, [first.unit_id])
            self.play(blocked, good)
            self.assertEqual((blocked.get_unit(first.unit_id).position, blocked.get_unit(second.unit_id).position,
                              blocked.get_unit(owner.unit_id).current_mana), (core.Position(9, 5), core.Position(10, 5), 0))
            return dict(poor_shielded_target_unmoved=True, paid_protection_blocks=True, no_landing_blocks=True)

        def settle(world, action, *, automatic):
            caster, target, rear = [world.get_unit(unit.unit_id) for unit in (owner, first, second)]
            skill = caster.get_skill('chain_pull')
            self.assertEqual(action.get('skill_code'), 'chain_pull')
            self.assertEqual(world.build_queued_action(action).target_unit_ids, [target.unit_id])
            rear_hp = rear.current_hp
            self.play(world, action)
            self.assertEqual((target.position, rear.position, target.current_hp, rear.current_hp),
                             (core.Position(6, 5), core.Position(10, 5), 0.25, rear_hp))
            self.assertEqual((caster.current_mana, skill.uses_this_turn), (0, 1))
            caster.gain_mana(0.5)
            with self.assertRaises(core.ActionError):
                world.perform_action(good)
            self.assertEqual((caster.current_mana, skill.uses_this_turn), (0.5, 1))
            follow = self.choose(world, caster)[0] if automatic else attack
            self.assertEqual(follow.get('type'), 'attack')
            self.assertEqual(world.build_queued_action(follow).target_unit_ids, [target.unit_id])
            self.play(world, follow)
            self.assertNotIn(target.unit_id, world.units)
            self.advance(world, caster)
            mana = caster.current_mana
            self.play(world, good)
            self.assertEqual((rear.position, rear.current_hp, caster.current_mana, skill.uses_this_turn),
                             (core.Position(6, 5), rear_hp, mana - 0.5, 1))
            return dict(defeated=target.unit_id, rear_pulled_next_turn=rear.unit_id,
                        first_pull_dealt_no_damage=True, same_turn_repeat_refused=True)

        self.compare_buff(board, owner, '30单位，远处两敌同线，手动和标准先拉近第一名再弧形实杀；有盾线和封落点实测。',
                          good, settle, protections)

    def standard_knockback_survives_a_committed_attack_and_checks_all_push_boundaries(self):
        owner = create_hero('excel_r196', 1)
        attacker, enemy, immune, terrain = [create_hero('bard', 2) for _ in range(4)]
        friend, blocked, obstacle = [create_hero('bard', 1) for _ in range(3)]
        board = self.make_board([(owner, 5, 3), (attacker, 6, 3), (friend, 4, 3), (enemy, 5, 4),
                                 (immune, 5, 2), (terrain, 6, 2), (blocked, 4, 4), (obstacle, 3, 5)],
                                (attacker, owner))
        board.blocked_cells.add((7, 1))
        for unit in (owner, attacker, enemy, immune, terrain, friend, blocked, obstacle):
            unit.current_mana = unit.shields = unit.dodge_charges = 0
        owner.current_hp, owner.current_mana = 0.25, 1
        attacker.base_stats.attack, attacker.base_stats.attack_range = 12, 1
        immune.magic_immunity = True
        owner.traits.append(NizoKnockbackReceipt().bind(owner))
        incoming = self.attack(attacker, owner)
        reaction = dict(type='chain_react', unit_id=owner.unit_id, action_code='knockback')
        board.perform_action(incoming)
        self.assertIsNotNone(board.pending_chain)
        declared = board.pending_chain.queued_action
        self.assertEqual((board.pending_chain.current_unit_id(), declared.target_unit_ids, declared.target_cells),
                         (owner.unit_id, [owner.unit_id], [core.Position(5, 3)]))
        self.assertEqual((owner.get_skill('knockback').mana_cost, owner.get_skill('knockback').chain_speed), (1, 2))
        self.save_board(board, owner, '30单位，真致命普攻。震开先加盾，受害方原格不变，受阻单位在原位。')

        skipped = self.restore()
        self.play(skipped, dict(type='chain_skip'))
        self.assertNotIn(owner.unit_id, skipped.units)
        poor = self.restore()
        poor_actor = poor.get_unit(owner.unit_id)
        poor_actor.current_mana = 0.5
        with self.assertRaises(core.ActionError):
            poor.perform_action(reaction)
        self.assertEqual((poor_actor.current_mana, poor_actor.get_skill('knockback').uses_this_turn), (0.5, 0))

        def settle(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual(action.get('action_code'), 'knockback')
            prompts = self.settle_declining_swap(world, source, action)
            received = next(trait.pushes for trait in source.traits if isinstance(trait, NizoKnockbackReceipt))
            self.assertCountEqual(received, [(unit.unit_id, 1) for unit in (attacker, friend, enemy)])
            destinations = {unit.unit_id: world.get_unit(unit.unit_id).position for unit in
                            (attacker, friend, enemy, immune, terrain, blocked, obstacle)}
            self.assertEqual(destinations, {unit.unit_id: core.Position(x, y) for unit, x, y in (
                (attacker, 7, 3), (friend, 3, 3), (enemy, 5, 5), (immune, 5, 2), (terrain, 6, 2),
                (blocked, 4, 4), (obstacle, 3, 5))})
            self.assertEqual((source.position, source.current_hp, source.current_mana, source.total_shields(),
                              source.get_skill('knockback').uses_this_turn), (core.Position(5, 3), 0.25, 0, 0, 1))
            return dict(hp=source.current_hp, positions={key: value.to_dict() for key, value in destinations.items()},
                        optional_swap=prompts)

        expected = settle(board, reaction)
        live = self.restore()
        source = live.get_unit(owner.unit_id)
        options = live.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_chain_reaction(live, source, options, 'standard')
        elapse = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        record = dict(incoming=incoming, manual=reaction, manual_result=expected, ai_choice=choice, skip_died=True)
        atomic_json(Path('outcome.json'), record)
        self.assertIsNotNone(choice)
        actual = settle(live, choice)
        self.assertEqual(actual, expected)
        atomic_json(Path('outcome.json'), record | dict(standard_result=actual))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=choice, samples_wall_cpu_ms=[elapse],
                    verified_components=['knockback'], selection='真实致命普攻窗的标准震开，应答后实存活'))

    def unused_knockback_shield_expires_on_the_same_enemy_turn(self):
        owner, edge, friend, enemy = [create_hero(code, team) for code, team in (
            ('excel_r196', 1), ('bard', 1), ('bard', 1), ('elite_soldier', 2))]
        board = self.make_board([(owner, 1, 3), (edge, 0, 3), (friend, 1, 4), (enemy, 4, 3)], (enemy, owner))
        for unit in (owner, friend, edge, enemy):
            unit.current_mana = unit.shields = unit.dodge_charges = 0
        owner.current_mana, owner.current_hp = 1, 0.25
        enemy.base_stats.attack = 12
        enemy.traits.append(KnockbackLateImmunityWitness(owner).bind(enemy))
        self.assertFalse(owner.magic_immunity)
        attacking_turn = board.turn_number
        incoming = self.skill(enemy, 'machine_gun', cells=[dict(x=x, y=3) for x in (3, 2, 1)])
        board.perform_action(incoming)
        while board.pending_chain is not None and board.pending_chain.current_unit_id() != owner.unit_id:
            board.perform_action(dict(type='chain_skip'))
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertEqual(board.pending_chain.queued_action.target_unit_ids, [owner.unit_id])
        reaction = dict(type='chain_react', unit_id=owner.unit_id, action_code='knockback')
        self.settle_declining_swap(board, owner, reaction)
        self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields()), (0.25, 0, 1))
        self.assertTrue(owner.magic_immunity)
        self.assertEqual((friend.position, edge.position), (core.Position(1, 5), core.Position(0, 3)))
        self.assertEqual(board.turn_number, attacking_turn)
        self.play(board, dict(type='end_turn'))
        self.assertIs(board.current_turn_unit(), owner)
        self.assertEqual((owner.current_hp, owner.total_shields()), (0.25, 0))
        atomic_json(Path('outcome.json'), dict(action=incoming, paid_reaction=reaction, late_magic_immunity=True,
                    held_shield=1, after_turn=0))

    def standard_arc_hits_both_enemies_without_harming_the_friendly_cell(self):
        owner, friend = create_hero('excel_r196', 1), create_hero('bard', 1)
        corner, center, west = [create_hero('bard', 2) for _ in range(3)]
        board = self.make_board([(owner, 5, 5), (corner, 6, 4), (center, 6, 5), (friend, 6, 6), (west, 4, 5)],
                                (owner, west))
        self.spent_shatter(owner)
        for unit in (owner, corner, center, friend, west):
            unit.current_mana, unit.shields, unit.dodge_charges = 0, 0, 0
        for target in (corner, center, west):
            target.base_stats.defense = 4
        corner.current_hp = center.current_hp = 0.25
        west.shields = 1
        right, up_right, left = (self.arc(owner, direction) for direction in ('right', 'up_right', 'left'))
        declared = board.build_queued_action(right)
        self.assertCountEqual(declared.target_cells, [core.Position(6, y) for y in (4, 5, 6)])
        self.assertCountEqual(board.build_queued_action(up_right).target_cells,
                              [core.Position(x, y) for x, y in ((5, 4), (6, 4), (6, 5))])
        with self.assertRaises(core.ActionError):
            board.perform_action(self.attack(owner, center))
        self.assertEqual(owner.attacks_used, 0)
        self.save_board(board, owner, '30单位，两个弧形方向均能双杀，右侧弧面还经过友军但无友伤，反向只破盾。')

        weak = self.restore()
        self.play(weak, left)
        ward = weak.get_unit(west.unit_id)
        self.assertEqual((ward.total_shields(), weak.get_unit(corner.unit_id).current_hp,
                          weak.get_unit(center.unit_id).current_hp), (0, 0.25, 0.25))

        def settle(world, command):
            caster, ally = [world.get_unit(unit.unit_id) for unit in (owner, friend)]
            self.assertEqual(command.get('type'), 'attack')
            self.assertIn(command.get('choice_code'), ('right', 'up_right'))
            self.assertCountEqual(world.build_queued_action(command).target_unit_ids, [corner.unit_id, center.unit_id])
            hp = ally.current_hp
            self.play(world, command)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (corner, center)))
            self.assertEqual((ally.current_hp, world.get_unit(west.unit_id).total_shields(),
                              caster.attacks_used, caster.current_mana), (hp, 1, 1, 0))
            return dict(defeated=[corner.unit_id, center.unit_id], ally_hp=hp, attacks=1)

        hand = settle(board, right)
        live = self.restore()
        command, sample, candidates = self.choose(live, live.get_unit(owner.unit_id))
        record = dict(manual=right, manual_result=hand, standard_choice=command, poor_line=left)
        atomic_json(Path('outcome.json'), record)
        self.assertIsNotNone(command)
        self.assertGreater(candidates, 1)
        if command.get('choice_code') not in ('right', 'up_right'):
            adverse = self.restore()
            self.play(adverse, command)
            record['actual_survivors'] = [unit.unit_id for unit in (corner, center) if unit.unit_id in adverse.units]
            atomic_json(Path('outcome.json'), record)
        actual = settle(live, command)
        self.assertEqual(actual, hand)
        atomic_json(Path('outcome.json'), record | dict(standard_result=actual))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=candidates, choice=command, samples_wall_cpu_ms=[sample],
                    verified_components=['ArcAttackTrait'], selection='30单位标准选择弧形双杀，完整普攻与反向实战对照'))
