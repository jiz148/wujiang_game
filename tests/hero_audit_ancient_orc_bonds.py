"""R201 conditional Auto Chess grants exercised with original units and real actions."""

from pathlib import Path
import random
from types import SimpleNamespace

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts, synergy_description
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class AncientOrcBondAudit(MirrorCommonAudit):
    @staticmethod
    def entries(sponsors, keys):
        pieces = [SimpleNamespace(code=unit.hero_code) for unit in sponsors]
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'race', 'attribute')}
                for unit in sponsors}
        return [entry for entry in synergy_counts(pieces, tags) if (entry['category'], entry['name']) in keys]

    def fixture(self, actor, foes, sponsors, entries):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=24, height=24)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        board.add_unit(actor, Position(5, 5))
        for foe, pos in foes:
            board.add_unit(foe, pos)
        for index, sponsor in enumerate(sponsors):
            board.add_unit(sponsor, Position(18 + index % 2 * 3, 3 + index // 2 * 4))
        for index in range(30 - 1 - len(foes) - len(sponsors)):
            board.add_unit(create_hero('elite_soldier', 1 + index % 2),
                           Position(1 + index % 12, 17 + index // 12))
        board.add_field_effect(SynergyField({1: entries}))
        board.field_effects[-1].apply_initial(board)
        board.configure_turn_order([actor.unit_id, *(foe.unit_id for foe, _ in foes)])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), actor)
        self.assertEqual(len(board.units), 30)
        return board

    def sword2_grants_an_independent_free_pierce_and_full_standard_uses_it_unfunded(self):
        orc = create_hero('excel_r201', 1)
        swords = [create_hero('excel_r' + number, 1) for number in ('021', '041', '047', '049', '055', '114')]
        keys = {('role', '剑士')}
        threshold, = self.entries([orc, *swords[:5]], keys)
        active, = self.entries([orc, *swords], keys)
        self.assertEqual(orc.role, '勇者')
        self.assertEqual((threshold['count'], threshold['tier'], active['count'], active['tier']), (5, 1, 6, 2))
        self.assertIn('所有己方武将每回合可以不费魔使用一次穿刺', synergy_description('role', '剑士', 2))
        native, free = 'pierce', 'chess_synergy_pierce'
        self.assertIn(native, orc.skill_map())
        self.assertNotIn(free, orc.skill_map())
        foes = [create_hero('elite_soldier', 2) for _ in range(4)]
        positions = [Position(4, 5), Position(3, 5), Position(5, 6), Position(5, 7)]
        board = self.fixture(orc, list(zip(foes, positions)), swords, [active])
        self.assertIn(free, orc.skill_map())
        self.assertNotIn(free, foes[0].skill_map())
        self.assertEqual((orc.get_skill(native).mana_cost, orc.get_skill(free).mana_cost), (1.5, 0))
        self.assertEqual(orc.normal_move_actions_per_turn(), 2)
        orc.current_mana = 0
        for foe in foes:
            foe.current_hp, foe.current_mana, foe.base_stats.defense = 0.25, 0, 1
        for foe in foes[2:]:
            foe.shields = 1
        self.play(board, self.skill(orc, 'ancient_orc_fenghuo', cells=[
            dict(x=x, y=y) for y in (3, 4) for x in (5, 6)
        ]))
        self.assertFalse(orc.get_skill('ancient_orc_fenghuo').can_use(board, orc)[0])
        def spell(actor, code, cells):
            return self.skill(actor, code, cells=[cell.to_dict() for cell in cells])

        with self.assertRaises(ActionError):
            board.perform_action(spell(orc, native, positions[:2]))
        self.assertIsNotNone(board.build_queued_action(spell(orc, free, positions[:2])))
        self.save_board(board, orc, '剑士六人二级羁绊给勇者免费穿刺。0魔，西向双击破，南向仅能破盾。',
                        sponsors=[unit.hero_code for unit in swords], native_mana_fee=1.5)

        def complete(world, action):
            source = world.get_unit(orc.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', orc.unit_id, free))
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [foe.unit_id for foe in foes[:2]])
            self.play(world, action)
            self.assertTrue(all(foe.unit_id not in world.units for foe in foes[:2]))
            result = (source.current_mana, source.get_skill(free).uses_this_turn,
                      source.get_skill(native).uses_this_turn, source.attacks_used)
            self.assertEqual(result, (0, 1, 0, 0))
            return result

        hand = spell(orc, free, positions[:2])
        manual = complete(board, hand)
        orc.gain_mana(1.5)
        with self.assertRaises(ActionError):
            board.perform_action(spell(orc, free, positions[2:]))
        self.play(board, spell(orc, native, positions[2:]))
        self.assertEqual((orc.current_mana, orc.get_skill(free).uses_this_turn,
                          orc.get_skill(native).uses_this_turn), (0, 1, 1))
        self.assertEqual([(foe.current_hp, foe.total_shields()) for foe in foes[2:]], [(0.25, 0), (0.25, 0)])
        trial = self.restore()
        action, _ = ai.choose_turn_bundle_action(trial, trial.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_action=action))
        autonomous = complete(trial, action)
        atomic_json(Path('outcome.json'), dict(manual=manual, paid=[0, 1, 1], standard_action=action,
                                             standard=autonomous, sword2=active, enemy_shields_consumed=2))

    def native_brave_orc_earth_bonds_really_modify_attack_damage_and_counterpart(self):
        orc, enemy = create_hero('excel_r201', 1), create_hero('excel_r201', 2)
        sponsors = [create_hero('excel_r043', 1), create_hero('excel_r077', 1)]
        keys = {('role', '勇者'), ('race', '兽人'), ('attribute', '土')}
        active = self.entries([orc, *sponsors], keys)
        self.assertEqual({(item['category'], item['name'], item['count'], item['tier'])
                          for item in active}, {(*key, 3, 1) for key in keys})
        board = self.fixture(orc, [(enemy, Position(6, 5))], sponsors, active)
        enemy.current_hp = enemy.max_health = orc.current_hp = orc.max_health = 10
        enemy.base_stats.attack = 7
        strike = dict(type='attack', unit_id=orc.unit_id, target_unit_id=enemy.unit_id, **enemy.position.to_dict())
        self.assertEqual(orc.attack_actions_per_turn(), 1)
        random.seed(4)
        self.play(board, strike)
        self.assertLess(enemy.current_hp, 10)
        self.assertEqual((orc.attacks_used, orc.attack_actions_per_turn(), enemy.stat('attack')), (1, 2, 6))
        first_hp = enemy.current_hp
        random.seed(0)
        self.play(board, strike)
        self.assertLess(enemy.current_hp, first_hp)
        self.assertEqual((orc.attacks_used, enemy.stat('attack')), (2, 6))
        self.advance(board, enemy)
        enemy.current_mana = 1.5
        self.assertEqual(enemy.stat('attack'), 6)
        orc.base_stats.defense = enemy.stat('attack') - 1
        incoming = self.skill(enemy, 'pierce', cells=[orc.position.to_dict(), dict(x=4, y=5)])
        self.save_board(board, enemy, '勇者一级为双方通用减伤。兽人返还普攻，土降低攻击且不叠加。',
                        sponsors=[unit.hero_code for unit in sponsors], mitigation_seeds=[0, 4])

        def defend(world, seed, *, guard_succeeds):
            victim, caster = world.get_unit(orc.unit_id), world.get_unit(enemy.unit_id)
            before = victim.current_hp
            witness = random.Random(seed)
            random.seed(seed)
            world.perform_action(incoming)
            self.assertIsNotNone(world.pending_chain)
            self.assertEqual(world.pending_chain.pending_reactor_ids, [victim.unit_id])
            witness.random()  # The real reaction window samples one priority for its one defender.
            self.assertEqual(random.getstate(), witness.getstate())
            self.assertEqual(witness.random() < 0.5, guard_succeeds)
            self.settle(world)
            self.assertEqual(caster.current_mana, 0)
            self.assertEqual(random.getstate(), witness.getstate())
            return before - victim.current_hp

        no_proc = defend(self.restore(), 0, guard_succeeds=False)
        reduced = defend(board, 4, guard_succeeds=True)
        power, defense = enemy.stat('attack'), orc.stat('defense')
        self.assertEqual(no_proc, board.damage_rule.calculate_damage(power, defense))
        self.assertEqual(reduced, board.damage_rule.calculate_damage(power - 1, defense))
        self.assertLess(reduced, no_proc)
        self.advance(board, orc)
        self.assertEqual(enemy.stat('attack'), 7)
        atomic_json(Path('outcome.json'), dict(active=active, real_attacks=2, attack_debuff=1,
                                             before_normal_skill_damage=no_proc, after_brave_reduction=reduced,
                                             expired_attack=enemy.stat('attack'), seeds=[0, 4],
                                             reactor_priority_draws=1, committed_mitigation_draws=1))
