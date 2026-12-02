"""R186 passive defenses on signed thirty-unit formal actions."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.opossum import OpossumMobility
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class OpossumMobilityAudit(MirrorCommonAudit):
    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(unit, x, y):
        return dict(type='move', unit_id=unit.unit_id, x=x, y=y)

    def physical_immunity_blocks_real_basic_damage_and_poison_but_not_a_spell(self):
        actor, foil, snake, gunner, iro = (create_hero(code, player) for code, player in (
            ('excel_r186', 1), ('bard', 1), ('excel_r283', 2),
            ('elite_soldier', 2), ('excel_r181', 2)))
        board = self.make_board([(actor, 5, 5), (foil, 7, 5), (snake, 6, 5),
                                 (gunner, 5, 2), (iro, 5, 7)], (snake, gunner, iro, actor, foil))
        for victim in (actor, foil):
            victim.current_hp = victim.max_health = 4
            victim.current_mana = 0
            victim.base_stats.defense = 1
        snake.current_mana = iro.current_mana = 0
        snake.base_stats.attack = 2
        gunner.base_stats.attack = 2
        gunner.current_mana = gunner.max_mana()
        self.assertIn('物免', {trait.name for trait in actor.traits})
        self.assertNotIn('物免', {trait.name for trait in foil.traits})
        self.assertFalse(actor.magic_immunity)
        actual_units = len(board.all_units())
        self.assertEqual(actual_units, 30)
        self.assertGreaterEqual(snake.attack_actions_per_turn(), 2)
        self.save_board(board, actor, '双头蛇两次真实普攻，随后实际机枪与六武冢之眼，区分物免和魔免')

        first_hit = self.attack(snake, actor)
        wall, cpu = perf_counter(), process_time()
        self.play(board, first_hit)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((actor.current_hp, actor.has_status('剧毒计数点'), snake.attacks_used), (4, False, 1))
        ordinary = self.attack(snake, foil)
        self.play(board, ordinary)
        self.assertEqual((foil.current_hp, foil.has_status('剧毒计数点'), snake.attacks_used), (3, True, 2))

        self.advance(board, gunner)
        machine_gun = gunner.get_skill('machine_gun')
        shot = next(self.skill(gunner, 'machine_gun', cells=[cell.to_dict() for cell in cells])
                    for cells in machine_gun.patterns(board, gunner)
                    if {target.unit_id for target in board.effect_units_at_cells(cells, ignore=gunner)} == {actor.unit_id})
        self.play(board, shot)
        self.assertEqual((actor.current_hp, machine_gun.uses_this_turn), (3, 1))
        self.advance(board, iro)
        bind = self.skill(iro, 'iro_eye', target_unit_id=actor.unit_id)
        self.play(board, bind)
        self.assertEqual((actor.current_hp, actor.get_status('六武冢之眼束缚').duration), (3, 3))
        self.advance(board, actor)
        self.assertTrue(board.can_place_unit(actor, core.Position(4, 5), ignore=actor))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(actor, 4, 5))
        self.assertEqual((actor.position, actor.normal_move_actions_used), (core.Position(5, 5), 0))

        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=1, choice=first_hit,
                    verified_components=['BasicAttackImmunityTrait'], samples_wall_cpu_ms=[elapsed],
                    selection='正式毒蛇普攻被物免，伤害和计数点均未发生'))
        atomic_json(Path('outcome.json'), dict(physical_attack=first_hit,
                    ordinary_control=ordinary, immune_hp_after_basic=4, ordinary_hp_after_basic=3,
                    immune_venom=False, ordinary_venom=True, damage_skill=shot, skill_hp=actor.current_hp,
                    control_skill=bind, control_restricts_move=True))

    def standard_enters_a_lethal_lane_despite_a_real_crow_cut(self):
        actor, enemy, crow = (create_hero(code, player) for code, player in (
            ('excel_r186', 1), ('bard', 2), ('excel_r074', 2)))
        board = self.make_board([(actor, 2, 5), (enemy, 9, 5), (crow, 11, 10)], (actor, enemy, crow))
        for unit in board.all_units():
            if unit not in (actor, enemy, crow):
                unit.cannot_move = unit.cannot_attack = unit.cannot_use_skills = True
        actor.get_skill('opossum_smile').uses_this_battle = 1
        enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 0.125, 0, 1
        crow.current_mana = 0
        board.blocked_cells.update({(1, 5), *((x, y) for x in range(1, 11) for y in (4, 6))})
        origin, landing = core.Position(2, 5), core.Position(8, 5)
        self.assertFalse(board.attack_target_allowed(actor, enemy)[0])
        self.assertEqual(actor.normal_move_distance(), 6)
        actual_units = len(board.all_units())
        self.save_board(board, actor, '6格单通路到残血敌人，真实敌方切可截停，仅负鼠能抵抗')

        blocked = self.restore()
        blocked.get_unit(enemy.unit_id).position = landing
        occupied = dict(self.move(actor, landing.x, landing.y),
                        path=[dict(x=x, y=5) for x in range(3, 9)])
        wall = dict(self.move(actor, 3, 4), path=[dict(x=3, y=4)])
        outside = dict(self.move(actor, -1, 5), path=[dict(x=-1, y=5)])
        for illegal in (occupied, wall, outside):
            with self.assertRaises(core.ActionError):
                blocked.perform_action(illegal)
        self.assertEqual((blocked.get_unit(actor.unit_id).position, blocked.get_unit(actor.unit_id).normal_move_actions_used),
                         (origin, 0))

        def settle_cut(world, action):
            owner, responder = (world.get_unit(unit.unit_id) for unit in (actor, crow))
            self.assertEqual(len(world.all_units()), 30)
            wall, cpu = perf_counter(), process_time()
            world.perform_action(action)
            self.assertIsNotNone(world.pending_chain)
            self.assertEqual(world.pending_chain.queued_action.action_type, 'move')
            self.assertEqual(world.pending_chain.current_unit_id(), responder.unit_id)
            self.assertIn('crow_cut', {row['action_code'] for row in world.reaction_snapshot_for(responder)['actions']})
            cut = dict(type='chain_react', unit_id=responder.unit_id, action_code='crow_cut')
            self.play(world, cut)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual(responder.get_skill('crow_cut').cooldown_remaining, 3)
            self.assertIsNone(world.pending_chain)
            return owner, cut, elapsed

        manual_move = self.move(actor, landing.x, landing.y)
        control = self.restore()
        control_owner = control.get_unit(actor.unit_id)
        mobility = next(trait for trait in control_owner.traits if isinstance(trait, OpossumMobility))
        control_owner.traits.remove(mobility)
        cancelled, _, _ = settle_cut(control, manual_move)
        self.assertEqual((cancelled.position, cancelled.normal_move_actions_used, cancelled.normal_move_steps_used),
                         (origin, 1, 0))
        manual, cut, measured = settle_cut(board, manual_move)
        self.assertEqual((manual.position, manual.normal_move_actions_used, manual.normal_move_steps_used),
                         (landing, 1, 6))
        self.play(board, self.attack(manual, enemy))
        self.assertNotIn(enemy.unit_id, board.units)

        standard = self.restore()
        chosen, _ = ai.choose_turn_bundle_action(standard, standard.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(manual_move=manual_move, standard_choice=chosen,
                    cut=cut, unprotected_position=cancelled.position.to_dict(), manual_eliminated=True))
        self.assertEqual({key: (chosen or {}).get(key) for key in manual_move}, manual_move)
        owner, _, _ = settle_cut(standard, chosen)
        self.assertEqual((owner.position, owner.normal_move_actions_used, owner.normal_move_steps_used), (landing, 1, 6))
        self.play(standard, self.attack(owner, standard.get_unit(enemy.unit_id)))
        self.assertNotIn(enemy.unit_id, standard.units)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=1, choice=manual_move, actual_reaction=cut,
                    standard_choice=chosen,
                    verified_components=['OpossumMobility'], samples_wall_cpu_ms=[measured],
                    selection='正式移动被切，负鼠维持原路线并走足6格'))
        atomic_json(Path('outcome.json'), dict(manual_move=manual_move, standard_choice=chosen,
                    cut=cut, unprotected_position=cancelled.position.to_dict(), standard_eliminated=True,
                    manual_eliminated=True, protected_position=owner.position.to_dict()))

    def real_sun_cannot_reduce_base_or_already_boosted_speed(self):
        caster, actor, foil = (create_hero(code, player) for code, player in (
            ('excel_r173', 2), ('excel_r186', 1), ('bard', 1)))
        board = self.make_board([(caster, 3, 3), (actor, 5, 5), (foil, 7, 7)], (caster, actor, foil))
        foil.base_stats.speed = 6
        before_attack = {unit.unit_id: unit.stat('attack') for unit in (actor, foil)}
        self.assertEqual((actor.stat('speed'), foil.stat('speed')), (6, 6))
        sun = self.skill(caster, 'sky_fire')
        self.save_board(board, actor, '敌方实际天火，分别核对基础速、已有加速、不同属性和加速自然到期')
        self.play(board, sun)
        self.assertTrue(all(board.unit_in_weather('烈日', unit) for unit in (actor, foil)))
        self.assertEqual((actor.stat('speed'), foil.stat('speed')), (6, 5))

        branch = self.restore()
        owner, ordinary = (branch.get_unit(unit.unit_id) for unit in (actor, foil))
        for unit in (owner, ordinary):
            unit.add_status(StatModifierStatus('有期限的既有加速', speed_delta=2, attack_delta=2,
                            duration=1, tick_scope='owner_turn_end'), source=unit)
            unit.add_status(StatModifierStatus('属性负向对照', speed_delta=-2, attack_delta=-0.5), source=unit)
        self.assertEqual((owner.stat('speed'), ordinary.stat('speed')), (8, 6))
        self.assertEqual(tuple(unit.stat('attack') for unit in (owner, ordinary)),
                         tuple(before_attack[unit.unit_id] + 1.5 for unit in (owner, ordinary)))
        self.play(branch, sun)
        self.assertEqual((owner.stat('speed'), ordinary.stat('speed')), (8, 5))
        self.advance(branch, owner)
        self.assertEqual(owner.remaining_normal_move_distance(branch), 8)
        self.advance(branch, ordinary)
        self.assertTrue(branch.unit_in_weather('烈日', owner))
        self.assertFalse(owner.has_status('有期限的既有加速'))
        self.assertEqual(owner.stat('speed'), 6)
        atomic_json(Path('outcome.json'), dict(action=sun, base_under_sun=[6, 5],
                    boosted_under_sun=[8, 5], boosted_owner_after_expiry=owner.stat('speed'),
                    attacks=[unit.stat('attack') for unit in (owner, ordinary)]))


    def piercing_fixed_speed_reduction_cannot_lower_opossum_speed(self):
        actor, ordinary, enemy = (create_hero(code, player) for code, player in (
            ('excel_r186', 1), ('bard', 1), ('excel_r278', 2)))
        board = self.make_board([(actor, 6, 5), (ordinary, 5, 6), (enemy, 4, 5)], (enemy, actor, ordinary))
        ordinary.base_stats.speed = 6
        enemy.current_mana = 1
        actor.current_mana = ordinary.current_mana = 0
        self.assertEqual((actor.stat('speed'), ordinary.stat('speed')), (6, 6))
        self.save_board(board, actor, '同盘分别真实发动净魂，检验最终覆写减速与普通减速的共同边界')
        result = {}
        for target in (ordinary, actor):
            world = self.restore()
            caster = world.get_unit(enemy.unit_id)
            victim = world.get_unit(target.unit_id)
            cast = self.skill(caster, 'assassin_soul_cleanse', target_unit_id=victim.unit_id)
            self.play(world, cast)
            status = victim.get_status('净魂减速')
            result[target.hero_code] = dict(cast=cast, speed=victim.stat('speed'),
                                            status_duration=status.duration if status else None,
                                            mana=caster.current_mana)
        atomic_json(Path('outcome.json'), result)
        self.assertEqual((result['bard']['speed'], result['bard']['status_duration'], result['bard']['mana']),
                         (1, 2, 0.5))
        self.assertEqual((result['excel_r186']['speed'], result['excel_r186']['mana']), (6, 0.5))
