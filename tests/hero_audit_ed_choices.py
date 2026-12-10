"""R208 same-board hand versus full Standard choices on exact-thirty opportunities."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.ed_r208 import EdUnchainableActionsTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


Position = core.Position


class EdChoices(MirrorCommonAudit):
    def board(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, Position(x, y))
        for index in range(30 - len(pieces)):
            board.add_unit(create_hero('bard', 1), Position(1 + index % 13, 12 + index // 13))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), order[0])
        self.assertEqual(len(board.all_units()), 30)
        return board

    @staticmethod
    def strike(owner, target):
        return dict(type='attack', unit_id=owner.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    def standard(self, world, owner):
        before = (random.getstate(), world.chess_rng.getstate())
        observed = []
        with prediction_observer(observed.append):
            selection, chosen = ai.choose_turn_bundle_action(world, list(world.current_turn_bundle_units()), 'standard')
        self.assertEqual((random.getstate(), world.chess_rng.getstate()), before)
        self.assertIn(chosen, (None, owner))
        candidates = [row['actions'] for report in observed for row in report['candidates']
                      if row['actor'] == owner.unit_id]
        return selection, candidates[-1] if candidates else []

    @staticmethod
    def stats(owner):
        return tuple(owner.stat(name) for name in ('attack', 'defense', 'speed'))

    def compare(self, board, owner, hand, resolve, **diagnostics):
        expected = resolve(board, hand)
        world = self.restore()
        choice, rows = self.standard(world, world.get_unit(owner.unit_id))
        self.evidence(manual=hand, manual_result=expected, standard=choice, relevant_candidates=rows, **diagnostics)
        actual = resolve(world, choice)
        self.evidence(manual=hand, manual_result=expected, standard=choice, standard_result=actual,
                      relevant_candidates=rows, **diagnostics)
        self.assertEqual(actual, expected)
        return choice, rows

    def paid_shensu(self, board, host, seed):
        random.seed(seed)
        before = len(board.logs)
        self.play(board, self.skill(host, 'shensu'))
        return [line for line in board.logs[before:] if '掷埃德免魔硬币' in line]

    def standard_possesses_funded_host_for_real_public_payment_coin(self):
        owner, host, friendly, reserve = [create_hero(code, side) for code, side in
                                          (('excel_r208', 1), ('excel_r031', 2), ('bard', 1), ('bard', 2))]
        board = self.board([(owner, 5, 5), (host, 6, 5), (friendly, 5, 6), (reserve, 4, 5)],
                           (owner, host, reserve, friendly))
        host.max_health = host.current_hp = friendly.max_health = friendly.current_hp = 8
        host.current_mana, friendly.current_mana = 3, 3
        reserve.current_mana, reserve.shields = 0, 2
        self.play(board, self.strike(owner, reserve))
        self.assertEqual((owner.attacks_used, reserve.total_shields()), (1, 1))
        code = 'ed_possess'
        hand = self.skill(owner, code, target_unit_id=host.unit_id)
        friendly_choice = self.skill(owner, code, target_unit_id=friendly.unit_id)
        self.assertTrue(owner.get_skill(code).can_use(board, owner, friendly_choice)[0])
        self.assertTrue(owner.get_skill(code).can_use(board, owner, hand)[0])
        self.save_board(board, owner, '敌友均可合法附体。敌宿主有真实可支付神速，命中无伤，随后硬币正反面可复现。')

        tail = self.restore()
        self.play(tail, hand)
        tail_host, tail_owner = (tail.get_unit(unit.unit_id) for unit in (host, owner))
        self.advance(tail, tail_host)
        tail_before = tail_host.current_mana
        tails = self.paid_shensu(tail, tail_host, 0)
        self.assertEqual((tail_host.current_hp, tail_host.current_mana, self.stats(tail_owner),
                          tail_host.get_skill('shensu').uses_this_turn), (8, tail_before - 1, (1, 1, 1), 1))
        self.assertEqual(len(tails), 1)
        self.assertIn('照常付魔', tails[0])

        def finish(world, action):
            source, target = (world.get_unit(unit.unit_id) for unit in (owner, host))
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('target_unit_id')),
                             ('skill', code, target.unit_id))
            self.play(world, action)
            self.assertEqual((target.current_hp, source.attached_to_unit_id, source.player_id,
                              source.get_skill(code).uses_this_turn), (8, target.unit_id, 1, 1))
            self.assertFalse(world.blocks_position_for(source, mover=target))
            self.assertFalse(world.unit_can_be_selected(source, actor=target)[0])
            self.advance(world, target)
            mana = target.current_mana
            heads = self.paid_shensu(world, target, 1)
            self.assertEqual((target.current_hp, target.current_mana, self.stats(source),
                              target.get_skill('shensu').uses_this_turn), (4, mana, (2, 2, 2), 1))
            self.assertEqual(len(heads), 1)
            self.assertIn('免魔并半血', heads[0])
            return dict(untouched_at_attach=8, after_real_paid_skill_hp=4, mana_free=True, grew=[2, 2, 2],
                        once_public=True, spending_slot_used=True)

        self.compare(board, owner, hand, finish, tails=tails, tails_paid=True,
                     legal_but_riskier_ally=friendly_choice)

    def standard_holds_when_allied_possession_creates_a_real_lethal_threshold(self):
        owner, ally, finisher = [create_hero(code, side) for code, side in
                                (('excel_r208', 1), ('excel_r031', 1), ('bard', 2))]
        board = self.board([(owner, 5, 5), (ally, 6, 5), (finisher, 9, 5)], (owner, ally, finisher))
        owner.cannot_move = True
        ally.current_hp, ally.current_mana = 1.5, 3
        finisher.base_stats.attack, finisher.current_mana = 8, 0
        possess = self.skill(owner, 'ed_possess', target_unit_id=ally.unit_id)
        end = {'type': 'end_turn'}
        self.assertTrue(owner.get_skill('ed_possess').can_use(board, owner, possess)[0])
        self.save_board(board, owner, '无其他附体选项。友军下一手有可付费神速，半现血的正面会让原可存活的敌军普攻致命。')

        def sequence(world, action):
            source, target, enemy = (world.get_unit(unit.unit_id) for unit in (owner, ally, finisher))
            self.play(world, action)
            if world.current_turn_unit() is not target:
                self.advance(world, target)
            logs = self.paid_shensu(world, target, 1)
            after_skill = target.current_hp
            self.advance(world, enemy)
            self.play(world, self.strike(enemy, target))
            survives = target.unit_id in world.units
            return dict(after_skill_hp=after_skill, survives=survives, hp=target.current_hp if survives else 0,
                        heads=len(logs), ed_stats=list(self.stats(source)))

        paid = sequence(self.restore(), possess)
        self.assertEqual(paid, dict(after_skill_hp=0.75, survives=False, hp=0, heads=1, ed_stats=[2, 2, 2]))
        expected = sequence(board, end)
        self.assertEqual(expected, dict(after_skill_hp=1.5, survives=True, hp=0.5, heads=0, ed_stats=[1, 1, 1]))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        actual = sequence(trial, choice)
        self.evidence(manual=end, manual_result=expected, paid=possess, paid_result=paid, standard=choice,
                      standard_result=actual, relevant_candidates=rows)
        self.assertEqual(actual, expected)

    def standard_detaches_on_original_turn_to_reach_a_real_attack_instead_of_an_immune_foe(self):
        owner, host, victim, immune = [create_hero(code, side) for code, side in
                                       (('excel_r208', 1), ('excel_r031', 2), ('bard', 2), ('bard', 2))]
        board = self.board([(owner, 5, 5), (host, 6, 5), (victim, 8, 5), (immune, 4, 3)],
                           (owner, host, victim, immune))
        host.current_hp = host.max_health = 8
        host.current_mana = 3
        victim.current_hp, victim.base_stats.defense, victim.current_mana = 0.5, 2, 0
        immune.current_mana, immune.physical_immunity = 0, True
        self.play(board, self.skill(owner, 'ed_possess', target_unit_id=host.unit_id))
        self.advance(board, host)
        self.paid_shensu(board, host, 1)
        self.assertEqual(self.stats(owner), (2, 2, 2))
        code = 'ed_detach'
        hand = self.skill(owner, code, x=7, y=5)
        foil = self.skill(owner, code, x=5, y=4)
        with self.assertRaises(core.ActionError):
            board.perform_action(hand)
        self.advance(board, owner)
        victim.current_hp = 0.5
        victim.current_mana = immune.current_mana = 0
        want, worse = Position(7, 5), Position(5, 4)
        blocked = set(board.neighbors(host.position)) - {want, worse}
        board.blocked_cells.update((position.x, position.y) for position in blocked)
        self.assertCountEqual(owner.get_skill(code).destinations(board, owner), [want, worse])
        self.assertEqual((owner.player_id, host.player_id), (1, 2))
        self.save_board(board, owner, '真实附敌并增长后回本人轮。两个合法落格都邻近宿主；西北多一名物免敌，东边可当轮实杀。')

        missed = self.restore()
        self.play(missed, foil)
        absent, immune_foe = (missed.get_unit(unit.unit_id) for unit in (owner, immune))
        with self.assertRaises(core.ActionError):
            missed.perform_action(self.strike(absent, victim))
        immune_before = immune_foe.current_hp
        self.play(missed, self.strike(absent, immune_foe))
        self.assertEqual(immune_foe.current_hp, immune_before)

        def finish(world, action):
            source, previous = (world.get_unit(unit.unit_id) for unit in (owner, host))
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('unit_id')),
                             ('skill', code, source.unit_id))
            self.play(world, action)
            self.assertEqual((source.position, source.player_id, source.get_skill(code).uses_this_turn), (want, 1, 1))
            self.assertIsNone(source.get_status('埃德附体'))
            self.assertIsNone(previous.get_status('埃德附体宿主'))
            self.assertFalse(source.get_skill('ed_possess').can_use(world, source)[0])
            self.play(world, self.strike(source, victim))
            self.assertNotIn(victim.unit_id, world.units)
            return dict(landing=source.position.to_dict(), actual_kill=True, original_controller=1,
                        cannot_reattach_same_turn=True)

        self.compare(board, owner, hand, finish, legal_landing_foil=foil, foil_hits_immune_for_no_damage=True)

    def standard_chooses_a_real_unreactable_attack_that_lifesteals(self):
        owner, victim, ward = [create_hero(code, side) for code, side in
                               (('excel_r208', 1), ('bard', 2), ('bard', 2))]
        board = self.board([(owner, 5, 5), (victim, 6, 5), (ward, 5, 6)], (owner, victim, ward))
        owner.current_hp, owner.max_health, owner.cannot_move = 1, 2, True
        victim.current_hp, victim.base_stats.defense, victim.current_mana = 0.5, 1, 1
        ward.current_mana, ward.shields = 0, 1
        hand, shielded = self.strike(owner, victim), self.strike(owner, ward)
        self.save_board(board, owner, '真普攻命中即可夺回1/4血并击杀。敌诗人的付费保护实可回应无特性对照，但埃德封反应。')

        control = self.restore()
        source, target = (control.get_unit(unit.unit_id) for unit in (owner, victim))
        source.traits.remove(next(trait for trait in source.traits if isinstance(trait, EdUnchainableActionsTrait)))
        control.perform_action(hand)
        options = {option.action_code for option in control.pending_chain.options_by_unit[target.unit_id]}
        self.assertIn('protection', options)
        self.play(control, dict(type='chain_react', action_code='protection', unit_id=target.unit_id,
                                target_unit_ids=[target.unit_id]))
        self.assertEqual((target.current_hp, source.current_hp), (0.5, 1))

        lost = self.restore()
        probe_source, probe_ward = (lost.get_unit(unit.unit_id) for unit in (owner, ward))
        self.play(lost, shielded)
        self.assertEqual((probe_source.current_hp, probe_ward.total_shields()), (1, 0))

        times = []

        def finish(world, action):
            source, target = (world.get_unit(unit.unit_id) for unit in (owner, victim))
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('target_unit_id')),
                             ('attack', source.unit_id, target.unit_id))
            queued = world.build_queued_action(action)
            self.assertEqual(world.available_reaction_options(target, queued), [])
            wall, cpu = perf_counter(), process_time()
            world.perform_action(action)
            self.assertIsNone(world.pending_chain)
            self.settle(world)
            times.append([(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000])
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual((source.current_hp, source.attacks_used), (1.25, 1))
            return dict(kill=True, healer_hp=1.25, target_cannot_chain=True)

        action, rows = self.compare(board, owner, hand, finish, shield_prevents_heal=True,
                                    actual_reacting_foil=sorted(options))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=sum(item['payload'].get('type') == 'attack' for item in rows),
                    choice=action, samples_wall_cpu_ms=[times[-1]],
                    verified_components=['AttackLifeStealTrait', 'EdUnchainableActionsTrait'],
                    selection='正式普攻击杀原可连锁保护自己的敌军并实吸1/4血'))
