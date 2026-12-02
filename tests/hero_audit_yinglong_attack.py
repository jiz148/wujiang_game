"""R161 双向普攻与攻击吸魔的正式结算。"""

import gzip
import time
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class YinglongAttackAudit(GreatGodChoices):
    @staticmethod
    def attack(actor, *markers):
        return dict(type='attack', unit_id=actor.unit_id,
                    cells=[core.Position(x, y).to_dict() for x, y in markers])

    def apply(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def twin_shot_standard_drains_both_lines(self):
        dragon = create_hero('excel_r161', 1)
        east, south, beyond = (create_hero('elite_soldier', 2) for _ in range(3))
        east.set_footprint_offsets([(0, 0), (1, 0)])
        battle = self.make_board([(dragon, 4, 5), (east, 8, 5), (south, 5, 9), (beyond, 10, 5)],
                                 (dragon, east))
        dragon.current_mana = 0
        for target in (east, south, beyond):
            target.max_health = target.current_hp = 20
            target.base_stats.defense = 3
        east.current_mana, south.current_mana, beyond.current_mana = 1.75, 0.25, 2
        south.magic_immunity = True
        self.apply(battle, dict(type='move', unit_id=dragon.unit_id, x=5, y=5))
        self.assertEqual(dragon.targeting_range(), 4)
        self.assertTrue(dragon.moved_this_turn)
        self.assertFalse(dragon.get_skill('remote_dragon_breath').can_use(battle, dragon)[0])
        self.assertFalse(dragon.get_skill('yinglong_rage').can_use(battle, dragon)[0])
        for invalid in (((6, 5),), ((6, 5), (6, 5)), ((9, 5), (5, 6))):
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.attack(dragon, *invalid))
        self.assertEqual(dragon.attacks_used, 0)
        control = self.attack(dragon, (6, 5), (5, 6))
        self.save_board(battle, dragon, '一次双向普攻可打到两条射线末端，东线受体占两格，南线魔免且少于1魔')

        def play(board, action, *, record_time=False):
            actor, first, other, missed = (board.get_unit(unit.unit_id) for unit in (dragon, east, south, beyond))
            queued = board.build_queued_action(action)
            expected_cells = {core.Position(n, 5) for n in range(6, 10)} | {core.Position(5, n) for n in range(6, 10)}
            self.assertEqual(set(queued.target_cells), expected_cells)
            self.assertEqual(set(queued.target_unit_ids), {first.unit_id, other.unit_id})
            self.assertEqual(set(board.unit_cells(first)), {core.Position(8, 5), core.Position(9, 5)})
            wall, cpu = time.perf_counter(), time.process_time()
            self.apply(board, action)
            sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
            self.assertEqual((first.current_hp, other.current_hp, missed.current_hp), (19, 19.5, 20))
            self.assertEqual((first.current_mana, other.current_mana, missed.current_mana), (0.75, 0, 2))
            self.assertEqual((actor.current_mana, actor.attacks_used), (1.25, 1))
            self.assertTrue(other.magic_immunity)
            with self.assertRaises(core.ActionError):
                board.perform_action(action)
            if record_time:
                atomic_json(Path('trigger.json'), dict(
                    requested_units=30, actual_units=len(board.all_units()), seed=self.audit_spec['seed'],
                    selection='一项正式双向普攻结算，每个实际受伤敌军分别吸取现有魔力',
                    verified_components=['YinglongTwinShot', 'AttackManaDrainTrait'],
                    action=action, recipients=queued.target_unit_ids, samples_wall_cpu_ms=[sample],
                    drained=[1.0, 0.25], caster_mana=actor.current_mana,
                ))
            return dict(cells=sorted((cell.x, cell.y) for cell in expected_cells),
                        targets=sorted(queued.target_unit_ids), hp=[first.current_hp, other.current_hp, missed.current_hp],
                        mana=[first.current_mana, other.current_mana, missed.current_mana],
                        caster_mana=actor.current_mana, attacks_used=actor.attacks_used)

        manual = play(battle, control, record_time=True)
        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        record = dict(manual=control, manual_result=manual, standard_choice=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((chosen.get('type'), chosen.get('unit_id')), ('attack', dragon.unit_id))
        result = play(restored, chosen)
        record['standard_result'] = result
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(result, manual)

    def twin_shot_shield_empty_mana_and_friendly(self):
        dragon = create_hero('excel_r161', 1)
        ally = create_hero('elite_soldier', 1)
        shield, rich, empty, immune, off_line = (create_hero('elite_soldier', 2) for _ in range(5))
        battle = core.Battle(width=12, height=12)
        pieces = [(dragon, 5, 5), (ally, 6, 5), (shield, 7, 5), (rich, 8, 5),
                  (empty, 9, 5), (immune, 5, 7), (off_line, 7, 6)]
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit, _, _ in pieces])
        battle.start_battle()
        for unit in (ally, shield, rich, empty, immune, off_line):
            unit.max_health = unit.current_hp = 20
            unit.base_stats.defense = 2
            unit.current_mana = 1.5
        shield.shields = 1
        immune.physical_immunity = True
        empty.current_mana = 0
        dragon.current_mana = 2.75
        act = self.attack(dragon, (6, 5), (5, 6))
        queued = battle.build_queued_action(act)
        self.apply(battle, act)
        record = dict(action=act, declared=queued.target_unit_ids, branches={
            label: dict(hp=unit.current_hp, mana=unit.current_mana, shields=unit.total_shields())
            for label, unit in [('ally', ally), ('shield', shield), ('rich', rich),
                                ('empty', empty), ('physical_immune', immune), ('off_line', off_line)]},
            caster_mana=dragon.current_mana, attacks_used=dragon.attacks_used)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((shield.current_hp, shield.current_mana, shield.total_shields()), (20, 1.5, 0))
        self.assertEqual((rich.current_hp, rich.current_mana), (19, 0.5))
        self.assertEqual((empty.current_hp, empty.current_mana), (19, 0))
        self.assertEqual((immune.current_hp, immune.current_mana), (20, 1.5))
        self.assertEqual((off_line.current_hp, off_line.current_mana), (20, 1.5))
        self.assertEqual((dragon.current_mana, dragon.attacks_used), (3, 1))
        self.assertIn(ally.unit_id, queued.target_unit_ids)
        self.assertEqual((ally.current_hp, ally.current_mana), (19, 1.5))

    def twin_shot_original_line_after_reactions(self):
        dragon = create_hero('excel_r161', 1)
        leaves, enters = (create_hero('excel_r156', 2) for _ in range(2))
        stays = create_hero('elite_soldier', 2)
        battle = core.Battle(width=12, height=12)
        for unit, x, y in [(dragon, 5, 5), (leaves, 7, 5), (enters, 8, 6), (stays, 5, 8)]:
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit in (dragon, leaves, enters, stays)])
        battle.start_battle()
        dragon.current_mana = 0
        for enemy in (leaves, enters, stays):
            enemy.max_health = enemy.current_hp = 20
            enemy.base_stats.defense = 2
            enemy.current_mana = 1.5
        act = self.attack(dragon, (6, 5), (5, 6))
        battle.perform_action(act)
        first_window = battle.pending_chain
        self.assertIsNotNone(first_window)
        declared = set(first_window.queued_action.target_unit_ids)
        self.assertEqual(declared, {leaves.unit_id, stays.unit_id})
        destinations = {leaves.unit_id: core.Position(7, 4), enters.unit_id: core.Position(8, 5)}
        reacted = []
        while battle.pending_chain is not None:
            unit_id = battle.pending_chain.current_unit_id()
            if unit_id in destinations and unit_id not in reacted:
                battle.perform_action(dict(type='chain_react', unit_id=unit_id, action_code='hisoka_reactive_move',
                                           **destinations[unit_id].to_dict()))
                reacted.append(unit_id)
            else:
                battle.perform_action({'type': 'chain_skip'})
        self.settle(battle)
        record = dict(action=act, declared=sorted(declared), reacted=reacted,
                      exited=[leaves.current_hp, leaves.current_mana], entered=[enters.current_hp, enters.current_mana],
                      stayed=[stays.current_hp, stays.current_mana], caster_mana=dragon.current_mana,
                      attacks_used=dragon.attacks_used)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(set(reacted), set(destinations))
        self.assertEqual((leaves.position, enters.position), (destinations[leaves.unit_id], destinations[enters.unit_id]))
        self.assertEqual(record['exited'], [20, 1.5])
        self.assertEqual(record['stayed'], [19, 0.5])
        self.assertEqual(record['entered'], [19, 0.5])
        self.assertEqual((dragon.current_mana, dragon.attacks_used), (2, 1))

    def twin_shot_standard_avoids_equal_friend_damage(self):
        dragon, ally, foe = (create_hero(code, side) for code, side in (
            ('excel_r161', 1), ('elite_soldier', 1), ('elite_soldier', 2)))
        battle = self.make_board([(dragon, 4, 5), (ally, 5, 8), (foe, 8, 5)], (dragon, foe, ally))
        dragon.current_mana = 0
        foe.current_mana = 1
        ally.current_hp = foe.current_hp = 0.125
        self.apply(battle, dict(type='move', unit_id=dragon.unit_id, x=5, y=5))
        self.save_board(battle, dragon, '可用东线同杀一个敌人，第二位可选空线或波及友军的南线')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        unsafe = self.attack(dragon, (6, 5), (5, 6))
        self.apply(battle, unsafe)
        self.assertNotIn(ally.unit_id, battle.units)
        self.assertNotIn(foe.unit_id, battle.units)
        control = CatChoiceAudit.restore(raw)
        self.apply(control, self.attack(dragon, (6, 5), (5, 4)))
        self.assertIn(ally.unit_id, control.units)
        self.assertNotIn(foe.unit_id, control.units)
        standard = CatChoiceAudit.restore(raw)
        selected, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        outcome = dict(unsafe=unsafe, standard=selected)
        atomic_json(Path('outcome.json'), outcome)
        self.assertEqual(selected['type'], 'attack')
        self.assertEqual(set(standard.build_queued_action(selected).target_unit_ids), {foe.unit_id})
        self.apply(standard, selected)
        self.assertIn(ally.unit_id, standard.units)
        self.assertNotIn(foe.unit_id, standard.units)
