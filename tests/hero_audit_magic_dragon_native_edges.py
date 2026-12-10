"""R205 die births, overlapping decoys, and Dragon Mark via public actions."""

import random
from pathlib import Path

from hero_audit_hammer_dragon_native_edges import HammerDragonNativeEdges
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.magic_dragon import DragonPlush, DragonPlushAura
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MagicDragonNativeEdges(HammerDragonNativeEdges):
    @staticmethod
    def outcome(**values):
        atomic_json(Path('outcome.json'), values)

    @staticmethod
    def birth_choice(actor, target):
        return dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=target)

    def birth(self, board, actor, chosen, *, seed, test_decline=False):
        skill = actor.get_skill('dragon_plush')
        allowed = set(chosen)
        walls = {(cell.x, cell.y) for cell in skill.legal_cells(board, actor) if cell not in allowed}
        self.assertTrue(allowed.issubset(skill.legal_cells(board, actor)))
        before = set(board.units)
        board.blocked_cells.update(walls)
        try:
            random.seed(seed)
            board.perform_action(self.skill(actor, skill.code))
            for index, cell in enumerate(chosen):
                prompt = board.pending_damage_choice
                self.assertIsNotNone(prompt)
                self.assertEqual((prompt['kind'], prompt['unit_id']),
                                 ('required_placement', actor.unit_id))
                option = f'{cell.x},{cell.y}'
                self.assertCountEqual(prompt['options'], [f'{p.x},{p.y}' for p in chosen[index:]])
                if test_decline and index == 0:
                    with self.assertRaises(ActionError):
                        board.perform_action(self.birth_choice(actor, 'decline'))
                board.perform_action(self.birth_choice(actor, option))
            self.settle(board)
        finally:
            board.blocked_cells.difference_update(walls)
        self.assertIsNone(board.pending_damage_choice)
        created = [unit for unit in board.all_units() if unit.unit_id not in before]
        self.assertCountEqual([unit.position for unit in created], chosen)
        for child in created:
            self.assertIsInstance(child, DragonPlush)
            self.assertEqual((child.summoner_id, board.unit_turn_slot_id(child)),
                             (actor.unit_id, actor.unit_id))
        return {unit.position: unit for unit in created}

    def try_action(self, board, action):
        try:
            self.play(board, action)
        except ActionError as error:
            return str(error)
        return None

    def public_die_births_fill_two_slots_and_register_actual_targeting(self):
        mage, foe = create_hero('excel_r205', 1), create_hero('excel_r380', 2)
        board = self.fixture([(mage, Position(6, 6)), (foe, Position(8, 6))], (mage, foe), reserved=2)
        mage.current_mana = 0
        chosen = [Position(7, 6), Position(5, 6)]
        created = self.birth(board, mage, chosen, seed=0, test_decline=True)  # Public 4.
        self.assertEqual(len(board.units), 30)
        self.assertEqual(mage.current_mana, 0)
        observed = [
            (child.position.to_dict(), child.stat('attack'), child.stat('defense'), child.stat('speed'),
             child.max_mana(), child.name, child.summoner_id)
            for child in created.values()
        ]
        for _, attack, defense, speed, mana, name, summoner in observed:
            self.assertEqual((attack, defense, speed, mana, summoner), (0, 4, 3, 0, mage.unit_id))
            self.assertIn('龙族', name)
        auras = [effect for effect in board.field_effects if isinstance(effect, DragonPlushAura)]
        self.assertCountEqual([aura.source_unit_id for aura in auras],
                              [child.unit_id for child in created.values()])
        self.assertTrue(all(aura.covers(board, foe) for aura in auras))
        skill = mage.get_skill('dragon_plush')
        no_slots = {(cell.x, cell.y) for cell in skill.legal_cells(board, mage)}
        board.blocked_cells.update(no_slots)
        before = (skill.uses_this_turn, mage.current_mana, len(board.units))
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(mage, 'dragon_plush'))
        self.assertEqual((skill.uses_this_turn, mage.current_mana, len(board.units)), before)
        board.blocked_cells.difference_update(no_slots)
        self.advance(board, foe)
        blocked = self.try_action(board, dict(type='attack', unit_id=foe.unit_id,
                                              target_unit_id=mage.unit_id))
        child = created[chosen[0]]
        hp = child.current_hp
        foe.base_stats.attack = 5
        self.play(board, dict(type='attack', unit_id=foe.unit_id, target_unit_id=child.unit_id))
        self.outcome(public_events=[line for line in board.logs if 'DRPLUSH掷出' in line or '2/4只' in line],
                     created=observed, denied_ordinary=blocked, hit_child_hp=child.current_hp,
                     actual_units=len(board.units), no_slot_cost_delta=mage.current_mana-before[1])
        self.assertIn('DRPLUSH诱敌', blocked or '')
        self.assertLess(child.current_hp, hp)
        self.assertEqual(sum('DRPLUSH掷出 4' in line for line in board.logs), 1)
        self.assertEqual(sum('2/4只DRPLUSH' in line for line in board.logs), 1)

    def live_decoy_union_by_summoner_and_by_covering_geometry(self):
        a, b = Position(7, 6), Position(5, 6)

        def replay(separate_summoners, x, which):
            mage, second, foe = (create_hero(code, side) for code, side in (
                ('excel_r205', 1), ('excel_r205', 1), ('excel_r380', 2)))
            board = self.fixture([(mage, Position(6, 6)), (second, Position(4, 7)),
                                  (foe, Position(x, 6))], (mage, second, foe), reserved=2)
            foe.base_stats.attack_range = 6
            foe.base_stats.attack = 5
            if separate_summoners:
                first_child = self.birth(board, mage, [a], seed=2)[a]
                self.advance(board, second)
                second_child = self.birth(board, second, [b], seed=2)[b]
            else:
                children = self.birth(board, mage, [a, b], seed=1)
                first_child, second_child = children[a], children[b]
            self.advance(board, foe)
            auras = {effect.source_unit_id: effect for effect in board.field_effects
                     if isinstance(effect, DragonPlushAura)}
            covered = [auras[child.unit_id].covers(board, foe) for child in (first_child, second_child)]
            child = first_child if which == 'A' else second_child
            self.assertTrue(board.unit_target_in_range_and_line(foe, child, 6))
            distance = board.distance_between_units(foe, child)
            shackle = foe.get_skill('penitent_shackle')
            payload = self.skill(foe, shackle.code, target_unit_id=child.unit_id)
            self.assertEqual(shackle.get_target_units_for_payload(board, foe, payload), [child])
            ordinary = None
            if any(covered):
                ordinary = self.try_action(board, dict(type='attack', unit_id=foe.unit_id,
                                                        target_unit_id=mage.unit_id))
                self.assertIn('DRPLUSH诱敌', ordinary or '')
                self.assertEqual(foe.attacks_used, 0)
            hp = child.current_hp
            base_speed = child.stat('speed')
            spell = self.try_action(board, payload)
            speed_loss = base_speed - child.stat('speed')
            applied = child.has_status('枷锁荆棘')
            attack = self.try_action(board, dict(type='attack', unit_id=foe.unit_id,
                                                  target_unit_id=child.unit_id))
            return dict(separate_summoners=separate_summoners, x=x, which=which, covered=covered,
                        distance=distance, ordinary_rejection=ordinary,
                        attack_rejection=attack, skill_rejection=spell,
                        actual_damage=hp-child.current_hp, actual_speed_loss=speed_loss,
                        new_status=applied, attack_uses=foe.attacks_used,
                        skill_uses=shackle.uses_this_turn,
                        both_owner_ids=[first_child.summoner_id, second_child.summoner_id])

        cases = []
        for separate in (False, True):
            cases.extend((replay(separate, 8, 'A'), replay(separate, 8, 'B'),
                          replay(separate, 9, 'A'), replay(separate, 9, 'B'),
                          replay(separate, 11, 'B')))
        self.outcome(cases=cases)
        for case in cases:
            self.assertEqual(case['separate_summoners'], len(set(case['both_owner_ids'])) == 2)
            expected_cover = {8: [True, True], 9: [True, False], 11: [False, False]}
            self.assertEqual(case['covered'], expected_cover[case['x']])
            if case['x'] == 9 and case['which'] == 'B':
                self.assertEqual(case['distance'], 4)
            self.assertIsNone(case['attack_rejection'])
            self.assertIsNone(case['skill_rejection'])
            self.assertEqual((case['actual_damage'], case['actual_speed_loss'], case['new_status'],
                              case['attack_uses'], case['skill_uses']), (1, 2, True, 1, 1))

    def mark_grants_capacity_then_four_real_natural_mana_ticks(self):
        mage, ally, enemy, ordinary, far = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('excel_r203', 1), ('excel_r204', 2), ('excel_r162', 2), ('excel_r154', 2)))
        board = self.fixture([(mage, Position(6, 6)), (ally, Position(4, 6)),
                              (enemy, Position(8, 6)), (ordinary, Position(6, 8)), (far, Position(11, 8))],
                             (mage, ally, enemy, ordinary, far), reserved=1)
        child_cell = Position(5, 5)
        child = self.birth(board, mage, [child_cell], seed=2)[child_cell]
        marked = (mage, ally, child, enemy)
        observed = (*marked, ordinary, far)
        for unit in observed:
            unit.current_mana = 0
        base = [(unit.max_mana(), unit.stat('speed')) for unit in observed]
        command = self.skill(mage, 'dragon_mark')
        declared = board.build_queued_action(command)
        self.assertCountEqual(declared.target_unit_ids, [unit.unit_id for unit in marked])
        self.play(board, command)

        def snapshot():
            return [[unit.get_status('龙纹').duration if unit.has_status('龙纹') else None,
                     unit.current_mana, unit.max_mana(), unit.stat('speed')] for unit in observed]

        rows = [snapshot()]
        for _ in range(5):
            self.advance(board, mage)
            rows.append(snapshot())
        self.outcome(units=len(board.units), base=base, clocks_mana_capacity_speed=rows,
                     logs=[line for line in board.logs if '因龙纹自然回魔' in line])
        self.assertEqual(tuple(line[0] for line in rows[0]), (5, 4, 4, 4, None, None))
        self.assertEqual([line[1] for line in rows[0]], [0] * len(observed), '魔+2只增加上限')
        self.assertEqual([(line[2], line[3]) for line in rows[0]],
                         [(cap+2, speed+2) if i < 4 else (cap, speed)
                          for i, (cap, speed) in enumerate(base)])
        for i, expected in enumerate(((4,3,3,3), (3,2,2,2), (2,1,1,1), (1,None,None,None),
                                      (None,None,None,None)), start=1):
            self.assertEqual(tuple(line[0] for line in rows[i][:4]), expected)
        self.assertEqual([line[1] for line in rows[1][:4]], [1, 1, 1, 1])
        self.assertEqual([line[1] for line in rows[2][:4]], [2, 2, 2, 2])
        self.assertEqual([line[1] for line in rows[3][:4]], [3, 3, 2, 3])
        self.assertEqual([line[1] for line in rows[4][:4]], [4, 4, 0, 4])
        self.assertEqual([line[1] for line in rows[5][:4]], [4, 4, 0, 4])
        self.assertEqual([(line[2], line[3]) for line in rows[5]], base)
        with self.assertRaises(ActionError):
            board.perform_action(command)

    def mark_uses_only_staying_original_recipients_after_chain(self):
        mage, reactor, old_edge, new_edge, entrant, leaver = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('excel_r231', 2), ('excel_r203', 1),
            ('excel_r203', 1), ('excel_r204', 1), ('excel_r203', 1)))
        origin, after = Position(6, 6), Position(5, 6)
        board = self.fixture([(mage, origin), (reactor, Position(7, 6)), (old_edge, Position(8, 8)),
                              (new_edge, Position(3, 4)), (entrant, Position(9, 4)), (leaver, Position(4, 7))],
                             (mage, reactor, old_edge, new_edge, entrant, leaver))
        reactor.current_mana = 1
        board.perform_action(self.skill(mage, 'dragon_mark'))
        chain = board.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(chain.current_unit_id(), reactor.unit_id)
        self.assertCountEqual(chain.queued_action.target_unit_ids,
                              [mage.unit_id, reactor.unit_id, old_edge.unit_id, leaver.unit_id])
        self.assertIn('knockback', {option.action_code for option in chain.options_by_unit[reactor.unit_id]})
        enter = Position(8, 4)
        self.assertEqual(len(chain.queued_action.target_cells), 25)
        self.assertIn(enter, chain.queued_action.target_cells)
        crossing = board.move_unit(entrant, enter, via_skill=True, forced=True, max_distance=1)
        self.assertFalse(crossing.cancelled)
        leaving = board.move_unit(leaver, Position(3, 7), via_skill=True, forced=True, max_distance=1)
        self.assertFalse(leaving.cancelled)
        self.assertIs(board.pending_chain, chain)
        self.play(board, dict(type='chain_react', unit_id=reactor.unit_id, action_code='knockback'))
        actual = dict(caster=mage.position.to_dict(), pay=1-reactor.current_mana,
                      old_edge=old_edge.has_status('龙纹'), new_edge=new_edge.has_status('龙纹'),
                      entrant=entrant.has_status('龙纹'), leaver=leaver.has_status('龙纹'))
        self.outcome(**actual)
        self.assertEqual(actual, dict(caster=after.to_dict(), pay=1, old_edge=True, new_edge=False,
                                      entrant=False, leaver=False))

    def mark_includes_caster_after_real_race_replacement(self):
        mage, ally, rewriter, witness = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('excel_r203', 1), ('excel_r380', 2), ('bard', 2)))
        board = self.fixture([(mage, Position(6, 5)), (ally, Position(4, 5)),
                              (rewriter, Position(7, 5)), (witness, Position(9, 7))],
                             (rewriter, mage, ally, witness))
        self.play(board, self.skill(rewriter, 'moon_dark_side', target_unit_id=mage.unit_id, option_code='人类'))
        self.assertEqual(mage.race, '人类')
        self.advance(board, mage)
        prior = mage.max_mana()
        command = self.skill(mage, 'dragon_mark')
        queued = board.build_queued_action(command)
        self.play(board, command)
        self.outcome(race=mage.race, declared=queued.target_unit_ids,
                     capacity_gain=mage.max_mana()-prior, marked=mage.has_status('龙纹'))
        self.assertCountEqual(queued.target_unit_ids, [mage.unit_id, ally.unit_id])
        self.assertEqual(mage.max_mana(), prior+2)
        self.assertTrue(mage.has_status('龙纹'))

    def stationary_free_summon_blocks_walk_but_allows_fly_leap(self):
        mage, enemy = create_hero('excel_r205', 1), create_hero('excel_r162', 2)
        board = self.fixture([(mage, Position(5, 5)), (enemy, Position(9, 6))],
                             (mage, enemy), reserved=2)
        mage.current_mana = 0
        self.play(board, self.move(mage, Position(6, 5)))
        self.birth(board, mage, [Position(7, 6)], seed=2)
        self.assertEqual(mage.current_mana, 0)
        self.advance(board, mage)
        mage.current_mana = 1
        self.birth(board, mage, [Position(7, 5)], seed=2)
        self.assertEqual((mage.current_mana, mage.moved_this_turn), (1, False))
        turn = board.turn_number
        self.assertFalse(board.action_snapshot_for(mage)['can_move'])
        with self.assertRaisesRegex(ActionError, '原地免费DRPLUSH'):
            board.perform_action(self.move(mage, Position(6, 4)))
        self.assertEqual((mage.position, mage.normal_move_actions_used), (Position(6, 5), 0))
        self.play(board, self.skill(mage, 'fly_leap', x=6, y=2))
        actual = dict(same_turn=board.turn_number == turn, mana_after_leap=mage.current_mana,
                      actual_landing=mage.position.to_dict(), summons=len(board.units)-28,
                      free_logs=[line for line in board.logs if '免费使用DRPLUSH' in line],
                      ordinary_move_rejected=True, ordinary_uses=mage.normal_move_actions_used)
        self.assertEqual((board.turn_number, mage.current_mana, mage.position),
                         (turn, 0, Position(6, 2)))
        self.advance(board, mage)
        self.assertTrue(board.action_snapshot_for(mage)['can_move'])
        self.play(board, self.move(mage, Position(6, 3)))
        self.assertEqual(mage.position, Position(6, 3))
        self.outcome(**actual, next_turn_walk=mage.position.to_dict())

