"""Formal R156 shared target rules and the two timed nondamage controls."""

from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class HisokaControls(GoldHornAudit):
    compare = GreatGodChoices.compare

    @staticmethod
    def skill(actor, code, target, **payload):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code,
                    target_unit_id=target.unit_id, **payload)

    def resolve(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def isolate(self, battle, actor, available):
        for code in ('hisoka_stick', 'hisoka_poker_bomb', 'hisoka_thread', 'hisoka_naraka'):
            if code != available:
                skill = actor.get_skill(code)
                skill.sync_turn_scope(battle)
                skill.uses_this_turn = 1
        actor.get_skill('hisoka_circus_mirage').cooldown_remaining = 1
        actor.current_mana = 0
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()

    def sticky_free_choice_and_expiry(self):
        actor, friend, target, remote = (create_hero(code, side) for code, side in (
            ('excel_r156', 1), ('bard', 1), ('excel_r155', 2), ('bard', 2)))
        battle = self.make_board([(actor, 3, 5), (friend, 3, 8), (target, 9, 5), (remote, 10, 5)],
                                 (actor, friend, target, remote))
        target.current_mana = 2
        code = 'hisoka_stick'
        self.isolate(battle, actor, code)
        control = self.skill(actor, code, target)
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.skill(actor, code, remote))

        def play(board, action):
            source, foe, ally = (board.get_unit(unit.unit_id) for unit in (actor, target, friend))
            hp = foe.current_hp
            self.assertEqual(action['target_unit_id'], foe.unit_id)
            self.resolve(board, action)
            self.assertEqual((foe.current_hp, source.current_mana), (hp, 0))
            self.assertEqual(foe.get_status('粘着力封锁').duration, 3)
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            self.advance(board, ally)
            self.assertEqual(foe.get_status('粘着力封锁').duration, 3)
            for duration in (3, 2, 1):
                self.advance(board, foe)
                self.assertEqual(foe.get_status('粘着力封锁').duration, duration)
                normal = dict(type='move', unit_id=foe.unit_id, x=8, y=foe.position.y)
                with self.assertRaises(core.ActionError):
                    board.perform_action(normal)
                if duration == 3:
                    self.resolve(board, dict(type='skill', skill_code='fly_leap', unit_id=foe.unit_id, x=9, y=8))
                    self.assertEqual((foe.position, foe.current_mana), (core.Position(9, 8), 1))
                self.resolve(board, {'type': 'end_turn'})
            self.advance(board, foe)
            self.assertFalse(foe.has_status('粘着力封锁'))
            self.resolve(board, normal)
            self.assertEqual((foe.position, foe.current_hp), (core.Position(8, 8), hp))
            return dict(locked_owner_turns=3, flying_allowed=True, hp=hp, release=foe.position.to_dict())

        self.compare(battle, actor, '范六处有可移动敌将，七格目标不能选择，保留粘着力有实际走位收益', control, play)

    def poker_free_choice_and_expiry(self):
        actor, attacker, next_attacker, target = (create_hero(code, side) for code, side in (
            ('excel_r156', 1), ('bard', 1), ('bard', 1), ('excel_r151', 2)))
        battle = self.make_board([(actor, 4, 5), (attacker, 6, 4), (next_attacker, 7, 5), (target, 6, 5)],
                                 (actor, attacker, target, next_attacker))
        target.current_hp = target.max_health = 12
        target.current_mana = 3
        code = 'hisoka_poker_bomb'
        self.isolate(battle, actor, code)
        control = self.skill(actor, code, target)

        def play(board, action):
            source, first, second, foe = (board.get_unit(unit.unit_id)
                                          for unit in (actor, attacker, next_attacker, target))
            self.assertEqual(action['target_unit_id'], foe.unit_id)
            self.resolve(board, action)
            self.assertEqual((foe.current_hp, source.current_mana), (12, 0))
            self.assertTrue(foe.has_status('扑克炸弹封被动'))
            with self.assertRaises(core.ActionError):
                board.perform_action(control)
            self.advance(board, first)
            board.perform_action(dict(type='attack', unit_id=first.unit_id, target_unit_id=foe.unit_id))
            self.assertIsNotNone(board.pending_chain)
            self.assertEqual(board.pending_chain.current_unit_id(), foe.unit_id)
            options = {item['action_code'] for item in board.reaction_snapshot_for(foe)['actions']}
            self.assertNotIn('protection', options)
            self.assertIn('block', options)
            self.settle(board)
            self.assertLess(foe.current_hp, 12)
            self.advance(board, foe)
            self.assertFalse(foe.has_status('扑克炸弹封被动'))
            self.advance(board, second)
            board.perform_action(dict(type='attack', unit_id=second.unit_id, target_unit_id=foe.unit_id))
            self.assertEqual(board.pending_chain.current_unit_id(), foe.unit_id)
            self.assertIn('protection', {item['action_code'] for item in board.reaction_snapshot_for(foe)['actions']})
            before, mana = foe.current_hp, foe.current_mana
            self.resolve(board, dict(type='chain_react', unit_id=foe.unit_id, action_code='protection'))
            self.assertEqual((foe.current_hp, foe.current_mana), (before, mana - 1))
            return dict(guard_unavailable_before_turn=True, free_block_available=True,
                        hp=before, protection_mana_paid=1)

        self.compare(battle, actor, '友军先于邻敌行动，封被动可打穿保护，但仍需面对免费格挡', control, play)

    def hostile_control_defenses(self):
        actor, immune, shielded = (create_hero(code, side) for code, side in (
            ('excel_r156', 1), ('bard', 2), ('bard', 2)))
        battle = self.make_board([(actor, 4, 5), (immune, 7, 5), (shielded, 6, 7)],
                                 (actor, immune, shielded))
        immune.magic_immunity = True
        shielded.shields = 1
        hp = (immune.current_hp, shielded.current_hp)
        self.resolve(battle, self.skill(actor, 'hisoka_stick', immune))
        self.assertFalse(immune.has_status('粘着力封锁'))
        self.resolve(battle, self.skill(actor, 'hisoka_poker_bomb', shielded))
        self.assertFalse(shielded.has_status('扑克炸弹封被动'))
        self.assertEqual(shielded.total_shields(), 0)
        self.assertEqual((immune.current_hp, shielded.current_hp), hp)

    def uncapped_affiliation_means_both_sides(self):
        actor = create_hero('excel_r156', 1)
        allies = [create_hero('bard', 1) for _ in range(3)]
        enemy = create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (allies[0], 4, 5), (allies[1], 5, 6),
                                 (allies[2], 6, 5), (enemy, 10, 7)], (actor, enemy, *allies))
        hp = [unit.current_hp for unit in allies]
        self.resolve(battle, self.skill(actor, 'hisoka_stick', allies[0]))
        self.assertTrue(allies[0].has_status('粘着力封锁'))
        self.resolve(battle, self.skill(actor, 'hisoka_poker_bomb', allies[1]))
        self.assertTrue(allies[1].has_status('扑克炸弹封被动'))
        path = [dict(x=x, y=5) for x in (7, 8, 9)]
        self.resolve(battle, self.skill(actor, 'hisoka_thread', allies[2], path=path))
        self.assertEqual(allies[2].position, core.Position(9, 5))
        self.assertEqual([unit.current_hp for unit in allies], hp)
