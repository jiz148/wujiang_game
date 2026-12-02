"""R157 战斗演舞曲的正式区域、自然回复和标准 AI 选招。"""

import time
from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.battle_dance_lev import BattleDanceField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


DANCE = 'battle_dance'
STATS = ('attack', 'defense', 'speed', 'attack_range')
BASE = (2, 2, 2, 1)
BOOSTED = (5, 5, 5, 4)


class LevZoneAudit(GreatGodChoices):
    @staticmethod
    def rectangle(left, top, right, bottom):
        return [core.Position(x, y) for x in range(left, right + 1)
                for y in range(top, bottom + 1)]

    @staticmethod
    def dance_action(actor, cells):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=DANCE,
                    cells=[cell.to_dict() for cell in cells])

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def stats(self, actor):
        return tuple(actor.stat(name) for name in STATS)

    def owned_dance(self, battle, actor, expected=None):
        fields = [effect for effect in battle.field_effects
                  if isinstance(effect, BattleDanceField) and effect.source_id == actor.unit_id]
        self.assertEqual(len(fields), 1)
        field = fields[0]
        public = field.to_public_dict(battle)
        self.assertEqual((public['source_id'], public['board_marker']), (actor.unit_id, '舞'))
        self.assertEqual(public['duration'], field.owner_turns_left)
        self.assertEqual({core.Position(cell['x'], cell['y']) for cell in public['cells']}, field.cells)
        if expected is not None:
            self.assertEqual(field.cells, set(expected))
        return field

    def edge_allows_clipped_dance(self):
        actor = create_hero('excel_r157', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 2, 2), (enemy, 8, 8)], (actor, enemy))
        actor.current_mana = 2
        cells = self.rectangle(0, 1, 3, 6)
        action = self.dance_action(actor, cells)
        self.save_board(battle, actor, '完整6×6几何左侧出棋盘2列，实际可选4×6，列夫在可见部分')
        for illegal_cells in [self.rectangle(7, 0, 12, 5), self.rectangle(0, 1, 3, 6)[:-1]]:
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.dance_action(actor, illegal_cells))
        self.assertEqual(actor.current_mana, 2)
        self.play(battle, action)
        field = self.owned_dance(battle, actor, cells)
        self.assertEqual((field.owner_turns_left, len(field.cells), actor.current_mana), (3, 24, 1))
        self.assertEqual(self.stats(actor), BOOSTED)
        atomic_json(Path('outcome.json'), dict(action=action, mana_spent=1, shown_cells=24,
                    duration=3, actual_board_size=[battle.width, battle.height]))

    def dynamic_zone_and_recovery_event(self):
        actor = create_hero('excel_r157', 1)
        ally = create_hero('bard', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (ally, 7, 6), (enemy, 13, 5)], (actor, ally, enemy))
        actor.current_hp, actor.current_mana = 0.5, 2
        cells = self.rectangle(5, 5, 10, 10)
        cast = self.dance_action(actor, cells)
        self.save_board(battle, actor, '列夫在舞曲边缘先走出，再实际走回，记录本人轮初自然回复')
        base_ally = self.stats(ally)
        self.assertEqual(self.stats(actor), BASE)
        self.play(battle, cast)
        field = self.owned_dance(battle, actor, cells)
        self.assertEqual((field.owner_turns_left, len(field.cells)), (3, 36))
        self.assertEqual((actor.current_hp, actor.current_mana), (0.5, 1))
        self.assertEqual(self.stats(actor), BOOSTED)
        self.assertTrue(field.contains(battle, ally))
        self.assertEqual(self.stats(ally), base_ally)

        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=4, y=5))
        self.assertEqual(self.stats(actor), BASE)
        self.assertFalse(field.contains(battle, actor))
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), ally)
        self.assertEqual(field.owner_turns_left, 2)
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), enemy)
        self.assertEqual(field.owner_turns_left, 2)
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual((field.owner_turns_left, actor.current_hp, actor.current_mana), (2, 0.5, 1))

        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=5, y=5))
        self.assertTrue(field.contains(battle, actor))
        self.assertEqual(self.stats(actor), BOOSTED)
        self.assertEqual((actor.current_hp, actor.current_mana), (0.5, 1))
        self.advance(battle, enemy)
        self.assertEqual(field.owner_turns_left, 1)
        self.assertEqual((actor.current_hp, actor.current_mana), (0.5, 1))

        end_turn = {'type': 'end_turn'}
        wall_start, cpu_start = time.perf_counter(), time.process_time()
        self.play(battle, end_turn)
        sample = [(time.perf_counter() - wall_start) * 1000, (time.process_time() - cpu_start) * 1000]
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual((field.owner_turns_left, actor.current_hp, actor.current_mana), (1, 0.75, 2))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
                    selection='敌将正式结束回合后，舞曲中的列夫进入本人轮并回复',
                    samples_wall_cpu_ms=[sample], seed=self.audit_spec['seed'], action=end_turn,
                    verified_components=['LevDanceTrait', 'BattleDanceField'],
                    before=dict(hp=0.5, mana=1), after=dict(hp=0.75, mana=2)))

        self.play(battle, end_turn)
        self.assertNotIn(field, battle.field_effects)
        self.assertEqual(self.stats(actor), BASE)
        self.advance(battle, actor)
        self.assertEqual((actor.current_hp, actor.current_mana), (0.75, 2))
        atomic_json(Path('outcome.json'), dict(cast=cast, mana_spent=1,
                    owner_turn_countdown=[3, 2, 1, 0], outside_stats=BASE, inside_stats=BOOSTED,
                    outside_recovery=[0, 0], inside_recovery=[0.25, 1], recovery_after_expiry=[0, 0]))

    def standard_places_covering_dance(self):
        actor = create_hero('excel_r157', 1)
        east = create_hero('bard', 2)
        southeast = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (east, 8, 5), (southeast, 8, 6)], (actor, east, southeast))
        actor.current_hp, actor.current_mana = 0.5, 1
        for enemy in (east, southeast):
            enemy.magic_immunity = True
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        control = self.dance_action(actor, self.rectangle(4, 3, 9, 8))

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            opponents = [board.get_unit(unit.unit_id) for unit in (east, southeast)]
            declaration = board.build_queued_action(action)
            self.assertFalse(declaration.hostile)
            self.assertEqual(declaration.target_unit_ids, [])
            self.play(board, action)
            field = self.owned_dance(board, source)
            self.assertEqual((len(field.cells), field.owner_turns_left, source.current_mana), (36, 3, 0))
            self.assertTrue(field.contains(board, source))
            self.assertEqual(self.stats(source), BOOSTED)
            self.assertTrue(all(field.contains(board, enemy) for enemy in opponents))
            self.assertEqual(source.current_hp, 0.5)
            return dict(covered=[source.unit_id, *[enemy.unit_id for enemy in opponents]],
                        cells=36, duration=3, stats=self.stats(source), mana_spent=1)

        self.compare(battle, actor, '覆盖己身和两名敌将的前线舞曲，允许等效完整落区', control, play)

    def finite_dance_after_its_caster_dies(self):
        actor = create_hero('excel_r157', 1)
        survivor = create_hero('excel_r157', 1)
        killer = create_hero('bard', 2)
        others = [create_hero('bard', player) for player in (1, 2, 2)]
        battle = self.make_board([(actor, 5, 5), (survivor, 6, 5), (killer, 5, 6),
                                  (others[0], 12, 2), (others[1], 12, 5), (others[2], 12, 8)],
                                 (actor, killer, survivor, *others))
        actor.current_hp = 0.25
        survivor.current_hp, survivor.current_mana = 0.25, 0
        killer.base_stats.attack = 10
        cast = self.dance_action(actor, self.rectangle(4, 3, 9, 8))
        self.save_board(battle, actor, '两队继续作战，列夫被正式普攻击破，其尚余两轮的舞曲覆盖另一列夫')
        self.play(battle, cast)
        field = self.owned_dance(battle, actor)
        self.assertEqual(self.stats(survivor), BOOSTED)
        self.advance(battle, killer)
        self.assertEqual(field.owner_turns_left, 2)
        kill = dict(type='attack', unit_id=killer.unit_id, target_unit_id=actor.unit_id)
        self.play(battle, kill)
        self.assertFalse(actor.alive)
        self.assertNotIn(actor.unit_id, battle.units)
        self.assertIsNone(battle.winner)
        self.assertGreaterEqual(len(battle.all_units()), 6)

        observed = []
        for reference_turn in range(1, 4):
            self.advance(battle, survivor)
            self.assertIsNone(battle.winner)
            visible = field in battle.field_effects
            observed.append(dict(reference_turn=reference_turn, field_present=visible,
                                 turns_left=field.owner_turns_left if visible else None,
                                 recipient_stats=self.stats(survivor), recipient_hp=survivor.current_hp,
                                 recipient_mana=survivor.current_mana))
        atomic_json(Path('outcome.json'), dict(cast=cast, killing_attack=kill,
                    caster_destroyed=True, live_units=len(battle.all_units()), battle_continues=battle.winner is None,
                    reference_hero=survivor.unit_id, reference_turns=observed))
        self.assertNotIn(field, battle.field_effects,
                         f'来源被击破后，另一列夫经过3个本人轮仍获得已无法计时的舞曲：{observed}')
        self.assertEqual(self.stats(survivor), BASE)
