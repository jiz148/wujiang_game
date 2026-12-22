"""R154 龙吼。守与超强再生能力的正式操作及标准 AI 对照。"""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


ROAR = 'giant_guard_roar'
REGENERATION = 'giant_regeneration'
GUARD_STATUS = '龙吼。守'
REGENERATION_STATUS = '超强再生能力'


class GiantDragonSupport(GreatGodChoices):
    @staticmethod
    def skill_action(actor, code, target=None):
        action = dict(type='skill', unit_id=actor.unit_id, skill_code=code)
        if target is not None:
            action['target_unit_id'] = target.unit_id
        return action

    def play_skill(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def spend_normal_actions(self, actor):
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()

    def guard_roar_control_and_standard_ai(self):
        actor = create_hero('excel_r154', 1)
        wing = create_hero('excel_r190', 1)
        ancient = create_hero('excel_r154', 1)
        foe_dragon = create_hero('excel_r190', 2)
        summon = create_hero('excel_r190', 1)
        clone = create_hero('excel_r190', 1)
        distant_dragon = create_hero('excel_r190', 1)
        non_dragon = create_hero('bard', 1)
        target = create_hero('bard', 2)
        summon.is_summon = True
        clone.is_clone = True
        target.base_stats.defense = 3
        battle = self.make_board([
            (actor, 5, 5), (wing, 8, 5), (foe_dragon, 3, 5), (summon, 5, 2),
            (clone, 2, 2), (distant_dragon, 9, 8), (non_dragon, 6, 4), (target, 5, 8),
            (ancient, 7, 3),
        ], (actor, wing, ancient, target))
        actor.current_hp, actor.current_mana = 0.25, 0
        for foe in (foe_dragon, target):
            foe.add_temporary_shields(2)
        self.spend_normal_actions(actor)
        control = self.skill_action(actor, ROAR)
        expected_ids = {actor.unit_id, wing.unit_id, ancient.unit_id}
        exclusions = (foe_dragon, summon, clone, distant_dragon, non_dragon)

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            friendly = board.get_unit(wing.unit_id)
            ancient_ally = board.get_unit(ancient.unit_id)
            enemy = board.get_unit(target.unit_id)
            roar = source.get_skill(ROAR)
            expected_area = {core.Position(x, y) for x in range(3, 9) for y in range(3, 9)}
            self.assertEqual(set(roar.get_target_cells_for_payload(board, source, action)), expected_area)
            self.assertTrue(set(board.unit_cells(friendly)) & expected_area)
            self.assertTrue(set(board.unit_cells(friendly)) - expected_area)
            self.assertEqual(set(roar.preview(board, source)['target_unit_ids']), expected_ids)
            declaration = board.build_queued_action(action)
            self.assertEqual(set(declaration.target_unit_ids), expected_ids)
            self.assertEqual(set(declaration.payload['giant_roar_targets']), expected_ids)
            self.assertFalse(declaration.hostile)

            recipients = (source, friendly, ancient_ally)
            base_stats = [(unit.stat('defense'), unit.stat('speed')) for unit in recipients]
            self.play_skill(board, action)
            boosted_stats = [(unit.stat('defense'), unit.stat('speed')) for unit in recipients]
            self.assertEqual(boosted_stats, [(guard + 1, speed + 1) for guard, speed in base_stats])
            for excluded in exclusions:
                self.assertFalse(board.get_unit(excluded.unit_id).has_status(GUARD_STATUS), excluded.unit_id)
            self.assertEqual(roar.cooldown_remaining, 3)
            with self.assertRaises(core.ActionError):
                board.perform_action(action)

            self.advance(board, friendly)
            self.assertTrue(source.has_status(GUARD_STATUS))
            self.assertTrue(friendly.has_status(GUARD_STATUS))
            self.assertEqual(roar.cooldown_remaining, 2)
            self.advance(board, ancient_ally)
            self.assertTrue(source.has_status(GUARD_STATUS))
            self.assertFalse(friendly.has_status(GUARD_STATUS))
            self.assertTrue(ancient_ally.has_status(GUARD_STATUS))
            self.advance(board, source)
            self.assertTrue(source.has_status(GUARD_STATUS))
            self.assertFalse(friendly.has_status(GUARD_STATUS))
            self.assertFalse(ancient_ally.has_status(GUARD_STATUS))
            self.assertEqual(roar.cooldown_remaining, 2)
            self.assertEqual((friendly.stat('defense'), friendly.stat('speed')), base_stats[1])

            enemy.max_health = enemy.current_hp = 2
            enemy.shields = 2
            attack = dict(type='attack', unit_id=source.unit_id, target_unit_id=enemy.unit_id)
            breath = source.get_skill('giant_remote_breath')
            pattern = next(cells for cells in breath.patterns(board, source)
                           if board.effect_units_at_cells(cells, ignore=source) == [enemy])
            breath_action = self.skill_action(source, breath.code)
            breath_action['cells'] = [cell.to_dict() for cell in pattern]
            expected_damage = board.damage_rule.calculate_damage(source.stat('attack') - 1, enemy.stat('defense'))
            self.assertGreater(expected_damage, 0)
            damage_receipts = []
            for strike, remaining in ((attack, 1), (breath_action, 0)):
                declaration = board.build_queued_action(strike)
                self.assertTrue(declaration.payload['half_ignore_shield'])
                self.assertFalse(declaration.payload['ignore_shield'])
                previous_hp = enemy.current_hp
                self.play_skill(board, strike)
                self.assertAlmostEqual(previous_hp - enemy.current_hp, expected_damage, places=4)
                self.assertEqual(enemy.total_shields(), remaining)
                self.assertTrue(source.has_status(GUARD_STATUS))
                damage_receipts.append(dict(action=strike, hp=enemy.current_hp, shields=remaining))

            self.advance(board, source)
            self.assertFalse(source.has_status(GUARD_STATUS))
            self.assertEqual((source.stat('defense'), source.stat('speed')), base_stats[0])
            self.assertEqual(roar.cooldown_remaining, 1)
            with self.assertRaises(core.ActionError):
                board.perform_action(action)
            enemy.shields = 1
            self.assertFalse(board.build_queued_action(attack).payload['half_ignore_shield'])
            previous_hp = enemy.current_hp
            self.play_skill(board, attack)
            self.assertEqual((enemy.current_hp, enemy.total_shields()), (previous_hp, 0))
            self.advance(board, source)
            self.assertEqual(roar.cooldown_remaining, 0)
            self.play_skill(board, action)
            self.assertTrue(source.has_status(GUARD_STATUS))
            self.assertTrue(friendly.has_status(GUARD_STATUS))
            self.assertEqual(roar.uses_this_battle, 2)
            cooldown_after_recast = roar.cooldown_remaining
            self.advance(board, ancient_ally)
            self.assertTrue(source.has_status(GUARD_STATUS))
            self.assertTrue(ancient_ally.has_status(GUARD_STATUS))
            self.play_skill(board, self.skill_action(ancient_ally, ROAR))
            for unit in recipients:
                self.assertEqual(sum(status.name == GUARD_STATUS for status in unit.statuses), 1)
            self.assertEqual([(unit.stat('defense'), unit.stat('speed')) for unit in recipients], boosted_stats)
            return dict(declared_targets=sorted(expected_ids), boosted_stats=boosted_stats,
                        excluded_units=[unit.unit_id for unit in exclusions],
                        shield_strikes=damage_receipts, expired_attack_hp=previous_hp,
                        cooldown_after_recast=cooldown_after_recast, second_caster=ancient_ally.unit_id)

        self.compare(battle, actor, '龙吼覆盖己方真飞龙、区分敌龙召唤物分身，护盾拦截可复核', control, play)

    def regeneration_control_and_standard_ai(self):
        actor = create_hero('excel_r154', 1)
        ally = create_hero('excel_r059', 1)
        enemy = create_hero('excel_r190', 2)
        distant = create_hero('excel_r190', 2)
        battle = self.make_board([(actor, 5, 5), (ally, 8, 5), (enemy, 5, 8), (distant, 11, 5)],
                                 (actor, ally, enemy, distant))
        actor.current_mana = 0
        ally.max_health, ally.current_hp = 2.5, 0.25
        ally.base_stats.mana, ally.current_mana = 9, 0
        enemy.max_health, enemy.current_hp, enemy.current_mana = 3.0, 0.25, 0
        enemy.add_temporary_shields(1)
        self.spend_normal_actions(actor)
        control = self.skill_action(actor, REGENERATION, ally)

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            friend = board.get_unit(ally.unit_id)
            opposing = board.get_unit(enemy.unit_id)
            self.assertEqual(action['target_unit_id'], friend.unit_id)
            regeneration = source.get_skill(REGENERATION)
            preview_ids = regeneration.preview(board, source)['target_unit_ids']
            self.assertIn(opposing.unit_id, preview_ids)
            self.assertNotIn(distant.unit_id, preview_ids)
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill_action(source, REGENERATION, distant))
            self.assertEqual(source.current_hp, 1.0)
            self.play_skill(board, action)
            self.assertEqual(source.current_hp, 0.75)
            self.assertEqual(source.current_mana, 0)
            self.assertFalse(opposing.has_status(REGENERATION_STATUS))
            self.assertEqual((friend.current_hp, friend.current_mana), (0.25, 0))
            self.advance(board, friend)
            recovery = []
            for turn in range(1, 5):
                self.assertTrue(friend.has_status(REGENERATION_STATUS))
                observed = [friend.current_hp, friend.current_mana]
                self.assertEqual(observed, [0.25 + 0.5 * turn, 2 * turn])
                recovery.append(observed)
                self.advance(board, opposing)
                self.assertEqual(friend.has_status(REGENERATION_STATUS), turn < 4)
                self.assertEqual([friend.current_hp, friend.current_mana], observed)
                self.advance(board, friend)
            self.assertFalse(friend.has_status(REGENERATION_STATUS))
            self.assertEqual((friend.current_hp, friend.current_mana), (2.5, 9))
            return dict(caster_hp=source.current_hp, caster_mana=source.current_mana,
                        recipient=friend.unit_id, opposing_untreated=opposing.unit_id,
                        four_recipient_turns=recovery, fifth_recipient_turn=[friend.current_hp, friend.current_mana])

        self.compare(battle, actor, '濒危且缺魔的己方年兽和更缺血的敌飞龙均在范内', control, play)

    def regeneration_self_and_health_floor(self):
        actor = create_hero('excel_r154', 1)
        enemy = create_hero('excel_r190', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 10, 5)], (actor, enemy))
        action = self.skill_action(actor, REGENERATION, actor)
        actor.current_hp, actor.current_mana = 0.25, 2.5
        with self.assertRaises(core.ActionError):
            battle.perform_action(action)
        self.assertEqual(actor.current_hp, 0.25)
        self.assertFalse(actor.has_status(REGENERATION_STATUS))

        actor.current_hp = 0.26
        self.save_board(battle, actor, '巨龙当前血0.26，对自己使用再生，四次本人轮恢复')
        self.play_skill(battle, action)
        self.assertTrue(actor.alive)
        self.assertEqual((actor.current_hp, actor.current_mana), (0.01, 2.5))
        self.advance(battle, enemy)
        self.assertTrue(actor.has_status(REGENERATION_STATUS))
        self.assertEqual((actor.current_hp, actor.current_mana), (0.01, 2.5))
        recovery = []
        for turn, hp in enumerate((0.26, 0.51, 0.76, 1), start=1):
            self.advance(battle, actor)
            self.assertTrue(actor.has_status(REGENERATION_STATUS))
            self.assertEqual((actor.current_hp, actor.current_mana), (hp, 3))
            recovery.append([actor.current_hp, actor.current_mana])
            self.advance(battle, enemy)
            self.assertEqual(actor.has_status(REGENERATION_STATUS), turn < 4)
        actor.current_hp, actor.current_mana = 0.5, 1
        self.advance(battle, actor)
        self.assertEqual((actor.current_hp, actor.current_mana), (0.5, 1))
        atomic_json(Path('outcome.json'), dict(action=action, rejected_at_hp=0.25,
                    admitted_at_hp=0.26, hp_after_payment=0.01, owner_turns=recovery,
                    fifth_owner_turn=[actor.current_hp, actor.current_mana]))

    def regeneration_allows_in_range_enemy(self):
        actor = create_hero('excel_r154', 1)
        nearby = create_hero('excel_r190', 2)
        remote = create_hero('excel_r190', 2)
        battle = self.make_board([(actor, 5, 5), (nearby, 8, 5), (remote, 11, 5)],
                                 (actor, nearby, remote))
        nearby.current_hp, nearby.current_mana = 0.5, 0
        actor.current_hp = 0.75
        self.save_board(battle, actor, '可对两格相距的敌方飞龙再生，超范敌方飞龙不可选择')
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.skill_action(actor, REGENERATION, remote))
        self.assertEqual(actor.current_hp, 0.75)
        self.play_skill(battle, self.skill_action(actor, ROAR))
        self.assertTrue(actor.has_status(GUARD_STATUS))
        action = self.skill_action(actor, REGENERATION, nearby)
        skill = actor.get_skill(REGENERATION)
        self.assertIn('没有伤害', skill.source_fragment)
        self.assertIn('没有伤害', skill.description)
        self.assertFalse(skill.directly_damages_on_use())
        self.assertFalse(battle.build_queued_action(action).payload['half_ignore_shield'])
        target = battle.validate_target(actor, nearby, action_name=skill.name, is_skill=True,
                                        is_hostile=True, resolve_defenses=False)
        self.assertFalse(target.half_ignore_shield)
        self.play_skill(battle, action)
        self.assertEqual(actor.current_hp, 0.5)
        self.assertEqual((nearby.current_hp, nearby.current_mana), (0.5, 0))
        self.assertTrue(nearby.has_status(REGENERATION_STATUS))
        self.assertFalse(remote.has_status(REGENERATION_STATUS))
        self.advance(battle, nearby)
        self.assertEqual((nearby.current_hp, nearby.current_mana), (0.75, 1))
        atomic_json(Path('outcome.json'), dict(action=action, caster_hp=actor.current_hp,
                    in_range_enemy=[nearby.unit_id, nearby.current_hp, nearby.current_mana],
                    rejected_out_of_range_enemy=remote.unit_id))
