"""R172 armor deployment in real standard-AI reaction windows."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import BlockCounterTrait, FlagStatus
from wujiang.tactical.heroes.operational_knight import OperationalIronHorse
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class BeetleArmorAudit(MirrorCommonAudit):
    armor_code = 'beetle_armor_deploy'
    armor_name = '铠甲部署'

    @staticmethod
    def attack(attacker, target):
        return dict(type='attack', unit_id=attacker.unit_id, target_unit_id=target.unit_id)

    def deploy(self, actor):
        return dict(type='chain_react', unit_id=actor.unit_id, action_code=self.armor_code)

    def window(self, board, actor):
        for _ in range(30):
            window = board.pending_chain
            self.assertIsNotNone(window)
            if window.current_unit_id() == actor.unit_id:
                choices = board.reaction_snapshot_for(actor)['actions']
                self.assertIn(self.armor_code, {entry['action_code'] for entry in choices})
                return choices
            board.perform_action({'type': 'chain_skip'})
        self.fail('没有进入甲虫的铠甲选择窗口')

    def standard_deploys_to_survive_a_lethal_attack(self):
        actor, enemy = create_hero('excel_r172', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 7, 5)], (enemy, actor))
        actor.current_hp, actor.current_mana, enemy.base_stats.attack = 0.125, 0, 5
        incoming = self.attack(enemy, actor)
        board.perform_action(incoming)
        self.window(board, actor)
        self.assertEqual((actor.get_skill(self.armor_code).chain_speed, actor.stat('defense')), (2, 5))
        self.save_board(board, actor, '30单位，零魔甲虫面对真实致命普攻，防御由守5升8即能生存')

        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(actor.unit_id, skipped.units)
        self.play(board, self.deploy(actor))
        state = (actor.current_hp, actor.stat('defense'), actor.current_mana)
        self.assertEqual(state, (0.3125, 8, 0))
        self.assertEqual(actor.get_skill(self.armor_code).cooldown_remaining, 2)
        self.assertTrue(all((actor.cannot_move, actor.cannot_attack, actor.cannot_use_skills)))

        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        options = restored.reaction_snapshot_for(owner)['actions']
        wall, cpu = perf_counter(), process_time()
        chosen = ai.choose_chain_reaction(restored, owner, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(incoming=incoming, skip_survives=False,
                    manual=self.deploy(actor), manual_state=state, standard=chosen))
        self.assertEqual((chosen or {}).get('action_code'), self.armor_code)
        self.play(restored, chosen)
        self.assertEqual((owner.current_hp, owner.stat('defense'), owner.current_mana), state)
        self.assertTrue(owner.has_status(self.armor_name))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(options), choice=chosen,
                    verified_components=[self.armor_code], samples_wall_cpu_ms=[elapsed],
                    selection='真实敌方致命普攻窗口中完整标准AI选择铠甲部署'))

    def standard_skips_a_needless_deployment_and_keeps_the_attack(self):
        actor, enemy = create_hero('excel_r172', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 6, 5)], (enemy, actor))
        actor.current_hp, actor.current_mana = 0.95, 0
        enemy.current_hp, enemy.current_mana = 0.125, 0
        enemy.base_stats.attack, enemy.base_stats.defense = 1, 3
        incoming = self.attack(enemy, actor)
        board.perform_action(incoming)
        self.window(board, actor)
        self.save_board(board, actor, '30单位，满血附近仅受弱攻击，放弃装甲可在本人轮击倒相邻残血攻击者')

        manual = self.deploy(actor)
        self.play(board, manual)
        self.assertEqual((actor.current_hp, actor.stat('defense')), (0.9961, 8))
        self.advance(board, actor)
        self.assertTrue(actor.has_status(self.armor_name))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.attack(actor, enemy))
        self.assertIn(enemy.unit_id, board.units)

        restored = self.restore()
        owner = restored.get_unit(actor.unit_id)
        rival = restored.get_unit(enemy.unit_id)
        chosen = ai.choose_chain_reaction(restored, owner, restored.reaction_snapshot_for(owner)['actions'], 'standard')
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=manual,
                    manual_hp=actor.current_hp, manual_next_attack=False, standard=chosen))
        self.assertIsNone(chosen)
        self.settle(restored)
        self.assertEqual((owner.current_hp, owner.stat('defense')), (0.9188, 5))
        self.advance(restored, owner)
        self.assertFalse(owner.has_status(self.armor_name))
        self.play(restored, self.attack(owner, rival))
        self.assertNotIn(rival.unit_id, restored.units)
        atomic_json(Path('outcome.json'), dict(incoming=incoming, manual=manual, manual_hp=actor.current_hp,
                    manual_next_attack=False, standard=chosen, standard_hp=owner.current_hp,
                    standard_followup_destroyed=rival.unit_id))

    def a_real_own_turn_reaction_keeps_the_lock_through_the_next_own_end(self):
        actor, doctor = create_hero('excel_r172', 1), create_hero('excel_r144', 2)
        actor.traits.append(BlockCounterTrait().bind(actor))
        board = self.make_board([(actor, 5, 5), (doctor, 7, 5)], (doctor, actor))
        actor.max_health = actor.current_hp = 4
        actor.current_mana, actor.cannot_heal, doctor.base_stats.attack = 1, True, 1
        torture = self.skill(doctor, 'torture_wheel', target_unit_id=actor.unit_id)
        board.perform_action(torture)
        self.window(board, actor)
        self.settle(board)
        self.assertTrue(actor.has_status('拷问轮'))
        self.advance(board, actor)
        self.assertTrue(board.unit_can_use_block_counter(actor))
        board.perform_action(dict(type='move', unit_id=actor.unit_id, x=6, y=5))
        self.window(board, actor)
        self.assertEqual((board.current_turn_unit(), board.pending_chain.queued_action.actor_id), (actor, doctor.unit_id))
        applied = board.turn_number
        self.play(board, self.deploy(actor))
        armor = actor.get_skill(self.armor_code)
        self.assertEqual((actor.current_hp, actor.stat('defense'), actor.current_mana, armor.cooldown_remaining),
                         (1, 8, 1, 2))
        actor.add_status(FlagStatus('试验中的独立移动限制', 'cannot_move', duration=5))
        self.assertFalse(board.unit_can_use_block_counter(actor))
        self.assertTrue(all((actor.cannot_move, actor.cannot_attack, actor.cannot_use_skills)))

        self.advance(board, doctor)
        self.assertEqual((actor.has_status(self.armor_name), actor.stat('defense'), armor.cooldown_remaining),
                         (True, 8, 1))
        incoming = self.attack(doctor, actor)
        announced = board.build_queued_action(incoming)
        unavailable = {option.action_code for option in board.available_reaction_options(actor, announced)}
        self.assertTrue(unavailable.isdisjoint({self.armor_code, 'protection', 'block', 'counter'}))
        self.play(board, incoming)
        self.assertAlmostEqual(actor.current_hp, 0.9961, places=4)
        self.advance(board, actor)
        self.assertTrue(actor.has_status(self.armor_name))
        for action in (dict(type='move', unit_id=actor.unit_id, x=6, y=6), self.attack(actor, doctor),
                       self.skill(actor, 'beetle_full_force')):
            with self.assertRaises(core.ActionError):
                board.perform_action(action)

        self.advance(board, doctor)
        self.assertEqual((actor.has_status(self.armor_name), actor.stat('defense'), armor.cooldown_remaining),
                         (False, 5, 0))
        self.assertEqual((actor.cannot_move, actor.cannot_attack, actor.cannot_use_skills), (True, False, False))
        self.assertTrue(board.unit_can_use_block_counter(actor))
        board.perform_action(incoming)
        recovered = {entry['action_code'] for entry in self.window(board, actor)}
        self.assertTrue({self.armor_code, 'protection', 'block', 'counter'} <= recovered)
        self.play(board, self.deploy(actor))
        self.assertEqual((armor.cooldown_remaining, armor.uses_this_battle, actor.stat('defense'), actor.current_mana),
                         (2, 2, 8, 1))
        atomic_json(Path('outcome.json'), dict(applied_on_owner_turn=applied, restored_by=board.turn_number,
                    hp=actor.current_hp, defense=actor.stat('defense'), never_healed=True,
                    buff_reapplied=actor.has_status(self.armor_name), restrictions_restored=sorted(recovered)))

    def deployment_applies_to_the_actual_mounted_recipient(self):
        actor, enemy = create_hero('excel_r172', 1), create_hero('bard', 2)
        sniper = create_hero('excel_r168', 2)
        horse = OperationalIronHorse(1)
        board = self.make_board([(actor, 5, 5), (horse, 6, 5), (enemy, 8, 5), (sniper, 8, 7)],
                                (actor, enemy, sniper))
        self.play(board, dict(type='move', unit_id=actor.unit_id, x=6, y=5))
        self.assertIs(board.mounted_unit_for(actor), horse)
        self.advance(board, enemy)
        actor.current_mana, enemy.base_stats.attack = 0, 5
        horse.current_hp = 0.5
        before_rider = (actor.current_hp, actor.stat('defense'))
        board.perform_action(self.attack(enemy, horse))
        choices = self.window(board, actor)
        option = next(item for item in choices if item['action_code'] == self.armor_code)
        self.assertEqual(option['preview']['target_unit_ids'], [horse.unit_id])
        self.assertIn(horse.unit_id, board.pending_chain.queued_action.target_unit_ids)
        self.play(board, self.deploy(actor))
        self.assertEqual((horse.current_hp, horse.stat('defense')), (0.6875, 8))
        self.assertTrue(horse.has_status(self.armor_name))
        self.assertTrue(all((horse.cannot_attack, horse.cannot_move, horse.cannot_use_skills)))
        self.assertEqual((actor.current_hp, actor.stat('defense')), before_rider)
        self.assertFalse(actor.has_status(self.armor_name))

        self.advance(board, sniper)
        sniper.base_stats.attack, sniper.current_mana = 8, 0
        direct = self.attack(sniper, actor)
        announced = board.build_queued_action(direct)
        self.assertEqual(announced.target_unit_ids, [actor.unit_id])
        self.assertTrue(announced.payload['attack_mounted_rider_directly'])
        self.play(board, direct)
        self.assertNotIn(actor.unit_id, board.units)
        self.assertTrue(horse.has_status(self.armor_name))
        self.assertEqual((horse.current_hp, horse.stat('defense')), (0.6875, 8))
        atomic_json(Path('outcome.json'), dict(mount=horse.unit_id, selection=self.deploy(actor),
                    preview=option['preview'], mount_hp=horse.current_hp, mount_defense=horse.stat('defense'),
                    rider_before_direct_attack=before_rider, direct_kill=direct))
