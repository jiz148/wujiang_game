"""R187 standard AI and real outcomes for the five registered shared skills."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class DemonLeaderCommonAudit(MirrorCommonAudit):
    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(actor, destination):
        return dict(type='move', unit_id=actor.unit_id, **destination.to_dict())

    @staticmethod
    def standard(world):
        return ai.choose_turn_bundle_action(world, world.current_turn_bundle_units(), 'standard')[0]

    def breath_cast(self, board, actor, *units):
        skill = actor.get_skill('dragon_breath')
        area = next(cells for cells in skill.patterns(board, actor)
                    if all(unit.position in cells for unit in units))
        return self.skill(actor, skill.code, cells=[cell.to_dict() for cell in area])

    def standard_breath_uses_weather_power_and_leaves_friend_out(self):
        actor, front, second, immune, friend = (create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('elite_soldier', 2), ('elite_soldier', 2),
            ('elite_soldier', 2), ('elite_soldier', 1)))
        board = self.make_board([(actor, 5, 5), (front, 6, 5), (second, 6, 6), (immune, 4, 4), (friend, 4, 5)],
                                (actor, front, immune, friend))
        actor.current_mana = 4
        for target in (front, second, immune):
            target.current_hp, target.current_mana, target.base_stats.defense = 0.75, 0, 3
        immune.magic_immunity = True
        friend.current_hp, friend.shields = 2, 1
        first = self.breath_cast(board, actor, front, second)
        west = self.breath_cast(board, actor, immune, friend)
        self.assertCountEqual(board.build_queued_action(first).target_unit_ids, [front.unit_id, second.unit_id])
        self.save_board(board, actor, '无天气龙息伤害对照')
        dry = self.restore()
        self.play(dry, first)
        self.assertEqual([dry.get_unit(x.unit_id).current_hp for x in (front, second)], [0.25, 0.25])

        self.play(board, self.skill(actor, 'pandemonium'))
        self.assertEqual(actor.stat('attack'), 4)

        def resolve(world, action):
            owner, ward, ally = (world.get_unit(unit.unit_id) for unit in (actor, immune, friend))
            skill = owner.get_skill('dragon_breath')
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [front.unit_id, second.unit_id])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (front, second)))
            self.assertEqual((owner.current_mana, skill.uses_this_turn, ally.current_hp, ally.total_shields()), (2, 1, 2, 1))
            self.assertCountEqual(world.build_queued_action(west).target_unit_ids, [ward.unit_id, ally.unit_id])
            self.play(world, west)
            self.assertEqual((owner.current_mana, skill.uses_this_turn, ally.current_hp, ally.total_shields(), ward.current_hp),
                             (0, 2, 2, 0, 0.75))
            owner.gain_mana(2)
            with self.assertRaises(core.ActionError):
                world.perform_action(west)
            self.assertEqual(owner.current_mana, 2)
            self.advance(world, owner)
            self.assertTrue(skill.can_use(world, owner, west)[0])
            return dict(first=action['skill_code'], destroyed=sorted([front.unit_id, second.unit_id]),
                        immune_hp=ward.current_hp, friendly_hp=ally.current_hp, friendly_shield_spent=True,
                        dry_hp=[0.25, 0.25], uses_reopened=True)

        self.compare(board, actor, '30单位，天气已经生效。东面能用一发龙息击破两敌，西面只有魔免敌人与带盾友军。',
                     first, resolve)

    def standard_haste_reaches_a_lethal_attack_without_weather(self):
        actor, enemy, far = (create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (enemy, 12, 5), (far, 15, 9)], (actor, enemy, far))
        board.blocked_cells.update((x, y) for x in range(4, 13) for y in (4, 6))
        board.blocked_cells.add((4, 5))
        actor.get_skill('pandemonium').uses_this_battle = 1
        actor.current_mana, enemy.current_hp, enemy.current_mana = 1, 0.25, 0
        origin, landing = actor.position, core.Position(11, 5)
        cast, walk = self.skill(actor, 'shensu'), self.move(actor, landing)
        with self.assertRaises(core.ActionError):
            board.perform_action(walk)
        self.save_board(board, actor, '30单位，无天气而大招已用。只有神速让首领能穿过六格直道到攻击位。')
        outcomes = {}
        for mode in ('manual', 'standard'):
            world = board if mode == 'manual' else self.restore()
            owner = world.get_unit(actor.unit_id)
            selection = cast if mode == 'manual' else self.standard(world)
            outcomes[mode] = dict(first=selection)
            atomic_json(Path('outcome.json'), outcomes)
            self.assertEqual(selection.get('skill_code'), 'shensu')
            self.play(world, selection)
            self.assertEqual((owner.position, owner.current_mana, owner.normal_move_distance()), (origin, 0, 6))
            motion = walk if mode == 'manual' else self.standard(world)
            self.assertEqual((motion.get('type'), motion.get('x'), motion.get('y')), ('move', 11, 5))
            self.play(world, motion)
            self.assertEqual((owner.position, owner.normal_move_distance(), owner.has_status('神速')), (landing, 3, False))
            hit = self.attack(owner, enemy) if mode == 'manual' else self.standard(world)
            self.assertEqual((hit.get('type'), hit.get('target_unit_id')), ('attack', enemy.unit_id))
            self.play(world, hit)
            self.assertNotIn(enemy.unit_id, world.units)
            outcomes[mode].update(move=motion, attack=hit, destroyed=True)
            atomic_json(Path('outcome.json'), outcomes)

    def standard_harden_survives_when_protection_cannot_be_funded(self):
        actor, enemy = create_hero('excel_r187', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 4, 4), (enemy, 7, 4)], (actor, enemy))
        actor.current_hp, actor.current_mana, actor.cannot_move = 0.5, 1, True
        actor.get_skill('pandemonium').uses_this_battle = 1
        enemy.base_stats.attack, enemy.base_stats.attack_range, enemy.current_mana = 4, 3, 0
        attack = self.attack(enemy, actor)
        cast = self.skill(actor, 'harden')

        def resolve(world, choice):
            owner, enemy_unit = (world.get_unit(unit.unit_id) for unit in (actor, enemy))
            self.play(world, choice)
            harden = owner.get_status('变硬')
            self.assertEqual((owner.current_mana, owner.stat('defense'), harden.duration), (0, 5, 2))
            self.advance(world, enemy_unit)
            self.play(world, attack)
            self.assertEqual(owner.current_hp, 0.25)
            self.advance(world, owner)
            self.assertEqual((owner.stat('defense'), harden.duration), (5, 1))
            owner.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.advance(world, owner)
            self.assertEqual((owner.stat('defense'), owner.has_status('变硬'), owner.current_mana), (4, False, 1))
            self.play(world, cast)
            self.assertEqual((owner.stat('defense'), owner.current_mana), (5, 0))
            return dict(surviving_hp=owner.current_hp, expired_and_recast=True)

        self.compare(board, actor, '30单位，首领无法移动。若现在加守，守4→5能把来袭伤害从0.5减至0.25。', cast, resolve)
        skipped = self.restore()
        owner, aggressor = (skipped.get_unit(unit.unit_id) for unit in (actor, enemy))
        owner.current_mana = 0
        self.advance(skipped, aggressor)
        self.play(skipped, attack)
        self.assertNotIn(owner.unit_id, skipped.units)

    def standard_drain_targets_real_mana_and_funds_protection(self):
        actor, prepared, empty = (create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (prepared, 6, 5), (empty, 4, 5)], (actor, prepared, empty))
        actor.current_mana, actor.cannot_move = 0, True
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.get_skill('pandemonium').uses_this_battle = 1
        prepared.current_mana, empty.current_mana = 1.5, 0
        cast = self.skill(actor, 'drain_mana', target_unit_id=prepared.unit_id, **prepared.position.to_dict())

        def resolve(world, action):
            owner, ready, foil = (world.get_unit(unit.unit_id) for unit in (actor, prepared, empty))
            self.assertEqual(action.get('target_unit_id'), ready.unit_id)
            hp = ready.current_hp
            self.play(world, action)
            self.assertEqual((owner.current_mana, ready.current_mana, foil.current_mana, ready.current_hp), (1, 0.5, 0, hp))
            with self.assertRaises(core.ActionError):
                world.perform_action(action)
            self.advance(world, ready)
            owner.current_hp, ready.base_stats.attack = 0.25, 8
            strike = self.attack(ready, owner)
            world.perform_action(strike)
            choices = world.reaction_snapshot_for(owner)['actions']
            self.assertIn('protection', {item['action_code'] for item in choices})
            self.play(world, dict(type='chain_react', unit_id=owner.unit_id, action_code='protection'))
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields()), (0.25, 0, 1))
            return dict(mana_target=ready.unit_id, denied=1, paid_protection=True, surviving_hp=owner.current_hp)

        self.compare(board, actor, '30单位，首领已普攻且无法移动，双方相邻敌军仅一人有魔。吸魔实际支付下一轮保护。',
                     cast, resolve)

    def standard_protection_does_not_shield_the_neighbor_and_resets_next_enemy_turn(self):
        actor, ally, first, second = (create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('elite_soldier', 1), ('excel_r102', 2), ('bard', 2)))
        board = self.make_board([(actor, 5, 5), (ally, 5, 4), (first, 5, 3), (second, 6, 5)],
                                (first, second, actor))
        actor.current_hp, actor.current_mana = 0.25, 2
        ally.current_hp = ally.max_health = 4
        first.current_mana, first.base_stats.attack, second.base_stats.attack = 1.5, 9, 9
        incoming = self.skill(first, 'pierce', cells=[dict(x=5, y=y) for y in (4, 5)])
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), actor.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [actor.unit_id, ally.unit_id])
        self.assertEqual(actor.get_skill('protection').chain_speed, 2)
        actual_units = len(board.all_units())
        self.assertEqual(actual_units, 30)
        self.save_board(board, actor, '相邻两人面临同一穿刺，首领可为自己保护。下一敌将可在新轮再攻击。')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)
        offered = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection')

        def resolve(world, choice):
            owner, friend, aggressor = (world.get_unit(u.unit_id) for u in (actor, ally, second))
            skill = owner.get_skill('protection')
            self.assertEqual(choice.get('action_code'), 'protection')
            queued = world.pending_chain.queued_action
            self.play(world, choice)
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(),
                              friend.current_hp, friend.total_shields(), skill.uses_this_turn), (0.25, 1, 1, 3, 0, 1))
            self.assertFalse(skill.can_react_to(world, owner, queued)[0])
            self.advance(world, aggressor)
            self.assertEqual(owner.total_shields(), 0)
            world.perform_action(self.attack(aggressor, owner))
            self.assertIn('protection', {x['action_code'] for x in world.reaction_snapshot_for(owner)['actions']})
            self.play(world, offered)
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(), skill.uses_this_battle),
                             (0.25, 0, 1, 2))
            return dict(actor_hp=owner.current_hp, neighbor_hp=friend.current_hp, mana=owner.current_mana, uses=2)

        manual = resolve(board, offered)
        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        options = restored.reaction_snapshot_for(owner)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(restored, owner, options, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=chosen))
        self.assertIsNotNone(chosen)
        actual = resolve(restored, chosen)
        self.assertEqual(actual, manual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=chosen, samples_wall_cpu_ms=[sample], verified_components=['protection'],
                    selection='标准AI在真实致命穿刺连锁中为首领使用保护'))
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=chosen, standard=actual))
