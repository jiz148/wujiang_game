"""R178 real blocked hits, Castle half-pierce and complete clan substitution."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.corpse_knight import CorpseSoldier
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ZanciTraitsAudit(MirrorCommonAudit):
    seal = '斩次挡击封攻'

    @staticmethod
    def attack(actor, target=None, **extra):
        if target is not None:
            extra['target_unit_id'] = target.unit_id
        return dict(type='attack', unit_id=actor.unit_id, **extra)

    @staticmethod
    def move(actor, x, y):
        return dict(type='move', unit_id=actor.unit_id, x=x, y=y)

    @staticmethod
    def choice(actor, answer):
        return dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=answer)

    @staticmethod
    def standard_turn(board, actor):
        reports = []
        with prediction_observer(reports.append):
            action, _ = ai.choose_turn_bundle_action(board, board.current_turn_bundle_units(), 'standard')
        candidates = [r['actions'] for report in reports for r in report['candidates'] if r['actor'] == actor.unit_id]
        return action, len(candidates[-1]) if candidates else 0

    @staticmethod
    def attack_only(actor):
        actor.current_mana, actor.cannot_move = 0, True
        actor.get_skill('zanci_ambush').cooldown_remaining = 2
        actor.get_skill('zanci_time_stop').uses_this_battle = 1

    def standard_attacks_two_shields_to_push_and_seal_both(self):
        actor = create_hero('excel_r178', 1)
        straight, diagonal, other = [create_hero('bard', 2) for _ in range(3)]
        board = self.make_board([(actor, 5, 5), (straight, 6, 5), (diagonal, 6, 4), (other, 4, 5)], (actor, straight))
        self.attack_only(actor)
        board.blocked_cells.add((8, 2))
        for unit in (straight, diagonal, other):
            unit.shields, unit.current_mana = 1, 0
        straight.base_stats.attack = diagonal.base_stats.attack = 5
        self.save_board(board, actor, '两个高攻敌人有盾，东向一次可同时推封；向左仅能推封一人')

        alternative = self.restore()
        self.play(alternative, self.attack(actor, choice_code='left'))
        self.assertEqual(alternative.get_unit(other.unit_id).position, core.Position(2, 5))
        self.assertFalse(alternative.get_unit(straight.unit_id).has_status(self.seal))

        def resolve(world, action, *, measure=False):
            units = [world.get_unit(u.unit_id) for u in (straight, diagonal, other)]
            wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual([u.position for u in units], [core.Position(8, 5), core.Position(7, 3), core.Position(4, 5)])
            self.assertEqual([u.total_shields() for u in units], [0, 0, 1])
            self.assertEqual([u.current_hp for u in units], [1, 1, 1])
            self.assertEqual([u.has_status(self.seal) for u in units], [True, True, False])
            return dict(positions=[u.position.to_dict() for u in units], hp=[u.current_hp for u in units],
                        sealed=[u.has_status(self.seal) for u in units]), elapsed if measure else None

        manual_choice = self.attack(actor, choice_code='right')
        manual, _ = resolve(board, manual_choice)
        restored = self.restore()
        picked, candidates = self.standard_turn(restored, restored.get_unit(actor.unit_id))
        atomic_json(Path('outcome.json'), dict(manual=manual_choice, manual_result=manual, standard_choice=picked))
        self.assertEqual(picked.get('type'), 'attack')
        self.assertIn(picked.get('choice_code'), ('right', 'up_right'))
        standard, elapsed = resolve(restored, picked, measure=True)
        self.assertEqual(standard, manual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    seed=self.audit_spec['seed'], candidates=candidates, choice=picked,
                    verified_components=['ZanciBlockedRecoilTrait'], samples_wall_cpu_ms=[elapsed],
                    selection='实际标准弧形普攻击中两层独立敌盾，分别推封两人'))
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=standard, standard_choice=picked))

    def blocked_landing_still_seals_until_that_targets_turn_ends(self):
        actor, defender, ally, witness = [create_hero(code, side) for code, side in (
            ('excel_r178', 1), ('bard', 2), ('bard', 1), ('elite_soldier', 2))]
        board = self.make_board([(actor, 5, 5), (defender, 6, 5), (ally, 9, 5), (witness, 11, 5)],
                                (actor, ally, defender, witness))
        board.blocked_cells.add((7, 5))
        actor.current_mana, defender.current_mana, defender.shields = 0, 2, 1
        ally.base_stats.attack = 5
        self.play(board, self.attack(actor, choice_code='right'))
        self.assertEqual((defender.position, defender.current_hp, defender.total_shields()), (core.Position(6, 5), 1, 0))
        self.assertTrue(defender.has_status(self.seal))
        self.advance(board, ally)
        self.assertTrue(defender.has_status(self.seal))
        board.perform_action(self.attack(ally, defender))
        self.assertEqual(board.pending_chain.current_unit_id(), defender.unit_id)
        self.assertIn('protection', {r['action_code'] for r in board.reaction_snapshot_for(defender)['actions']})
        self.play(board, dict(type='chain_react', unit_id=defender.unit_id, action_code='protection'))
        self.assertEqual((defender.current_hp, defender.current_mana), (1, 1))
        self.advance(board, defender)
        self.assertTrue(defender.has_status(self.seal))
        strike = self.attack(defender, actor)
        buff = self.skill(defender, 'defend_twice', target_unit_id=defender.unit_id)
        for rejected in (strike, buff):
            with self.assertRaises(core.ActionError):
                board.perform_action(rejected)
        self.play(board, self.move(defender, 6, 6))
        self.assertEqual((defender.position, defender.attacks_used, defender.current_mana), (core.Position(6, 6), 0, 1))
        self.advance(board, witness)
        self.assertFalse(defender.has_status(self.seal))
        self.advance(board, defender)
        self.play(board, buff)
        self.play(board, strike)
        self.assertEqual((defender.attacks_used, defender.get_skill('defend_twice').uses_this_battle, actor.current_hp),
                         (1, 1, 0.75))
        atomic_json(Path('outcome.json'), dict(blocked_landing=True, kept_passive_protection=True,
                    next_turn_move=defender.position.to_dict(), final_target_hp=actor.current_hp))

    def weather_attack_board(self, *, inside=True, evader=False):
        actor, castle = create_hero('excel_r178', 1), create_hero('excel_r177', 1)
        target = create_hero('excel_r168' if evader else 'bard', 2)
        world = self.make_board([(actor, 5, 5), (target, 6, 5), (castle, 10 if inside else 11, 5)], (actor, target))
        if len(world.all_units()) > 30:
            extra = next(unit for unit in world.all_units() if unit.position == core.Position(1, 12))
            world.remove_unit(extra)
        self.attack_only(actor)
        self.assertEqual(world.unit_in_weather('紫炎的霞城', actor), inside)
        self.assertEqual(actor.stat('attack'), 5)
        target.base_stats.defense, target.current_mana, target.shields = 4, 0.5 if evader else 0, 1
        return world, actor, target

    def purple_weather_breaks_one_shield_and_deals_reduced_real_damage(self):
        dry, outsider, dry_target = self.weather_attack_board(inside=False)
        self.play(dry, self.attack(outsider, choice_code='right'))
        self.assertEqual((dry_target.current_hp, dry_target.total_shields(), dry_target.position), (1, 0, core.Position(8, 5)))
        self.assertTrue(dry_target.has_status(self.seal))
        battle, actor, target = self.weather_attack_board()
        cast = self.attack(actor, choice_code='right')
        self.save_board(battle, actor, '同样攻5对守4。紫炎霞城内一层盾应被消耗并继续按攻4结算')
        self.play(battle, cast)
        self.assertEqual((target.current_hp, target.total_shields(), target.position), (0.5, 0, core.Position(6, 5)))
        self.assertFalse(target.has_status(self.seal))
        world = self.restore()
        selected, _ = self.standard_turn(world, world.get_unit(actor.unit_id))
        self.assertEqual(selected.get('type'), 'attack')
        self.play(world, selected)
        final = world.get_unit(target.unit_id)
        self.assertEqual((final.current_hp, final.total_shields(), final.position), (0.5, 0, core.Position(6, 5)))
        self.assertFalse(final.has_status(self.seal))
        atomic_json(Path('outcome.json'), dict(outside_hp=dry_target.current_hp, outside_sealed=True,
                    inside_hp=final.current_hp, inside_sealed=False, standard=selected, shield_left=final.total_shields()))

    def weather_half_pierce_does_not_hide_the_real_evasion_window(self):
        board, actor, target = self.weather_attack_board(evader=True)
        attack = self.attack(actor, choice_code='right')
        receipt = board.build_queued_action(attack)
        board.perform_action(attack)
        options = [] if board.pending_chain is None else board.reaction_snapshot_for(target)['actions']
        atomic_json(Path('outcome.json'), dict(declared_half=receipt.payload.get('half_ignore_shield'),
                    recipient=target.unit_id, options=[r['action_code'] for r in options], hp=target.current_hp))
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), target.unit_id)
        self.assertIn('evasion', {r['action_code'] for r in options})
        self.play(board, dict(type='chain_react', unit_id=target.unit_id, action_code='evasion', x=7, y=5))
        self.assertEqual((target.position, target.total_shields(), target.current_hp), (core.Position(7, 5), 1, 1))
        self.assertFalse(target.has_status(self.seal))
        atomic_json(Path('outcome.json'), dict(position=target.position.to_dict(), hp=target.current_hp,
                    shields=target.total_shields(), sealed=target.has_status(self.seal), options=[r['action_code'] for r in options]))

    def a_dodge_after_half_pierce_is_not_a_shield_block(self):
        board, actor, target = self.weather_attack_board()
        target.dodge_charges = 1
        self.play(board, self.attack(actor, choice_code='right'))
        atomic_json(Path('outcome.json'), dict(position=target.position.to_dict(), hp=target.current_hp,
                    shields=target.total_shields(), dodge=target.dodge_charges, sealed=target.has_status(self.seal)))
        self.assertEqual((target.current_hp, target.total_shields(), target.dodge_charges), (1, 0, 0))
        self.assertEqual(target.position, core.Position(6, 5))
        self.assertFalse(target.has_status(self.seal))

    def clan_speed_uses_both_sides_display_names_and_live_distance(self):
        actor, killer, original = [create_hero(code, side) for code, side in (
            ('excel_r178', 1), ('bard', 2), ('bard', 2))]
        original.name = '原侧紫炎'
        board = self.make_board([(actor, 5, 5), (killer, 8, 10), (original, 15, 5)], (actor, killer, original))
        actor.current_mana, killer.current_mana, killer.base_stats.attack = 0, 0, 6
        self.assertEqual(actor.stat('speed'), 3)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.move(actor, 9, 5))
        summon = CorpseSoldier(1, actor.unit_id)
        summon.name = '六武冢召唤物'
        board.summon_unit(summon, core.Position(5, 10), summoner=actor)
        self.assertTrue(summon.is_summon)
        self.assertEqual(actor.stat('speed'), 4)
        self.play(board, self.move(actor, 9, 5))
        self.assertEqual((actor.position, actor.normal_move_steps_used), (core.Position(9, 5), 4))
        clone = StandardCloneSummon(2, original)
        board.summon_unit(clone, core.Position(14, 5), summoner=original)
        self.assertTrue(clone.is_clone)
        self.assertIn('紫炎', clone.name)
        self.assertEqual(actor.stat('speed'), 4)
        self.advance(board, killer)
        self.play(board, self.attack(killer, summon))
        self.assertNotIn(summon.unit_id, board.units)
        self.assertEqual(actor.stat('speed'), 4)
        self.advance(board, actor)
        self.play(board, self.move(actor, 8, 5))
        self.assertEqual((board.distance_between_units(actor, clone), actor.stat('speed')), (6, 3))
        atomic_json(Path('outcome.json'), dict(ally_summon_removed=summon.unit_id, enemy_clone=clone.unit_id,
                    last_position=actor.position.to_dict(), out_of_range_speed=actor.stat('speed')))

    def clan_guard_board(self, *, victim_side=1, hp=0.25, shield=False, named=True, far=False):
        actor, attacker, target = [create_hero(code, side) for code, side in (
            ('excel_r178', 1), ('excel_r283', 3-victim_side), ('bard', victim_side))]
        if named:
            target.name = '战线紫炎'
        victim_x = 11 if far else 10
        board = self.make_board([(actor, 5, 5), (attacker, victim_x+1, 5), (target, victim_x, 5)], (attacker, actor, target))
        actor.max_health = actor.current_hp = 2
        attacker.current_mana, attacker.base_stats.attack = 0, 5
        target.max_health, target.current_hp, target.current_mana, target.shields = max(1, hp), hp, 0, int(shield)
        incoming = self.attack(attacker, target)
        board.perform_action(incoming)
        for _ in range(16):
            if board.pending_chain is None or board.pending_damage_choice is not None:
                break
            board.perform_action(dict(type='chain_skip'))
        return board, actor, target, incoming

    def clan_guard_standard_saves_a_named_ally_and_takes_damage_and_poison(self):
        board, actor, friend, incoming = self.clan_guard_board()
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['choice_context']['target_unit_id']),
                         ('optional_unit_selection', actor.unit_id, friend.unit_id))
        self.assertIn('protect', prompt['options'])
        self.assertEqual((actor.current_hp, friend.current_hp), (2, 0.25))
        self.save_board(board, actor, '实普攻致命，五格边界同名友军可保，斩次足以代受一血与剧毒')
        declined = self.restore()
        self.play(declined, self.choice(actor, 'decline'))
        self.assertNotIn(friend.unit_id, declined.units)

        def resolve(world, command):
            owner, beneficiary = (world.get_unit(unit.unit_id) for unit in (actor, friend))
            self.play(world, command)
            self.assertEqual((owner.current_hp, beneficiary.current_hp), (1, 0.25))
            self.assertTrue(owner.has_status('剧毒计数点'))
            self.assertFalse(beneficiary.has_status('剧毒计数点'))
            return dict(actor_hp=owner.current_hp, friend_hp=beneficiary.current_hp,
                        actor_poisoned=True, friend_poisoned=False)

        control = self.choice(actor, 'protect')
        manual = resolve(board, control)
        world = self.restore()
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_damage_choice_action(world)
        selection = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=manual, standard_choice=selected))
        self.assertEqual(selected, control)
        standard = resolve(world, selected)
        self.assertEqual(standard, manual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(prompt['options']), choice=selected,
                    verified_components=['ZanciClanTrait'], samples_wall_cpu_ms=[selection],
                    selection='真实致命伤害进入代受可选提示，标准AI选择保全同名队友'))
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=manual, standard=standard, standard_choice=selected))

    def clan_guard_checks_lethality_and_range_and_standard_declines_to_save_enemy(self):
        for options in (dict(hp=2), dict(shield=True), dict(named=False), dict(far=True)):
            battle, _, target, _ = self.clan_guard_board(**options)
            self.assertIsNone(battle.pending_damage_choice)
            self.assertEqual(target.current_hp, 1 if 'hp' in options else 0.25 if 'shield' in options else 0)
        world, actor, enemy, incoming = self.clan_guard_board(victim_side=2)
        self.assertIsNotNone(world.pending_damage_choice)
        self.assertEqual(world.pending_damage_choice['choice_context']['target_unit_id'], enemy.unit_id)
        self.save_board(world, actor, '敌对同名原受体也触发提示，手动允许代受，标准AI能保留自己')
        accepted = self.restore()
        self.play(accepted, self.choice(actor, 'protect'))
        self.assertEqual((accepted.get_unit(actor.unit_id).current_hp, accepted.get_unit(enemy.unit_id).current_hp), (1, 0.25))
        selected = ai.choose_damage_choice_action(world)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, standard_choice=selected, manual_protect=True))
        self.assertEqual(selected, self.choice(actor, 'decline'))
        self.play(world, selected)
        self.assertNotIn(enemy.unit_id, world.units)
        self.assertEqual(actor.current_hp, 2)
