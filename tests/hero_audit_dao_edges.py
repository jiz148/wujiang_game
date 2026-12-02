"""R162's boundary evasion and sword reach as actually played."""

import gzip
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class DaoEdges(GreatGodChoices):
    def evasion_on_board_edge(self):
        dao, attacker = create_hero('excel_r162', 1), create_hero('bard', 2)
        battle = self.make_board([(dao, 0, 5), (attacker, 1, 5)], (attacker, dao))
        dao.current_mana, dao.current_hp = 0.5, 0.5
        attacker.base_stats.attack = 10
        battle.blocked_cells.update({(0, 4), (1, 4), (1, 6)})
        battle.perform_action(dict(type='attack', unit_id=attacker.unit_id, target_unit_id=dao.unit_id))
        self.assertEqual(battle.pending_chain.current_unit_id(), dao.unit_id)
        action = dict(type='chain_react', unit_id=dao.unit_id, action_code='evasion')
        with self.assertRaises(core.ActionError):
            battle.perform_action(action | dict(x=-1, y=5))
        battle.perform_action(action | dict(x=0, y=6))
        self.settle(battle)
        self.assertEqual((dao.position, dao.current_hp, dao.current_mana), (core.Position(0, 6), 0.5, 0))

    def sword_chooses_a_target_two_cells_away(self):
        dao = create_hero('excel_r162', 1)
        near, far = create_hero('bard', 2), create_hero('bard', 2)
        battle = self.make_board([(dao, 4, 5), (near, 6, 5), (far, 7, 5)], (dao, near, far))
        filler = next(unit for unit in battle.all_units() if unit.hero_code == 'elite_soldier')
        battle.remove_unit(filler)
        battle.perform_action(dict(type='skill', unit_id=dao.unit_id, skill_code='dao_sword_summon', x=5, y=5))
        self.settle(battle)
        sword, = (unit for unit in battle.player_units(1) if unit.hero_code == 'dao_sword')
        self.advance(battle, dao)
        far.current_hp = 0.5
        dao.current_mana = 0
        self.assertEqual((sword.base_stats.attack_range, sword.targeting_range()), (2, 2))
        self.assertEqual(tuple(battle.distance_between_units(sword, unit) for unit in (near, far)), (1, 2))
        self.save_board(battle, dao, '同一直线一格处有敌人，两格处有可直接击破的敌人，可比较普攻受体及人剑互斥')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        control = dict(type='attack', unit_id=sword.unit_id, target_unit_id=far.unit_id)

        def play(board, action):
            other = board.get_unit(near.unit_id)
            other_health = other.current_hp
            self.assertEqual((action['type'], action['unit_id'], action['target_unit_id']),
                             ('attack', sword.unit_id, far.unit_id))
            board.perform_action(action)
            self.settle(board)
            self.assertNotIn(far.unit_id, board.units)
            self.assertEqual(other.current_hp, other_health)
            self.assertFalse(board.get_unit(dao.unit_id).turn_ready)
            return dict(far_destroyed=True, near_health=other.current_hp, summoner_ready=False)

        manual = play(battle, control)
        automatic = CatChoiceAudit.restore(raw)
        start_wall, start_cpu = perf_counter(), process_time()
        choice, _ = ai.choose_turn_bundle_action(automatic, list(automatic.current_turn_bundle_units()), 'standard')
        timing = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        automatic_result = play(automatic, choice)
        atomic_json(Path('outcome.json'), dict(manual=control, manual_result=manual, standard_choice=choice,
                    standard_result=automatic_result, sword_base_range=sword.base_stats.attack_range))
        self.assertEqual(automatic_result, manual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30,
                    verified_components=['dao_sword'], seed=self.audit_spec['seed'],
                    selection=choice, samples_wall_cpu_ms=[timing]))
