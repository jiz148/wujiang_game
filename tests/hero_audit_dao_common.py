"""R162 通用穿刺、回避与剑士羁绊的正式30单位实战。"""

import gzip
from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.equipment_effects import EquipmentStatus
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts
from wujiang.tools.ai_stress import atomic_json


class DaoCommonAudit(GreatGodChoices):
    @staticmethod
    def restored():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    def use(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    @staticmethod
    def pierce(actor, *cells, code='pierce'):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code,
                    cells=[core.Position(*cell).to_dict() for cell in cells])

    def pierce_board(self, *, sword_bond=False):
        dao = create_hero('excel_r162', 1)
        near, far, edge, immune = [create_hero('bard', 2) for _ in range(4)]
        pieces = [(dao, 1, 6), (near, 2, 5), (far, 3, 5), (edge, 0, 5), (immune, 0, 4)]
        sword_recruits = [create_hero('excel_r162', 1) for _ in range(2)] if sword_bond else []
        pieces.extend((unit, 2 + index, 10) for index, unit in enumerate(sword_recruits))
        battle = self.make_board(pieces, (dao, edge))
        for enemy in (near, far, edge, immune):
            enemy.current_mana = 0
            enemy.base_stats.defense = 5 if sword_bond else 4
        near.current_hp = far.current_hp = 0.5
        edge.current_hp = edge.max_health = immune.current_hp = immune.max_health = 8
        immune.magic_immunity = True
        self.use(battle, dict(type='move', unit_id=dao.unit_id, x=1, y=5))
        self.assertEqual(dao.position, core.Position(1, 5))
        return battle, dao, (near, far, edge, immune), sword_recruits

    def pierce_choice(self):
        battle, dao, (near, far, edge, immune), _ = self.pierce_board()
        dao.current_mana, edge.shields = 5, 1
        enemy_ids = [near.unit_id, far.unit_id]
        control = self.pierce(dao, (2, 5), (3, 5))
        for wrong in (self.pierce(dao, (2, 5)), self.pierce(dao, (2, 5), (3, 7)),
                      self.pierce(dao, (2, 7), (3, 7))):
            with self.assertRaises(core.ActionError):
                battle.perform_action(wrong)
        self.assertEqual((dao.current_mana, dao.get_skill('pierce').uses_this_battle), (5, 0))

        def play(board, action):
            source = board.get_unit(dao.unit_id)
            skill = source.get_skill('pierce')
            shielded, protected = board.get_unit(edge.unit_id), board.get_unit(immune.unit_id)
            self.use(board, action)
            self.assertTrue(all(uid not in board.units for uid in enemy_ids))
            self.assertEqual((source.current_mana, skill.uses_this_turn), (3.5, 1))
            clipped = self.pierce(source, (0, 5))
            self.use(board, clipped)
            self.assertEqual((shielded.current_hp, shielded.total_shields()), (8, 0))
            self.assertEqual((source.current_mana, skill.uses_this_turn), (2, 2))
            with self.assertRaises(core.ActionError):
                board.perform_action(clipped)
            self.assertEqual((source.current_mana, skill.uses_this_battle), (2, 2))
            self.advance(board, source)
            guarded = self.pierce(source, (0, 4))
            self.assertTrue(skill.can_use(board, source, guarded)[0])
            before = source.current_mana
            self.use(board, guarded)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (before - 1.5, 1))
            self.assertEqual(protected.current_hp, 8)
            return dict(destroyed=enemy_ids, second_use_shields=shielded.total_shields(),
                        mana_after_two=2, third_rejected=True, next_owner_turn_used=True,
                        immune_hp=protected.current_hp)

        self.compare(battle, dao, '内侧两格同时终结，贴边截断、盾与魔免对照', control, play)

    def evasion_choice(self):
        dao, attacker, next_attacker = (create_hero(code, side) for code, side in
                                        [('excel_r162', 1), ('bard', 2), ('bard', 2)])
        battle = self.make_board([(dao, 5, 5), (attacker, 6, 5), (next_attacker, 5, 4)],
                                 (attacker, next_attacker, dao))
        dao.current_hp, dao.current_mana = 0.5, 2
        attacker.base_stats.attack = next_attacker.base_stats.attack = 10
        battle.blocked_cells.update({(4, 4), (4, 5), (4, 6), (6, 4), (6, 6)})
        attacker.base_attack_actions_per_turn = 3
        origin, escape = core.Position(5, 5), core.Position(5, 6)
        attack = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=dao.unit_id)
        battle.perform_action(attack)
        self.assertEqual(battle.pending_chain.current_unit_id(), dao.unit_id)
        self.assertEqual(battle.pending_chain.queued_action.target_unit_ids, [dao.unit_id])
        self.save_board(battle, dao, '敌方三次普攻额度，第一次真实致命普攻，只剩一格合法回避落点')
        self.assertEqual(dao.get_skill('evasion').chain_speed, 2)
        for x, y in ((5, 5), (6, 5), (5, 7)):
            with self.assertRaises(core.ActionError):
                battle.perform_action(dict(type='chain_react', unit_id=dao.unit_id, action_code='evasion', x=x, y=y))
        self.assertEqual((dao.current_mana, dao.get_skill('evasion').uses_this_battle), (2, 0))
        skipped = self.restored()
        self.settle(skipped)
        self.assertNotIn(dao.unit_id, skipped.units)

        def response(cell):
            return dict(type='chain_react', unit_id=dao.unit_id, action_code='evasion', **cell.to_dict())

        def dodge(board, payload, landing, mana, used):
            self.assertEqual(payload.get('action_code'), 'evasion')
            self.use(board, payload)
            source = board.get_unit(dao.unit_id)
            self.assertEqual((source.position, source.current_hp, source.current_mana,
                              source.normal_move_actions_used, source.get_skill('evasion').uses_this_turn),
                             (landing, 0.5, mana, 0, used))
            return dict(position=source.position.to_dict(), hp=source.current_hp, mana=source.current_mana)

        manual = response(escape)
        record = dict(attack=attack, no_reaction_destroyed=True, manual=manual,
                      manual_result=dodge(battle, manual, escape, 1.5, 1))
        battle.perform_action(attack)
        dodge(battle, response(origin), origin, 1, 2)
        self.assertEqual(attacker.attacks_used, 2)
        attacker.base_stats.attack = 1
        battle.perform_action(attack)
        options = battle.reaction_snapshot_for(dao)['actions']
        self.assertNotIn('evasion', {option['action_code'] for option in options})
        self.settle(battle)
        self.assertEqual((attacker.attacks_used, dao.current_hp, dao.current_mana), (3, 0.25, 1))
        self.advance(battle, next_attacker)
        self.assertEqual(dao.position, origin)
        battle.perform_action(attack | {'unit_id': next_attacker.unit_id})
        self.assertIn('evasion', {option['action_code'] for option in battle.reaction_snapshot_for(dao)['actions']})
        self.use(battle, response(escape))
        self.assertEqual((dao.position, dao.current_hp, dao.current_mana, dao.get_skill('evasion').uses_this_turn),
                         (escape, 0.25, 0.5, 1))
        record.update(third_hit_hp=0.25, next_enemy_turn_evasion=True)

        restored = self.restored()
        reactor = restored.get_unit(dao.unit_id)
        options = restored.reaction_snapshot_for(reactor)['actions']
        start_wall, start_cpu = perf_counter(), process_time()
        choice = ai.choose_chain_reaction(restored, reactor, options, 'standard')
        sample = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        record['standard_choice'] = choice
        atomic_json(Path('outcome.json'), record)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    verified_components=['evasion'], seed=self.audit_spec['seed'],
                    selection='真实敌方致命普攻，标准AI自由选择被动连锁', samples_wall_cpu_ms=[sample],
                    candidates=len(options), choice=choice))
        self.assertIsNotNone(choice)
        record['standard_result'] = dodge(restored, choice, escape, 1.5, 1)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(record['manual_result'], record['standard_result'])

    def swordsman_bond_pierce_choice(self):
        battle, dao, (near, far, edge, _), recruits = self.pierce_board(sword_bond=True)
        code = 'chess_synergy_pierce'
        dao.current_mana = 0
        self.assertNotIn(code, dao.skill_map())
        dao.add_status(EquipmentStatus('锈剑', '攻+1', '剑士普攻伤害+1'))
        self.assertEqual(dao.stat('attack'), 5)
        self.assertNotIn(code, dao.skill_map())
        catalog = {dao.hero_code: dict(role=dao.role, race=dao.race, attribute=dao.attribute)}
        pieces = [SimpleNamespace(code=unit.hero_code) for unit in (dao, *recruits)]
        sword_tiers = [next(entry for entry in synergy_counts(pieces[:count], catalog)
                            if (entry['category'], entry['name']) == ('role', '剑士')) for count in (2, 3)]
        self.assertEqual([entry['tier'] for entry in sword_tiers], [0, 1])
        bond = SynergyField({1: [sword_tiers[1]]})
        battle.add_field_effect(bond)
        bond.apply_initial(battle)
        self.assertIn(code, dao.skill_map())
        self.assertNotIn(code, edge.skill_map())
        control = self.pierce(dao, (2, 5), (3, 5), code=code)
        enemy_ids = [near.unit_id, far.unit_id]

        def play(board, action):
            source, enemy = board.get_unit(dao.unit_id), board.get_unit(edge.unit_id)
            free, paid = source.get_skill(code), source.get_skill('pierce')
            self.assertEqual((free.mana_cost, paid.mana_cost), (0, 1.5))
            self.use(board, action)
            self.assertTrue(all(uid not in board.units for uid in enemy_ids))
            self.assertEqual((source.current_mana, free.uses_this_turn, paid.uses_this_turn), (0, 1, 0))
            free_edge = self.pierce(source, (0, 5), code=code)
            paid_edge = self.pierce(source, (0, 5))
            for blocked in (free_edge, paid_edge):
                with self.assertRaises(core.ActionError):
                    board.perform_action(blocked)
            self.assertEqual(enemy.current_hp, 8)
            source.gain_mana(1.5)
            self.use(board, paid_edge)
            self.assertEqual((enemy.current_hp, source.current_mana, paid.uses_this_turn), (7.5, 0, 1))
            self.advance(board, source)
            before = (enemy.current_hp, source.current_mana)
            self.use(board, free_edge)
            self.assertEqual((enemy.current_hp, source.current_mana), (before[0] - 0.5, before[1]))
            self.assertEqual((free.uses_this_turn, free.uses_this_battle), (1, 2))
            return dict(destroyed=enemy_ids, first_free_mana=0, paid_mana=1.5, paid_damage=0.5,
                        refreshed_free_damage=0.5, equipment_alone_gives_free_pierce=False)

        self.compare(battle, dao, '锈剑已装备且三名真剑士激活羁绊，零魔可免费穿刺终结两敌', control, play)
