"""R161 ordinary Split: public disguise and real health-linked lifetime."""

from pathlib import Path
import random

from hero_audit_yinglong_common import YinglongCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer
from wujiang.tools.ai_stress import atomic_json


class YinglongSplitLifecycleAudit(YinglongCommonAudit):
    original = core.Position(5, 5)
    landings = (core.Position(5, 4), core.Position(6, 4), core.Position(7, 5))
    private_text = ('本体留在原位', '交换了位置', '换位对象', '换位判定')

    def split_action(self, actor):
        return self.skill(actor, 'split', cells=[cell.to_dict() for cell in self.landings])

    @staticmethod
    def by_view(battle, player):
        perspective = battle_state_for_viewer(battle, player)
        return perspective, {row['id']: row for row in perspective['units']}

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def split_masks_owner_identity_panels_and_does_not_announce_swap_to_enemy(self):
        actor, outsider = create_hero('excel_r161', 1), create_hero('elite_soldier', 2)
        battle = self.make_board([(actor, self.original.x, self.original.y), (outsider, 8, 4)],
                                 (actor, outsider))
        actor.current_mana = 3
        self.save_board(battle, actor, '30在场，分别重播分身换位及不换位，并对照敌我视角和后续实际魔量变化')
        rows = []
        compare_keys = ('name', 'hero_code', 'hp', 'max_hp', 'mana', 'max_mana', 'stats', 'base_stats',
                        'raw_skill_text', 'raw_trait_text', 'skills', 'traits', 'statuses',
                        'is_clone', 'is_summon', 'cannot_attack', 'cannot_use_skills')
        for roll_seed, swaps in ((2, False), (1, True)):
            world = self.restored()
            real = world.get_unit(actor.unit_id)
            random.seed(roll_seed)
            split = self.split_action(real)
            self.play(world, split)
            copies = self.clones(world, real)
            self.assertEqual(len(copies), 3)
            self.assertEqual(real.position != self.original, swaps)
            owner_on_cast, owner_rows = self.by_view(world, 1)
            rival_on_cast, rival_rows = self.by_view(world, 2)
            disclosed = [message for message in rival_on_cast['logs']
                         if '分身' in message and any(text in message for text in self.private_text)]
            matching_at_cast = all(all(rival_rows[clone.unit_id][key] == rival_rows[real.unit_id][key]
                                       for key in compare_keys) for clone in copies)
            self.advance(world, real)
            haste = self.skill(real, 'shensu')
            self.play(world, haste)
            enemy_after, enemy_after_rows = self.by_view(world, 2)
            current = enemy_after_rows[real.unit_id]
            row = dict(seed=roll_seed, expected_swap=swaps, original=self.original.to_dict(),
                       actual_source=real.position.to_dict(), action=split, post_cast_action=haste,
                       actual_units_before=30, actual_units_after=len(world.all_units()),
                       owner_units=[{key: owner_rows[unit.unit_id][key] for key in ('name', 'is_clone', 'position')}
                                    for unit in (real, *copies)],
                       enemy_mana=[enemy_after_rows[unit.unit_id]['mana'] for unit in (real, *copies)],
                       actual_mana=[unit.current_mana for unit in (real, *copies)],
                       enemy_gameplay_matches_at_cast=matching_at_cast,
                       enemy_gameplay_matches_after_action=all(
                           all(enemy_after_rows[clone.unit_id][key] == current[key] for key in compare_keys)
                           for clone in copies),
                       enemy_split_logs=[line for line in rival_on_cast['logs'] if '分身' in line],
                       owner_split_logs=[line for line in owner_on_cast['logs'] if '分身' in line],
                       private_details_in_enemy_log=disclosed,
                       transport_only=dict(enemy_piece_ids=[unit.unit_id for unit in (real, *copies)],
                                           enemy_turn_order=rival_on_cast['turn_order_unit_ids'],
                                           enemy_active_turn_unit_id=enemy_after['active_turn_unit_id']))
            rows.append(row)
            atomic_json(Path('outcome.json'), dict(replays=rows, board_seed=self.audit_spec['seed']))
            self.assertFalse(row['owner_units'][0]['is_clone'])
            self.assertEqual(row['owner_units'][0]['name'], '应龙')
            self.assertTrue(all(item['is_clone'] and item['name'] == '应龙（分身）'
                                for item in row['owner_units'][1:]))
            self.assertEqual(row['actual_mana'], [0.5, 1.5, 1.5, 1.5])
            self.assertEqual(row['enemy_mana'], [0.5] * 4)
            self.assertTrue(row['enemy_gameplay_matches_at_cast'] and row['enemy_gameplay_matches_after_action'])
        self.assertEqual([row['private_details_in_enemy_log'] for row in rows], [[], []])

    def split_tracks_real_damage_healing_defenses_long_life_and_source_destruction(self):
        actor, healer = create_hero('excel_r161', 1), create_hero('excel_r294', 1)
        shooter, controller = create_hero('elite_soldier', 2), create_hero('ellie', 2)
        pieces = [(actor, 5, 5), (shooter, 6, 6), (healer, 6, 5), (controller, 9, 4)]
        battle = self.make_board(pieces, (actor, shooter, healer, controller))
        actor.max_health, actor.current_hp, actor.current_mana = 4, 2.25, 3
        shooter.base_stats.attack = 5
        shooter.base_attack_actions_per_turn = 4
        controller.base_stats.attack_range = 4
        self.save_board(battle, actor, '30在场，分身同步本体真实损血和米帕回复，先触发真实防御再击破')
        random.seed(2)
        cast = self.split_action(actor)
        self.play(battle, cast)
        self.assertEqual(actor.position, self.original)
        copies = self.clones(battle, actor)
        self.assertEqual(len(copies), 3)
        survivor, cursed, defended = [next(unit for unit in copies if unit.position == cell) for cell in self.landings]
        stages = []
        actions = dict(split=cast)

        def stage(label):
            row = dict(label=label, turn=battle.turn_number, round=battle.round_number,
                       hp={unit.unit_id: unit.current_hp for unit in (actor, *copies)},
                       alive={unit.unit_id: unit.unit_id in battle.units for unit in (actor, *copies)},
                       positions={unit.unit_id: unit.position.to_dict() if unit.position else None
                                  for unit in (actor, *copies)},
                       defenses=dict(shields=defended.total_shields(),
                                     dodge=defended.dodge_charges, magic_immunity=defended.magic_immunity))
            stages.append(row)
            atomic_json(Path('outcome.json'), dict(seed=self.audit_spec['seed'], split_roll_seed=2, actual_units_before=30,
                        source=actor.unit_id, survivor=survivor.unit_id, cursed=cursed.unit_id, defended=defended.unit_id,
                        actions=actions, stages=stages))
            return row

        stage('刚召唤')
        self.assertEqual([unit.current_hp for unit in copies], [2.25] * 3)
        self.advance(battle, shooter)
        actions['wound_source'] = self.attack(shooter, actor)
        self.play(battle, actions['wound_source'])
        stage('本体被正式普攻，所有真血同步')
        self.assertEqual([unit.current_hp for unit in (actor, *copies)], [1.25] * 4)

        defended.magic_immunity = True
        actions['blocked_skill'] = self.skill(shooter, 'machine_gun', cells=[dict(x=x, y=5) for x in (7, 8, 9)])
        self.assertEqual(battle.build_queued_action(actions['blocked_skill']).target_unit_ids, [defended.unit_id])
        self.play(battle, actions['blocked_skill'])
        stage('真机枪被魔免挡住')
        self.assertTrue(defended.alive)
        self.assertEqual((defended.current_hp, shooter.get_skill('machine_gun').uses_this_turn), (1.25, 1))
        defended.magic_immunity, defended.shields, defended.dodge_charges = False, 1, 1
        actions['basic_against_clone'] = self.attack(shooter, defended)
        self.play(battle, actions['basic_against_clone'])
        stage('真普攻被护盾挡住')
        self.assertEqual((defended.alive, defended.total_shields(), defended.dodge_charges), (True, 0, 1))
        self.play(battle, actions['basic_against_clone'])
        stage('下一次普攻被闪避挡住')
        self.assertEqual((defended.alive, defended.dodge_charges), (True, 0))
        self.play(battle, actions['basic_against_clone'])
        stage('实际受伤的分身消失，本体与另外两个不反向失血')
        self.assertNotIn(defended.unit_id, battle.units)
        self.assertEqual([unit.current_hp for unit in (actor, survivor, cursed)], [1.25] * 3)

        self.advance(battle, healer)
        actions['heal_source'] = self.skill(healer, 'mipa_recover', target_unit_id=actor.unit_id)
        self.play(battle, actions['heal_source'])
        stage('米帕正式治愈暗属性本体，存活分身真血同步')
        self.assertEqual([unit.current_hp for unit in (actor, survivor, cursed)], [1.75] * 3)
        self.assertEqual(actor.current_mana, 2.5)
        self.advance(battle, controller)
        actions['nondamage_effect'] = self.skill(controller, 'curse', target_unit_id=cursed.unit_id)
        self.play(battle, actions['nondamage_effect'])
        stage('无即时伤害的诅咒通过防御，分身在结算中消失')
        self.assertNotIn(cursed.unit_id, battle.units)
        self.assertEqual((actor.current_hp, survivor.current_hp), (1.75, 1.75))

        for count in range(1, 7):
            self.advance(battle, actor)
            stage(f'本体第{count}个后续进攻回合')
            self.assertIn(survivor.unit_id, battle.units)
            self.assertTrue(survivor.can_take_turn_actions(battle))
        actions['surviving_clone_move'] = self.move(survivor, core.Position(4, 4))
        self.play(battle, actions['surviving_clone_move'])
        self.assertEqual((survivor.position, survivor.normal_move_actions_used), (core.Position(4, 4), 1))

        self.advance(battle, shooter)
        self.play(battle, actions['wound_source'])
        stage('来源再次实际失血，最后一个分身仍同步并存活')
        self.assertEqual((actor.current_hp, survivor.current_hp), (0.75, 0.75))
        self.play(battle, actions['wound_source'])
        stage('来源被真的击破，最后的分身随来源消散，对局继续')
        self.assertNotIn(actor.unit_id, battle.units)
        self.assertFalse(self.clones(battle, actor))
        self.assertFalse(survivor.alive)
        self.assertIsNone(battle.winner)
