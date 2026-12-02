"""R159 Story Break 的公开指令、双方限制及标准 AI 实战。"""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.mr_s_completion import MrSStoryBreakField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


STORY = 'r159_story_break'


class SirStoryBreakAudit(GreatGodChoices):
    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    @staticmethod
    def skill(actor, code, **payload):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code, **payload)

    def active_lock(self, battle, source, command):
        fields = [field for field in battle.field_effects
                  if isinstance(field, MrSStoryBreakField) and field.source_unit_id == source.unit_id]
        self.assertEqual([field.command for field in fields], [command])
        return fields[0]

    def assert_denied(self, battle, action, actor):
        before = (actor.position, actor.attacks_used, actor.normal_move_actions_used,
                  actor.current_hp, actor.current_mana)
        with self.assertRaisesRegex(core.ActionError, 'Story Break'):
            battle.perform_action(action)
        self.assertEqual(before, (actor.position, actor.attacks_used, actor.normal_move_actions_used,
                                  actor.current_hp, actor.current_mana))

    def story_break_named_and_expiry(self):
        sir = create_hero('excel_r159', 1)
        giant = create_hero('excel_r154', 1)
        lev = create_hero('excel_r157', 2)
        friendly_target = create_hero('bard', 1)
        enemy_target = create_hero('bard', 2)
        hidden = create_hero('excel_r155', 2)
        battle = self.make_board([(sir, 5, 5), (giant, 3, 4), (lev, 8, 5),
                                  (friendly_target, 7, 5), (enemy_target, 6, 7), (hidden, 12, 5)],
                                 (sir, giant, lev))
        hidden.add_status(InvincibleUntilActionStatus())
        friendly_target.current_hp = friendly_target.max_health = 5
        enemy_target.current_hp = enemy_target.max_health = 5
        command = 'skill:远程龙息'
        seal = self.skill(sir, STORY, option_code=command)
        self.save_board(battle, sir, '巨龙与列夫的公开同名远程龙息使用不同技能代码，双方可正式命中各自敌人')
        story = sir.get_skill(STORY)
        options = [option['code'] for option in story.preview(battle, sir)['selection']['options']]
        self.assertEqual(options.count(command), 1)
        self.assertTrue(hidden.is_stealthed())
        self.assertFalse(battle.unit_can_be_selected(hidden, actor=sir)[0])
        for denied in ('skill:电锯风暴', 'skill:保护'):
            self.assertNotIn(denied, options)
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.skill(sir, STORY, option_code=denied))
        self.assertEqual(story.uses_this_turn, 0)

        self.play(battle, seal)
        active = self.active_lock(battle, sir, command)
        self.assertEqual(story.uses_this_turn, 1)
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.skill(sir, STORY, option_code='move'))
        self.assertIn(active, battle.field_effects)
        self.assertEqual((giant.get_skill('giant_remote_breath').name,
                          lev.get_skill('remote_dragon_breath').name), ('远程龙息', '远程龙息'))

        def breath(unit, code, positions):
            return self.skill(unit, code, cells=[dict(x=x, y=y) for x, y in positions])

        giant_breath = breath(giant, 'giant_remote_breath', [(5, 6), (6, 6), (5, 7), (6, 7)])
        lev_breath = breath(lev, 'remote_dragon_breath', [(7, 4), (8, 4), (7, 5), (8, 5)])
        self.advance(battle, giant)
        self.assertIn(active, battle.field_effects)
        self.assert_denied(battle, giant_breath, giant)
        self.assertEqual(giant.get_skill('giant_remote_breath').uses_this_turn, 0)
        self.assertEqual(enemy_target.current_hp, 5)
        self.play(battle, self.skill(giant, 'harden'))
        self.assertTrue(giant.has_status('变硬'))

        self.advance(battle, lev)
        self.assertIn(active, battle.field_effects)
        self.assert_denied(battle, lev_breath, lev)
        self.assertEqual(lev.get_skill('remote_dragon_breath').uses_this_turn, 0)
        self.assertEqual(friendly_target.current_hp, 5)
        self.advance(battle, sir)
        self.assertNotIn(active, battle.field_effects)
        self.assertEqual(story.uses_this_turn, 0)

        self.advance(battle, giant)
        self.play(battle, giant_breath)
        self.assertLess(enemy_target.current_hp, 5)
        self.assertEqual(giant.get_skill('giant_remote_breath').uses_this_turn, 1)
        self.advance(battle, lev)
        self.play(battle, lev_breath)
        self.assertLess(friendly_target.current_hp, 5)
        self.assertEqual(lev.get_skill('remote_dragon_breath').uses_this_turn, 1)
        atomic_json(Path('outcome.json'), dict(command=seal, blocked_on=[giant_breath, lev_breath],
                    expired_on=sir.unit_id, other_skill_succeeded='harden',
                    actual_post_expiry_hp=[enemy_target.current_hp, friendly_target.current_hp]))

    def story_break_standard_locks_attack(self):
        sir = create_hero('excel_r159', 1)
        ally = create_hero('bard', 1)
        first = create_hero('bard', 2)
        second = create_hero('bard', 2)
        battle = self.make_board([(sir, 4, 5), (ally, 5, 5), (first, 6, 5), (second, 6, 6)],
                                 (sir, ally, first, second))
        ally.current_hp = 0.25
        for enemy in (first, second):
            enemy.base_stats.attack = 8
        for code in ('r159_coincidence', 'r159_guidance'):
            existing = sir.get_skill(code)
            existing.sync_turn_scope(battle)
            existing.uses_this_turn = existing.max_uses_per_turn
        control = self.skill(sir, STORY, option_code='attack')

        def play(board, action):
            source = board.get_unit(sir.unit_id)
            protected = board.get_unit(ally.unit_id)
            opposing = [board.get_unit(unit.unit_id) for unit in (first, second)]
            self.assertEqual(action['option_code'], 'attack')
            self.play(board, action)
            field = self.active_lock(board, source, 'attack')
            friendly_attack = dict(type='attack', unit_id=protected.unit_id, target_unit_id=first.unit_id)
            self.advance(board, protected)
            self.assert_denied(board, friendly_attack, protected)
            for enemy in opposing:
                self.advance(board, enemy)
                self.assertIn(field, board.field_effects)
                health_before_attack = protected.current_hp
                self.assertLessEqual(health_before_attack, 0.5)
                enemy_attack = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=protected.unit_id)
                self.assert_denied(board, enemy_attack, enemy)
                self.assertEqual(protected.current_hp, health_before_attack)
            self.advance(board, source)
            self.assertNotIn(field, board.field_effects)

            self.advance(board, protected)
            self.play(board, friendly_attack)
            self.assertEqual(protected.attacks_used, 1)
            self.assertLess(opposing[0].current_hp, 1)
            self.advance(board, opposing[0])
            self.play(board, dict(type='attack', unit_id=first.unit_id, target_unit_id=protected.unit_id))
            self.assertFalse(protected.alive)
            return dict(command='attack', blocked_attacker_ids=[protected.unit_id, first.unit_id, second.unit_id],
                        protection_duration_ends_at=source.unit_id, survived_each_blocked_attack=True,
                        ally_destroyed_when_legal_attack_resumed=protected.unit_id)

        self.compare(battle, sir, '两位高攻敌将能击破近处残血队友，S先生本轮指引与偶然事件额度已用', control, play)

    def story_break_locks_skill_and_movement(self):
        sir = create_hero('excel_r159', 1)
        friend = create_hero('bard', 1)
        enemy = create_hero('bard', 2)
        battle = self.make_board([(sir, 4, 4), (friend, 6, 5), (enemy, 9, 5)], (sir, friend, enemy))
        friend.max_health = enemy.max_health = 2
        friend.current_hp = enemy.current_hp = 0.5
        self.save_board(battle, sir, '在同局依次锁普通移动与全部技能，每条指令都正式试验双方')
        subjects = (friend, enemy)

        def move(unit):
            return dict(type='move', unit_id=unit.unit_id, x=unit.position.x, y=unit.position.y + 1)

        self.play(battle, self.skill(sir, STORY, option_code='move'))
        movement_lock = self.active_lock(battle, sir, 'move')
        for unit in subjects:
            self.advance(battle, unit)
            self.assert_denied(battle, move(unit), unit)
            self.play(battle, self.skill(unit, 'heal', target_unit_id=unit.unit_id))
            self.assertEqual(unit.current_hp, 0.75)
        self.advance(battle, sir)
        self.assertNotIn(movement_lock, battle.field_effects)

        self.play(battle, self.skill(sir, STORY, option_code='skill'))
        skill_lock = self.active_lock(battle, sir, 'skill')
        for unit in subjects:
            self.advance(battle, unit)
            self.assert_denied(battle, self.skill(unit, 'heal', target_unit_id=unit.unit_id), unit)
            self.assertEqual(unit.get_skill('heal').uses_this_turn, 0)
            expected = core.Position(unit.position.x, unit.position.y + 1)
            self.play(battle, move(unit))
            self.assertEqual(unit.position, expected)
        self.advance(battle, sir)
        self.assertNotIn(skill_lock, battle.field_effects)
        for unit in subjects:
            self.advance(battle, unit)
            previous_hp = unit.current_hp
            self.play(battle, self.skill(unit, 'heal', target_unit_id=unit.unit_id))
            self.assertEqual(unit.current_hp, previous_hp + 0.25)
        atomic_json(Path('outcome.json'), dict(commands=['move', 'skill'], both_sides=[unit.unit_id for unit in subjects],
                    heal_while_moves_locked=True, real_move_while_skills_locked=True,
                    after_expiry_hp=[unit.current_hp for unit in subjects]))

    def story_break_accepts_public_form_skill(self):
        sir = create_hero('excel_r159', 1)
        god = create_hero('excel_r147', 2)
        battle = self.make_board([(sir, 5, 5), (god, 9, 5)], (god, sir))
        self.save_board(battle, sir, '大神先正式神化，Story Break 声明正式公开的形态主动技能神化前击')
        self.assertNotIn('god_front', god.skill_map())
        self.play(battle, self.skill(god, 'god_form'))
        front = god.get_skill('god_front')
        self.assertEqual(front.timing, 'active')
        self.assertIn(front.code, {item['code'] for item in battle.action_snapshot_for(god)['actions']})
        self.assertNotIn(front, god.skills)
        self.advance(battle, sir)
        command = f'skill:{front.name}'
        payload = self.skill(sir, STORY, option_code=command)
        options = sir.get_skill(STORY).preview(battle, sir)['selection']['options']
        atomic_json(Path('declared-options.json'), dict(public_active=front.code,
                    public_active_name=front.name, story_option=command,
                    can_choose=any(option['code'] == command for option in options)))
        self.play(battle, payload)
        self.active_lock(battle, sir, command)
        self.advance(battle, god)
        pattern = next(cells for cells in front.patterns(battle, god) if sir.position in cells)
        attack = self.skill(god, front.code, cells=[cell.to_dict() for cell in pattern])
        self.assert_denied(battle, attack, god)
        self.assertEqual(front.uses_this_turn, 0)
        atomic_json(Path('outcome.json'), dict(story=payload, locked_public_skill=attack, sir_hp=sir.current_hp))
