"""高傲食人魔的通用技能，使用正式结算和完整标准 AI。"""

import json
from hashlib import sha256
from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class OgreCommonAudit(MirrorCommonAudit):
    def make_board(self, pieces, turn_order):
        board = super().make_board(pieces, turn_order)
        board.fast_ai_simulation = False
        return board

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(actor, x, y):
        return dict(type='move', unit_id=actor.unit_id, x=x, y=y)

    @staticmethod
    def prior_specials(actor):
        actor.get_skill('ogre_eye').uses_this_battle = 1
        actor.get_skill('ogre_onslaught').cooldown_remaining = 1
        actor.get_skill('ogre_tripwire').cooldown_remaining = 2

    def pierce_double_break_is_better_than_an_ordinary_attack(self):
        ogre, near, far, witness = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.make_board([(ogre, 5, 5), (near, 6, 5), (far, 7, 5), (witness, 5, 9)],
                                (ogre, near, far, witness))
        self.prior_specials(ogre)
        ogre.current_hp, ogre.current_mana = 0.5, 1.5
        for unit in (near, far):
            unit.current_hp, unit.current_mana, unit.base_stats.defense = 0.25, 0, 2
        self.assertIn(near.unit_id, board.basic_attack_target_ids_for_payload(ogre))
        self.assertNotIn(far.unit_id, board.basic_attack_target_ids_for_payload(ogre))
        control = self.skill(ogre, 'pierce', cells=[near.position.to_dict(), far.position.to_dict()])

        def play(world, command):
            source = world.get_unit(ogre.unit_id)
            self.assertCountEqual(world.build_queued_action(command).target_unit_ids, (near.unit_id, far.unit_id))
            self.play(world, command)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (near, far)))
            self.assertIn(witness.unit_id, world.units)
            self.assertEqual((source.current_mana, source.current_hp, source.stat('defense'),
                              source.get_skill('ogre_eye').uses_this_battle), (5, source.max_health, 6, 0))
            return dict(destroyed=[near.unit_id, far.unit_id], guard=source.stat('defense'), mana=source.current_mana)

        self.compare(board, ogre, '两名残血敌人在同一条穿刺直线上，已结束的大招和冷却中的猛攻无法替代', control, play)

    def chained_enemy_can_be_attacked_before_its_turn(self):
        ogre, enemy, reserve = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(ogre, 4, 5), (enemy, 9, 5), (reserve, 11, 6)], (ogre, enemy, reserve))
        self.prior_specials(ogre)
        ogre.current_mana, ogre.cannot_move = 0.5, True
        enemy.current_mana, enemy.current_hp, enemy.base_stats.defense = 0, 0.25, 2
        skill = ogre.get_skill('chain_pull')
        cells = [dict(x=x, y=5) for x in range(5, 10)]
        control = self.skill(ogre, skill.code, cells=cells)
        self.assertNotIn(enemy.unit_id, board.basic_attack_target_ids_for_payload(ogre))

        def play(world, command):
            source, target = world.get_unit(ogre.unit_id), world.get_unit(enemy.unit_id)
            self.play(world, command)
            self.assertEqual((target.position, target.current_hp, source.current_mana,
                              source.get_skill('chain_pull').uses_this_turn), (core.Position(5, 5), 0.25, 0, 1))
            source.gain_mana(0.5)
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            self.play(world, self.attack(source, target))
            self.assertNotIn(target.unit_id, world.units)
            return dict(pulled_to=core.Position(5, 5).to_dict(), eliminated=target.unit_id)

        self.compare(board, ogre, '敌人位于五格末端，本体无法正常走到范内，链条拉近后本轮可击破', control, play)
        defended = self.restore()
        target = defended.get_unit(enemy.unit_id)
        target.shields = 1
        self.play(defended, control)
        self.assertEqual((target.position, target.total_shields(), target.current_hp), (core.Position(9, 5), 0, 0.25))
        walled = self.restore()
        walled.blocked_cells.add((5, 5))
        self.play(walled, control)
        self.assertEqual(walled.get_unit(enemy.unit_id).position, core.Position(9, 5))
        separated = self.restore()
        separated.blocked_cells.update((7, y) for y in range(separated.height))
        self.play(separated, control)
        self.assertEqual((separated.get_unit(enemy.unit_id).position,
                          separated.get_unit(ogre.unit_id).get_skill('chain_pull').uses_this_turn),
                         (core.Position(9, 5), 1))
        crowded = self.restore()
        first = crowded.get_unit(reserve.unit_id)
        first.position = core.Position(7, 5)
        self.play(crowded, control)
        self.assertEqual((first.position, crowded.get_unit(enemy.unit_id).position),
                         (core.Position(5, 5), core.Position(9, 5)))

    def leap_crosses_friendly_bodies_and_opens_a_real_attack(self):
        ogre, ally, enemy, reserve = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(ogre, 4, 5), (ally, 5, 5), (enemy, 8, 5), (reserve, 11, 8)],
                                (ogre, enemy, reserve))
        self.prior_specials(ogre)
        ogre.current_mana, enemy.current_mana, enemy.current_hp = 1, 0, 0.25
        enemy.base_stats.defense = 2
        ogre.get_skill('chain_pull').uses_this_turn = 1
        board.blocked_cells.update((x, y) for x in range(2, 10) for y in (4, 6))
        control = self.skill(ogre, 'fly_leap', x=7, y=5)
        for invalid in (self.move(ogre, 7, 5), self.skill(ogre, 'fly_leap', x=6, y=5),
                        self.skill(ogre, 'fly_leap', x=8, y=5), self.attack(ogre, enemy)):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((ogre.position, ogre.current_mana), (core.Position(4, 5), 1))

        def play(world, command):
            source, friend, target = (world.get_unit(unit.unit_id) for unit in (ogre, ally, enemy))
            self.play(world, command)
            leap = source.get_skill('fly_leap')
            self.assertEqual((source.position, friend.position, source.current_mana, leap.uses_this_turn),
                             (core.Position(7, 5), core.Position(5, 5), 0, 1))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(source, 'fly_leap', x=4, y=5))
            self.play(world, self.attack(source, target))
            self.assertNotIn(target.unit_id, world.units)
            return dict(landed=source.position.to_dict(), defeated=target.unit_id)

        self.compare(board, ogre, '同一廊道的己方单位阻断普通移动，飞跃恰三格越过队友接敌', control, play)

    def harden_survives_two_actual_attacks(self):
        ogre, first, second = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 2), ('bard', 2)))
        board = self.make_board([(ogre, 5, 5), (first, 6, 5), (second, 5, 6)], (ogre, first, second))
        self.prior_specials(ogre)
        ogre.current_hp, ogre.current_mana = 0.75, 1
        ogre.cannot_move = ogre.cannot_attack = True
        ogre.get_skill('chain_pull').uses_this_turn = 1
        for enemy in (first, second):
            enemy.base_stats.attack, enemy.current_mana = 4, 0
        board.blocked_cells.update({(4, 4), (4, 5), (4, 6), (5, 4), (6, 4), (6, 6)})
        control = self.skill(ogre, 'harden')

        def play(world, command):
            source = world.get_unit(ogre.unit_id)
            self.play(world, command)
            self.assertEqual((source.stat('defense'), source.current_mana,
                              source.get_status('变硬').duration), (5, 0, 2))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            source.current_mana = 0
            for enemy, expected_hp in ((first, 0.5), (second, 0.25)):
                attacker = world.get_unit(enemy.unit_id)
                self.advance(world, attacker)
                self.play(world, self.attack(attacker, source))
                self.assertEqual(source.current_hp, expected_hp)
            self.advance(world, source)
            self.assertEqual((source.stat('defense'), source.get_status('变硬').duration), (5, 1))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            self.advance(world, source)
            self.assertEqual((source.stat('defense'), source.get_status('变硬')), (4, None))
            return dict(survives=True, after_attacks=0.25)

        self.compare(board, ogre, '残血食人魔只有一魔，连续两名攻4的敌人即将各完成一次普攻', control, play)
        skipped = self.restore()
        target = skipped.get_unit(ogre.unit_id)
        target.current_mana = 0
        for enemy in (first, second):
            attacker = skipped.get_unit(enemy.unit_id)
            self.advance(skipped, attacker)
            self.play(skipped, self.attack(attacker, target))
        self.assertFalse(target.alive)

    def knockback_uses_a_real_lethal_attack_window(self):
        ogre, enemy = create_hero('excel_r199', 1), create_hero('bard', 2)
        board = self.make_board([(ogre, 5, 5), (enemy, 6, 5)], (enemy, ogre))
        ogre.current_hp, ogre.current_mana = 0.25, 1
        enemy.base_stats.attack, enemy.current_mana = 8, 0
        incoming = self.attack(enemy, ogre)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), ogre.unit_id)
        self.assertEqual(ogre.get_skill('knockback').chain_speed, 2)
        self.save_board(board, ogre, '敌将的致命普攻已经声明，震开先加盾再把攻击者推离')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(ogre.unit_id, skipped.units)

        def play(world, command):
            source, target = world.get_unit(ogre.unit_id), world.get_unit(enemy.unit_id)
            self.assertEqual(command.get('action_code'), 'knockback')
            self.play(world, command)
            self.assertEqual((source.position, target.position, source.current_mana,
                              source.current_hp, source.total_shields()),
                             (core.Position(5, 5), core.Position(7, 5), 0, 0.25, 0))
            return dict(hp=source.current_hp, attacker=target.position.to_dict(), mana=source.current_mana)

        manual = play(board, dict(type='chain_react', unit_id=ogre.unit_id, action_code='knockback'))
        trial = self.restore()
        actor = trial.get_unit(ogre.unit_id)
        standard = ai.choose_chain_reaction(trial, actor, trial.reaction_snapshot_for(actor)['actions'], 'standard')
        actual = play(trial, standard)
        self.assertEqual(actual, manual)
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=standard, standard_result=actual))

    def drain_targets_funded_enemy_and_caps_the_gain(self):
        ogre, charged, empty, outside = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.make_board([(ogre, 5, 5), (charged, 6, 5), (empty, 5, 6), (outside, 8, 7)],
                                (ogre, charged, empty, outside))
        self.prior_specials(ogre)
        ogre.current_mana, ogre.cannot_move, ogre.cannot_attack = 0, True, True
        charged.current_mana, empty.current_mana, outside.current_mana = 2, 0, 2
        control = self.skill(ogre, 'drain_mana', target_unit_id=charged.unit_id)
        with self.assertRaises(core.ActionError):
            board.perform_action(control | dict(target_unit_id=outside.unit_id))
        self.assertEqual((ogre.current_mana, outside.current_mana), (0, 2))

        def play(world, command):
            actor, threat, alternative = (world.get_unit(unit.unit_id) for unit in (ogre, charged, empty))
            hp = threat.current_hp
            self.assertEqual(command.get('target_unit_id'), threat.unit_id)
            self.play(world, command)
            drain = actor.get_skill('drain_mana')
            self.assertEqual((actor.current_mana, threat.current_mana, threat.current_hp,
                              alternative.current_mana, drain.uses_this_turn), (1, 1, hp, 0, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            self.advance(world, actor)
            actor.current_mana, threat.current_mana = 4.75, 0.5
            self.play(world, control)
            self.assertEqual((actor.current_mana, threat.current_mana, threat.current_hp), (5, 0, hp))
            return dict(target=threat.unit_id, mana=actor.current_mana, depleted=threat.current_mana)

        self.compare(board, ogre, '零魔食人魔面对相邻有魔及零魔敌人，可用吸魔削弱前者并补给', control, play)
        shielded = self.restore()
        target = shielded.get_unit(charged.unit_id)
        target.shields = 1
        self.play(shielded, control)
        self.assertEqual((target.total_shields(), target.current_mana,
                          shielded.get_unit(ogre.unit_id).current_mana), (0, 2, 0))

    def physical_lifesteal_requires_actual_basic_attack_damage(self):
        ogre, enemy = create_hero('excel_r199', 1), create_hero('bard', 2)
        board = self.make_board([(ogre, 5, 5), (enemy, 6, 5)], (ogre, enemy))
        ogre.current_hp, ogre.current_mana, ogre.base_attack_actions_per_turn = 0.25, 1.5, 2
        enemy.max_health = enemy.current_hp = 10
        enemy.current_mana = 0
        start_hp = enemy.current_hp
        self.play(board, self.skill(ogre, 'pierce', cells=[dict(x=6, y=5), dict(x=7, y=5)]))
        self.assertLess(enemy.current_hp, start_hp)
        self.assertEqual(ogre.current_hp, 0.25)
        enemy.shields = 1
        action = self.attack(ogre, enemy)
        self.play(board, action)
        self.assertEqual((ogre.current_hp, enemy.total_shields()), (0.25, 0))
        enemy_hp = enemy.current_hp
        self.save_board(board, ogre, '实际穿刺已扣血不吸血，第一下普通攻击已被盾挡，第二下实际普攻可吸血')
        wall, cpu = perf_counter(), process_time()
        self.play(board, action)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertLess(enemy.current_hp, enemy_hp)
        self.assertEqual(ogre.current_hp, 0.5)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, action=action,
                    choice=action, samples_wall_cpu_ms=[sample], verified_components=['AttackLifeStealTrait'],
                    selection='第二次普攻实际扣敌方血，食人魔回复固定0.25生命'))

    def pierce_uses_client_pattern_and_has_two_uses_per_turn(self):
        import quickjs

        ogre, inner, edge = create_hero('excel_r199', 1), create_hero('bard', 2), create_hero('bard', 2)
        board = self.make_board([(ogre, 1, 5), (inner, 2, 5), (edge, 0, 5)], (ogre, inner, edge))
        ogre.current_mana = 3
        for target in (inner, edge):
            target.max_health = target.current_hp = 10
            target.current_mana = 0
        edge.shields = 1
        skill = ogre.get_skill('pierce')
        snapshot = next(action for action in board.action_snapshot_for(ogre)['actions'] if action['code'] == skill.code)
        raw = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        staged = quickjs.Context()
        staged.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; '
                    + 'const action = ' + json.dumps(snapshot) + ';'
                    + 'const hoveredAction = () => action; const selectedAction = hoveredAction;'
                    + 'const canInteract = () => true; const isGameOver = () => false; const isRespawnMode = () => false;'
                    + 'const positionKey = p => p.x + "," + p.y;'
                    + 'const positionsToSet = cells => new Set(cells.map(positionKey));')
        staged.eval('\n'.join(line.removeprefix('export ') for line in raw.decode('utf-8').splitlines()
                              if not line.startswith('import ')))
        incomplete = [inner.position.to_dict()]
        full = incomplete + [dict(x=3, y=5)]
        clipped = [edge.position.to_dict()]
        for cells, expected in ((incomplete, False), (full, True), (clipped, True)):
            staged.eval('setStagedPatternCells(' + json.dumps(cells) + ');')
            highlights = json.loads(staged.eval('JSON.stringify([...currentPreview().secondaryCellKeys])'))
            self.assertCountEqual(highlights, [f"{cell['x']},{cell['y']}" for cell in cells])
            self.assertEqual(staged.eval('canCompleteTargetSelection()'), expected)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(ogre, skill.code, cells=incomplete))
        self.assertEqual((ogre.current_mana, skill.uses_this_turn), (3, 0))
        self.play(board, self.skill(ogre, skill.code, cells=full))
        self.assertLess(inner.current_hp, 10)
        self.assertEqual((ogre.current_mana, skill.uses_this_turn), (1.5, 1))
        self.play(board, self.skill(ogre, skill.code, cells=clipped))
        self.assertEqual((edge.total_shields(), edge.current_hp, ogre.current_mana, skill.uses_this_turn), (0, 10, 0, 2))
        ogre.gain_mana(1.5)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(ogre, skill.code, cells=clipped))
        self.advance(board, ogre)
        self.assertEqual(skill.uses_this_turn, 0)
        ogre.current_mana = 1.5
        self.play(board, self.skill(ogre, skill.code, cells=clipped))
        self.assertLess(edge.current_hp, 10)
        atomic_json(Path('outcome.json'), dict(targeting_sha256=sha256(raw).hexdigest(), clipped=clipped, hp=edge.current_hp))

    def blocked_knockback_shield_still_expires_with_the_current_turn(self):
        ogre, enemy = create_hero('excel_r199', 1), create_hero('bard', 2)
        board = self.make_board([(ogre, 5, 5), (enemy, 6, 5)], (enemy, ogre))
        ogre.current_mana = 1
        board.blocked_cells.add((7, 5))
        hp = ogre.current_hp
        board.perform_action(self.attack(enemy, ogre))
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), ogre.unit_id)
        ogre.physical_immunity = True
        self.play(board, dict(type='chain_react', unit_id=ogre.unit_id, action_code='knockback'))
        self.assertEqual((enemy.position, ogre.current_hp, ogre.current_mana, ogre.total_shields()),
                         (core.Position(6, 5), hp, 0, 1))
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), ogre)
        self.assertEqual(ogre.total_shields(), 0)

    def autochess_bonds_modify_actual_attacks_and_turn_start(self):
        ogre = create_hero('excel_r199', 1)
        adjacent, shielded, distant = (create_hero('bard', 2) for _ in range(3))
        board = self.make_board([(ogre, 5, 5), (adjacent, 6, 5), (shielded, 5, 4), (distant, 8, 5)],
                                (ogre, distant, adjacent, shielded))
        entries = [dict(category=category, name=name, tier=2)
                   for category, name in (('role', '狂战'), ('race', '兽人'), ('attribute', '暗'))]
        field = SynergyField({1: entries})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertEqual((ogre.role, ogre.race, ogre.attribute), ('狂战', '兽人', '暗'))
        ogre.max_health, ogre.current_hp, ogre.current_mana = 4, 1, 0
        for defender in (adjacent, shielded):
            defender.current_hp = defender.max_health = 10
            defender.current_mana = 0
        shielded.shields = 1
        distant.current_mana = 0
        distant.base_stats.attack, distant.base_stats.attack_range = ogre.stat('defense') + 1, 3
        self.advance(board, ogre)
        self.assertEqual(ogre.current_hp, 1.25)
        initial_attacks = ogre.attack_actions_per_turn()
        initial_defense = adjacent.stat('defense')
        shielded_defense = shielded.stat('defense')
        action = self.attack(ogre, adjacent)
        random.seed(4)
        wall, cpu = perf_counter(), process_time()
        self.play(board, action)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(logs=board.logs, attacks=ogre.attack_actions_per_turn(),
                    enemy_hp=adjacent.current_hp, attacker_hp=ogre.current_hp, original_attacks=initial_attacks))
        self.assertLess(adjacent.current_hp, adjacent.max_health)
        self.assertEqual(adjacent.stat('defense'), initial_defense - 1)
        self.assertEqual(ogre.current_hp, 1.5)
        self.assertEqual(ogre.attack_actions_per_turn(), initial_attacks + 1)
        self.play(board, self.attack(ogre, shielded))
        self.assertEqual((ogre.attacks_used, shielded.total_shields(), shielded.stat('defense')),
                         (2, 0, shielded_defense - 1))
        self.advance(board, distant)
        ogre.current_mana = 0
        hp = ogre.current_hp
        reduced = board.damage_rule.calculate_damage(distant.stat('attack') - 1, ogre.stat('defense'))
        random.seed(1)
        self.play(board, self.attack(distant, ogre))
        self.assertAlmostEqual(ogre.current_hp, hp - reduced)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=4, ranged_damage_seed=1, choice=action,
                    samples_wall_cpu_ms=[elapsed], verified_components=['ogre_autochess_bonds'],
                    selection='有伤普攻触发兽人追加攻击，再打受盾目标证实暗羁绊仍减守'))
