"""R185 native MK2 identity, permanent upgrade, and real owner-turn cooldown."""

from pathlib import Path

from hero_audit_spear_left_traits import SpearLeftTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class OrcaUpgradeAudit(SpearLeftTraitsAudit):
    mk2 = 'orca_mk2'
    upgrade_code = 'orca_mk2_plus'
    gained = {'water_wave_cannon', 'evasion', 'orca_fish_missile'}

    def summon_mk2(self, battle, ship, x, y):
        self.play(battle, self.skill(ship, self.mk2, x=x, y=y))
        return next(unit for unit in battle.player_units(ship.player_id)
                    if unit.hero_code == self.mk2 and unit.summoner_id == ship.unit_id
                    and unit.position == core.Position(x, y))

    def standard_upgrades_the_near_craft_without_restoring_spent_actions(self):
        ship, trainer, long_target = (create_hero(code, side) for code, side in
                                      (('excel_r185', 1), ('bard', 2), ('bard', 2)))
        trainer.base_stats.defense = long_target.base_stats.defense = 3
        trainer.max_health = trainer.current_hp = long_target.max_health = long_target.current_hp = 4
        trainer.current_mana = long_target.current_mana = 0
        board = self.make_board([(ship, 2, 2), (trainer, 8, 3), (long_target, 9, 4)],
                                (ship, trainer, long_target))
        craft = self.summon_mk2(board, ship, 4, 3)
        self.advance(board, ship)
        self.assertIn(craft, board.current_turn_bundle_units())
        self.assertEqual((craft.stat('speed'), craft.targeting_range(), craft.current_mana, craft.max_mana()),
                         (4, 4, 0, 0))
        self.assertFalse(board.unit_target_in_range_and_line(craft, long_target, craft.targeting_range()))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.attack(craft, long_target))
        self.play(board, self.attack(craft, trainer))
        self.assertEqual((craft.attacks_used, trainer.current_hp), (1, 3))
        self.play(board, self.move(craft, 4, 4))
        self.assertEqual(craft.normal_move_actions_used, 1)
        craft.current_hp = 0.75
        spare = self.summon_mk2(board, ship, 1, 3)
        for x in (1, 2):
            board.remove_unit(next(unit for unit in board.all_units() if unit.position == core.Position(x, 12)))
        ship.cannot_move = ship.cannot_attack = True
        for code in ('orca_shell', 'orca_water_fish'):
            ship.get_skill(code).cooldown_remaining = 2
        self.assertFalse(spare.can_take_turn_actions(board))
        upgrade = ship.get_skill(self.upgrade_code)
        self.assertCountEqual(upgrade.targets(board, ship), (craft, spare))
        self.save_board(board, ship, '己方两架均可升级，已移动和攻击的前线低血MK2更接近真实敌人')
        hand = self.skill(ship, self.upgrade_code, target_unit_id=craft.unit_id)

        def apply(world, action):
            owner, child, alternate = (world.get_unit(unit.unit_id) for unit in (ship, craft, spare))
            old_skills = set(child.skill_map())
            before_owner_mana = owner.current_mana
            self.play(world, action)
            self.assertIs(world.get_unit(craft.unit_id), child)
            self.assertEqual((child.name, child.hero_code, child.summoner_id, child.player_id,
                              child.current_hp, child.current_mana, child.max_mana(), child.position),
                             ('水陆两栖mk2+', self.mk2, owner.unit_id, owner.player_id, 0.75, 0, 5, core.Position(4, 4)))
            self.assertEqual(tuple(child.stat(stat) for stat in ('attack', 'defense', 'speed', 'attack_range')),
                             (4, 4, 5, 5))
            after_skills = set(child.skill_map())
            self.assertEqual((after_skills - old_skills, old_skills - after_skills), (self.gained, set()))
            self.assertFalse(getattr(alternate, 'orca_upgraded', False))
            self.assertEqual((child.attacks_used, child.normal_move_actions_used, owner.current_mana,
                              owner.get_skill(self.upgrade_code).cooldown_remaining),
                             (1, 1, before_owner_mana, 2))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.attack(child, world.get_unit(long_target.unit_id)))
            return dict(identity=child.unit_id, hp=child.current_hp, gained=sorted(after_skills - old_skills),
                        attack_count=child.attacks_used, move_count=child.normal_move_actions_used,
                        mana=child.current_mana, mana_cap=child.max_mana(), cooldown=owner.get_skill(self.upgrade_code).cooldown_remaining)

        expected = apply(board, hand)
        world = self.restore()
        selected, candidates = self.standard_turn(world, world.get_unit(ship.unit_id))
        atomic_json(Path('outcome.json'), dict(manual=hand, standard=selected, candidates=candidates,
                                              manual_result=expected))
        self.assertEqual(selected, hand)
        actual = apply(world, selected)
        self.assertEqual(actual, expected)
        child = world.get_unit(craft.unit_id)
        availability = {code: [None, child.get_skill(code).can_use(world, child)[0]]
                        for code in ('water_wave_cannon', 'orca_fish_missile')}
        atomic_json(Path('form.json'), dict(action=selected, created={}, gained=actual['gained'], lost=[],
                                           availability=availability))

        self.advance(board, ship)
        other = self.skill(ship, self.upgrade_code, target_unit_id=spare.unit_id)
        self.assertEqual(upgrade.cooldown_remaining, 1)
        with self.assertRaises(core.ActionError):
            board.perform_action(other)
        self.assertTrue(board.unit_target_in_range_and_line(craft, long_target, craft.targeting_range()))
        self.play(board, self.attack(craft, long_target))
        self.assertEqual(long_target.current_hp, 3)
        self.advance(board, ship)
        self.assertEqual(upgrade.cooldown_remaining, 0)
        with self.assertRaises(core.ActionError):
            board.perform_action(hand)
        self.play(board, other)
        self.assertEqual((upgrade.cooldown_remaining, spare.stat('attack_range'), spare.current_mana, spare.max_mana()), (2, 5, 0, 5))
        atomic_json(Path('outcome.json'), dict(manual=hand, standard=selected, candidates=candidates,
                    manual_result=expected, standard_result=actual, subsequent_cooldown=[2, 1, 0, 2],
                    second_owned=spare.unit_id, range_five_hit=long_target.unit_id))

    def upgrade_reaches_other_summoners_and_preserves_their_ownership(self):
        ship, allied_ship, enemy_ship = (create_hero('excel_r185', side) for side in (1, 1, 2))
        board = self.make_board([(ship, 2, 2), (allied_ship, 0, 5), (enemy_ship, 5, 5)],
                                (allied_ship, enemy_ship, ship))
        self.assertIs(board.current_turn_unit(), allied_ship)
        allied = self.summon_mk2(board, allied_ship, 2, 5)
        self.advance(board, enemy_ship)
        enemy = self.summon_mk2(board, enemy_ship, 4, 5)
        self.advance(board, ship)
        remote = self.summon_mk2(board, ship, 4, 3)
        self.advance(board, ship)
        self.play(board, self.move(remote, 8, 3))
        near = self.summon_mk2(board, ship, 4, 3)
        skill = ship.get_skill(self.upgrade_code)
        observed = skill.preview(board, ship)['target_unit_ids']
        self.assertTrue(all(board.unit_target_in_range_and_line(ship, unit, ship.targeting_range())
                            for unit in (allied, enemy, near)))
        self.assertGreater(board.distance_between_units(ship, remote), ship.targeting_range())
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(ship, self.upgrade_code, target_unit_id=remote.unit_id))
        record = dict(observed_targets=observed, expected_targets=[allied.unit_id, enemy.unit_id, near.unit_id],
                      out_of_range=remote.unit_id, declarations={})
        for unit, owner in ((allied, allied_ship), (enemy, enemy_ship)):
            try:
                self.play(board, self.skill(ship, self.upgrade_code, target_unit_id=unit.unit_id))
            except core.ActionError as exc:
                record['declarations'][unit.unit_id] = dict(error=str(exc))
                continue
            self.assertIs(board.get_unit(unit.unit_id), unit)
            self.assertEqual((unit.player_id, unit.summoner_id, unit.name, unit.current_mana, unit.max_mana()),
                             (owner.player_id, owner.unit_id, '水陆两栖mk2+', 0, 5))
            record['declarations'][unit.unit_id] = dict(owner=unit.summoner_id, player=unit.player_id,
                                                       upgraded=unit.orca_upgraded)
            self.advance(board, ship)
            self.assertEqual(skill.cooldown_remaining, 1)
            self.advance(board, ship)
            self.assertEqual(skill.cooldown_remaining, 0)
        atomic_json(Path('outcome.json'), record)
        self.assertCountEqual(observed, record['expected_targets'])
        self.assertTrue(all(row.get('upgraded') for row in record['declarations'].values()))
