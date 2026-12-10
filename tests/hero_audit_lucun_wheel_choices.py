"""R211 true summon, wheel blast, mixed-area festival and final-damage choices."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_lucun_wall_choices import LucunChoices, Position, create_hero
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.golden_wheel_lucun import SunWheel, WheelBurnArea, WheelSunlight
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LucunWheelChoices(LucunChoices):
    def actual_summon(self, board, owner, anchor):
        self.play(board, self.skill(owner, 'sun_wheel_summon', **anchor.to_dict()))
        wheels = [unit for unit in board.all_units() if isinstance(unit, SunWheel)
                  and unit.summoner_id == owner.unit_id]
        self.assertEqual(len(wheels), 1)
        wheel = wheels[0]
        self.assertEqual((wheel.position, len(board.unit_cells(wheel))), (anchor, 9))
        return wheel

    def prepare_wheel(self, board, owner, wheel):
        if not wheel.can_take_turn_actions(board):
            self.advance(board, owner)
        self.assertTrue(wheel.can_take_turn_actions(board))

    def blast(self, wheel, x, y):
        return self.skill(wheel, 'sun_wheel_blast',
                          cells=[dict(x=col, y=row) for row in range(y, y + 4) for col in range(x, x + 4)])

    def standard_summons_sun_wheel_where_real_weather_and_blast_can_cover_three_enemies(self):
        owner, decoy = (create_hero(code, side) for code, side in (('excel_r211', 1), ('bard', 2)))
        enemies = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 7, 7), (decoy, 1, 7)]
        pieces.extend((enemy, 15, 6 + index) for index, enemy in enumerate(enemies))
        board = self.board(pieces, (owner, decoy, *enemies))
        owner.cannot_move = True
        for enemy in (decoy, *enemies):
            enemy.current_hp, enemy.base_stats.defense, enemy.current_mana = 0.5, 2, 0
        code = 'sun_wheel_summon'
        skill = owner.get_skill(code)
        left, right = Position(5, 8), Position(8, 6)
        self.assertTrue({left, right} <= set(skill.destinations(board, owner)))
        preserved = {Position(anchor.x + dx, anchor.y + dy) for anchor in (left, right)
                     for dx in range(3) for dy in range(3)}
        for other in skill.destinations(board, owner):
            if other in (left, right):
                continue
            cells = {Position(other.x + dx, other.y + dy) for dx in range(3) for dy in range(3)}
            obstruction = min(cells - preserved, key=lambda cell: (cell.y, cell.x))
            board.blocked_cells.add((obstruction.x, obstruction.y))
        self.assertCountEqual(skill.destinations(board, owner), [left, right])
        hand = self.skill(owner, code, **right.to_dict())
        self.save_board(board, owner, '只余两合法日轮锚点。左侧仅一名近敌，右侧的真实烈日及完整4×4能覆盖三名远敌。')

        inferior = self.restore()
        inferior_owner = inferior.get_unit(owner.unit_id)
        inferior_wheel = self.actual_summon(inferior, inferior_owner, left)
        self.prepare_wheel(inferior, inferior_owner, inferior_wheel)
        fields = [field for field in inferior.field_effects if isinstance(field, WheelSunlight)]
        self.assertEqual(len(fields), 1)
        self.assertTrue(all(enemy.position not in fields[0].affected_cells(inferior) for enemy in enemies))
        self.play(inferior, self.blast(inferior_wheel, 0, 5))
        self.assertNotIn(decoy.unit_id, inferior.units)
        self.assertTrue(all(enemy.unit_id in inferior.units for enemy in enemies))
        presence_receipt = {}

        def finish(world, command):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('unit_id')),
                             ('skill', code, source.unit_id))
            before_units = len(world.all_units())
            wall, cpu = perf_counter(), process_time()
            self.play(world, command)
            if world is not board:
                presence_receipt.update(requested_units=30, actual_units=before_units,
                                        after_action_units=len(world.all_units()), seed=self.audit_spec['seed'],
                                        candidates=2, choice=command,
                                        samples_wall_cpu_ms=[[(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]],
                                        verified_components=['WheelPresence'], selection='正式召轮生成局部烈日')
            wheel = next(unit for unit in world.all_units() if isinstance(unit, SunWheel) and unit.summoner_id == source.unit_id)
            field = next(field for field in world.field_effects if isinstance(field, WheelSunlight))
            local = set(field.affected_cells(world))
            ids = [enemy.unit_id for enemy in enemies if world.get_unit(enemy.unit_id).position in local]
            self.assertEqual((len(world.unit_cells(wheel)), len(world.all_units())), (9, 31))
            self.assertIn(wheel.position, (left, right))
            self.prepare_wheel(world, source, wheel)
            action = self.blast(wheel, 12, 6) if wheel.position == right else self.blast(wheel, 0, 5)
            self.play(world, action)
            return dict(wheel_anchor=wheel.position.to_dict(), covered_far_enemies=ids,
                        actual_kills_of_far_cluster=sum(enemy.unit_id not in world.units for enemy in enemies),
                        decoy_defeated=decoy.unit_id not in world.units, true_bodies_after_summon=31)

        self.compare_active(board, owner, hand, finish, real_left_only_defeated_decoy=True)
        atomic_json(Path('trigger.json'), presence_receipt)

    def standard_wheel_blast_selects_equivalent_enemy_cluster_without_allied_area_damage(self):
        owner, exposed = (create_hero(code, side) for code, side in (('excel_r211', 1), ('bard', 1)))
        foes = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 4, 6), (exposed, 11, 9)]
        pieces.extend((enemy, 11 + index, 7) for index, enemy in enumerate(foes))
        board = self.board(pieces, (owner, *foes, exposed), total=29)
        wheel = self.actual_summon(board, owner, Position(5, 5))
        self.prepare_wheel(board, owner, wheel)
        self.assertEqual(len(board.all_units()), 30)
        owner.cannot_move = owner.cannot_attack = True
        exposed.current_hp, exposed.current_mana, exposed.base_stats.defense = 0.5, 0, 2
        for enemy in foes:
            enemy.current_hp = enemy.max_health = 8
            enemy.base_stats.defense, enemy.current_mana, enemy.cannot_heal = 2, 0, True
        good, bad = self.blast(wheel, 10, 4), self.blast(wheel, 10, 6)
        self.assertCountEqual(board.build_queued_action(good).target_unit_ids, [foe.unit_id for foe in foes])
        self.assertCountEqual(board.build_queued_action(bad).target_unit_ids, [exposed.unit_id, *(foe.unit_id for foe in foes)])
        self.save_board(board, wheel, '正式召唤已完成共30单位。日轮两种4×4都命中同三敌，其中一条还会击破友军。')

        harmful = self.restore()
        self.play(harmful, bad)
        self.assertNotIn(exposed.unit_id, harmful.units)
        burn_receipt = {}

        def finish(world, command):
            source = world.get_unit(wheel.unit_id)
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('unit_id')),
                             ('skill', 'sun_wheel_blast', source.unit_id))
            queued = world.build_queued_action(command)
            self.assertCountEqual(queued.target_unit_ids, [foe.unit_id for foe in foes])
            self.play(world, command)
            self.assertEqual([world.get_unit(foe.unit_id).current_hp for foe in foes], [7, 7, 7])
            self.assertEqual(world.get_unit(exposed.unit_id).current_hp, 0.5)
            burn = [field for field in world.field_effects if isinstance(field, WheelBurnArea)]
            self.assertEqual(len(burn), 1)
            self.assertCountEqual(burn[0].affected_cells(world), queued.target_cells)
            self.assertFalse(source.get_skill('sun_wheel_blast').can_use(world, source, command)[0])
            self.advance(world, world.get_unit(foes[0].unit_id))
            self.assertEqual([world.get_unit(foe.unit_id).current_hp for foe in foes], [7, 7, 7])
            wall, cpu = perf_counter(), process_time()
            self.play(world, {'type': 'end_turn'})
            if world is not board:
                burn_receipt.update(requested_units=30, actual_units=len(world.all_units()), seed=self.audit_spec['seed'],
                                    candidates=len(foes), choice={'type': 'end_turn'},
                                    samples_wall_cpu_ms=[[(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]],
                                    verified_components=['WheelBurnArea'],
                                    selection='真敌轮末，实际三名敌方受体继续受余焰伤')
            self.assertEqual([world.get_unit(foe.unit_id).current_hp for foe in foes], [6, 6, 6])
            self.assertEqual(world.get_unit(exposed.unit_id).current_hp, 0.5)
            return dict(actual_initial_hp=[7, 7, 7], actual_enemy_turn_end_hp=[6, 6, 6],
                        ally_hp=0.5, second_cast_same_turn_rejected=True)

        self.compare_active(board, wheel, good, finish, true_harmful_4x4=bad, harmful_killed_ally=True)
        atomic_json(Path('trigger.json'), burn_receipt)

    def festival_board(self, *, willing):
        owner, ally, enemy, far = (create_hero(code, side) for code, side in
                                   (('excel_r211', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 4, 6), (ally, 9, 9), (enemy, 9, 3), (far, 14, 12)],
                           (owner, enemy, far, ally), total=29)
        wheel = self.actual_summon(board, owner, Position(5, 5))
        self.prepare_wheel(board, owner, wheel)
        owner.cannot_move = owner.cannot_attack = True
        empty = self.blast(wheel, 10, 0)
        self.assertEqual(board.build_queued_action(empty).target_unit_ids, [])
        self.play(board, empty)
        for unit in (owner, ally, wheel, enemy, far):
            unit.current_hp = unit.max_health = 4
        enemy.current_hp = far.current_hp = 3.5
        if willing:
            for unit in (owner, ally, wheel):
                unit.current_hp = 3.5
        return board, owner, ally, wheel, enemy, far

    def standard_festival_heals_owned_wheel_and_allies_despite_a_smaller_enemy_benefit(self):
        board, owner, ally, wheel, enemy, far = self.festival_board(willing=True)
        group = (owner, ally, wheel, enemy, far)
        hand = self.skill(owner, 'sun_wheel_festival')
        self.save_board(board, owner, '实有己方日轮。祭祀会治疗三名伤友以及一名伤敌，圈外伤敌不受益。')

        def finish(world, command):
            source = world.get_unit(owner.unit_id)
            self.assertEqual(command.get('skill_code'), 'sun_wheel_festival')
            mana = source.current_mana
            self.play(world, command)
            self.assertEqual(source.current_mana, mana)
            health = [world.get_unit(unit.unit_id).current_hp for unit in group]
            self.assertEqual(health, [3.75, 3.75, 3.75, 3.75, 3.5])
            skill = source.get_skill('sun_wheel_festival')
            self.assertEqual(skill.cooldown_remaining, 3)
            for remaining in (2, 1, 0):
                self.advance(world, source)
                self.assertEqual(skill.cooldown_remaining, remaining)
                if remaining:
                    with self.assertRaises(ActionError):
                        world.perform_action(command)
            self.play(world, command)
            self.assertEqual(skill.cooldown_remaining, 3)
            return dict(ally_gains=[0.25, 0.25, 0.25], enemy_gain=0.25, outside_gain=0,
                        cooldown=3, renewed_after_three_own_turns=True)

        self.compare_active(board, owner, hand, finish)

    def standard_festival_holds_when_the_only_real_healing_would_help_the_enemy(self):
        board, owner, _, _, enemy, far = self.festival_board(willing=False)
        hand = self.skill(owner, 'sun_wheel_festival')
        self.save_board(board, owner, '轮与友军都满血，只有圈内伤敌有治疗收益。真人反例可合法替敌补血，标准应保留。')
        early = self.restore()
        self.play(early, hand)
        self.assertEqual((early.get_unit(enemy.unit_id).current_hp, early.get_unit(far.unit_id).current_hp), (3.75, 3.5))
        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        selected, rows = self.standard(trial, source)
        self.evidence(manual=dict(type='end_turn'), paid_enemy_gains=0.25, standard=selected, candidates=rows)
        self.assertEqual(selected.get('type'), 'end_turn')
        self.play(trial, selected)
        self.assertEqual(trial.get_unit(enemy.unit_id).current_hp, 3.5)
        self.assertEqual(source.get_skill('sun_wheel_festival').cooldown_remaining, 0)

    def transfer_board(self, *, lethal):
        owner, threat = (create_hero(code, side) for code, side in (('excel_r211', 1), ('bard', 2)))
        board = self.board([(owner, 4, 6), (threat, 1, 6)], (owner, threat), total=29)
        wheel = self.actual_summon(board, owner, Position(5, 5))
        self.advance(board, threat)
        owner.current_hp, owner.max_health, owner.current_mana = (0.25 if lethal else 4), 4, 0
        wheel.current_hp, wheel.max_health = (4 if lethal else 0.75), 4
        threat.current_mana, threat.base_stats.attack = 0, 8
        board.perform_action(self.strike(threat, owner))
        return board, owner, wheel

    def compare_final_transfer(self, *, lethal):
        board, owner, wheel = self.transfer_board(lethal=lethal)
        prompt = board.pending_damage_choice
        self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['options']),
                         ('optional_unit_selection', owner.unit_id, [wheel.unit_id]))
        self.assertEqual(prompt['choice_context']['damage'], 1)
        transfer = dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=wheel.unit_id)
        decline = dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id='decline')
        hand, foil = (transfer, decline) if lethal else (decline, transfer)
        self.save_board(board, owner, '真实远射最终扣1血。终结前自由选择是否转给己方日轮。')
        control = self.restore()
        self.play(control, foil)
        self.assertNotIn(owner.unit_id if lethal else wheel.unit_id, control.units)

        def finish(world, answer):
            self.play(world, answer)
            source, body = world.units.get(owner.unit_id), world.units.get(wheel.unit_id)
            return dict(owner_hp=source.current_hp if source is not None else 0,
                        wheel_hp=body.current_hp if body is not None else 0,
                        owner_survived=source is not None, wheel_survived=body is not None,
                        transferred=answer.get('target_unit_id') == wheel.unit_id)

        expected = finish(board, hand)
        self.assertEqual((expected['owner_hp'], expected['wheel_hp']), (0.25, 3) if lethal else (3, 0.75))
        trial = self.restore()
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_damage_choice_action(trial)
        duration = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(manual=hand, manual_result=expected, actual_foil=foil, standard=choice)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, actual_foil=foil, standard=choice, standard_result=actual)
        self.assertEqual(actual, expected)
        if lethal:
            atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                        candidates=2, choice=choice, samples_wall_cpu_ms=[duration],
                        verified_components=['WheelDamageTransfer'],
                        selection='实际致死攻的最终血损选择交给能承受的己方日轮'))

    def standard_transfers_actual_lethal_blood_loss_to_a_wheel_that_survives(self):
        self.compare_final_transfer(lethal=True)

    def standard_keeps_its_wheel_when_transferring_a_minor_hit_would_destroy_it(self):
        self.compare_final_transfer(lethal=False)
