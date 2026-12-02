"""R158 地狱之斩的三十单位对照与声明射线回归。"""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MagicWarriorSlashAudit(GreatGodChoices):
    @staticmethod
    def slash(actor, cells):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='hell_slash',
                    cells=[cell.to_dict() for cell in cells])

    def slash_tenth_cell_and_battle_limit(self):
        warrior = create_hero('excel_r158', 1)
        ally = create_hero('elite_soldier', 1)
        shielded, mid, high_defense, limit, beyond, off_ray = (
            create_hero('elite_soldier', 2) for _ in range(6)
        )
        pieces = [(warrior, 2, 5), (ally, 5, 5), (shielded, 6, 5), (mid, 7, 5),
                  (high_defense, 9, 5), (limit, 12, 5), (beyond, 13, 5), (off_ray, 12, 6)]
        battle = self.make_board(pieces, (warrior, high_defense))
        for unit in (ally, shielded, mid, high_defense, limit, beyond, off_ray):
            unit.max_health = unit.current_hp = 20
            unit.base_stats.defense = 5
        shielded.shields = 2
        mid.current_hp = limit.current_hp = 0.5
        mid.base_stats.defense = limit.base_stats.defense = 4
        battle.perform_action(dict(type='skill', unit_id=warrior.unit_id, skill_code='martial_god_seal'))
        self.settle(battle)
        self.assertEqual(warrior.stat('attack'), 5)

        skill = warrior.get_skill('hell_slash')
        ray = [core.Position(x, 5) for x in range(3, 13)]
        patterns = skill.patterns(battle, warrior)
        self.assertEqual(len(patterns), 8)
        self.assertIn(ray, patterns)
        self.assertIn([core.Position(1, 5), core.Position(0, 5)], patterns)
        self.assertIn([core.Position(2 + step, 5 + step) for step in range(1, 11)], patterns)
        for bad_cells in (ray[:-1], ray + [core.Position(13, 5)], ray[:2] + ray[3:]):
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.slash(warrior, bad_cells))
        self.assertEqual((skill.uses_this_battle, skill.cooldown_remaining), (0, 0))
        control = self.slash(warrior, ray)

        def play(board, action):
            actor = board.get_unit(warrior.unit_id)
            actor_skill = actor.get_skill('hell_slash')
            before_mana = actor.current_mana
            board.perform_action(action)
            self.settle(board)
            self.assertEqual(actor.position, core.Position(2, 5))
            self.assertEqual(actor.current_mana, before_mana)
            self.assertEqual((actor_skill.uses_this_battle, actor_skill.cooldown_remaining), (1, 0))
            self.assertNotIn(mid.unit_id, board.units)
            self.assertNotIn(limit.unit_id, board.units)
            for target in (ally, high_defense):
                self.assertEqual(board.get_unit(target.unit_id).current_hp, 19.5)
            for target in (shielded, beyond, off_ray):
                self.assertEqual(board.get_unit(target.unit_id).current_hp, 20)
            self.assertEqual(board.get_unit(shielded.unit_id).total_shields(), 1)
            with self.assertRaisesRegex(core.ActionError, '本场战斗使用次数已满'):
                board.perform_action(control)
            self.advance(board, actor)
            self.assertEqual((actor_skill.uses_this_battle, actor_skill.cooldown_remaining), (1, 0))
            with self.assertRaisesRegex(core.ActionError, '本场战斗使用次数已满'):
                board.perform_action(control)
            return dict(ray=action['cells'], attack=5, casualties=[mid.unit_id, limit.unit_id],
                        ally_hp=19.5, high_defense_hp=19.5, shield_hp=20, shield_layers=1,
                        cell_11_hp=20, off_line_hp=20, battle_uses=1, cooldown=0,
                        caster_position=actor.position.to_dict())

        self.compare(battle, warrior, '武神印后十格内双击破，盾耗一层，有少量友伤；第十一格与射线旁各有敌军',
                     control, play)

    def slash_declared_line_and_ai_conserves(self):
        warrior = create_hero('excel_r158', 1)
        ally = create_hero('elite_soldier', 1)
        leaves, enters = (create_hero('excel_r156', 2) for _ in range(2))
        stays = create_hero('elite_soldier', 2)
        battle = self.make_board([(warrior, 4, 5), (ally, 7, 5), (leaves, 8, 5),
                                 (enters, 10, 6), (stays, 12, 5)], (warrior, leaves, enters, stays))
        protected = {unit.unit_id for unit in (warrior, ally, leaves, enters, stays)}
        for unit in battle.all_units():
            if unit.unit_id not in protected:
                unit.base_stats.defense = 20
        for enemy in (leaves, enters, stays):
            enemy.max_health = enemy.current_hp = 20
            enemy.base_stats.defense = 5
        ally.max_health = ally.current_hp = 20
        ally.base_stats.defense = 2
        control = self.slash(warrior, [core.Position(x, 5) for x in range(5, 15)])
        self.save_board(battle, warrior, '射线内高守目标与友军，另一敌人可连锁移入；应保留一次性大招')
        battle.perform_action(control)
        window = battle.pending_chain
        self.assertIsNotNone(window)
        declared = set(window.queued_action.target_unit_ids)
        self.assertEqual(declared, {leaves.unit_id, stays.unit_id, ally.unit_id})
        destinations = {leaves.unit_id: core.Position(8, 4), enters.unit_id: core.Position(10, 5)}
        reacted = []
        while battle.pending_chain is not None:
            unit_id = battle.pending_chain.current_unit_id()
            if unit_id in destinations and unit_id not in reacted:
                battle.perform_action(dict(type='chain_react', unit_id=unit_id,
                                           action_code='hisoka_reactive_move', **destinations[unit_id].to_dict()))
                reacted.append(unit_id)
            else:
                battle.perform_action({'type': 'chain_skip'})
        self.settle(battle)
        result = dict(declared=sorted(declared), reacted=reacted, exited_hp=leaves.current_hp,
                      entered_hp=enters.current_hp, stayed_hp=stays.current_hp, ally_hp=ally.current_hp,
                      exited_position=leaves.position.to_dict(), entered_position=enters.position.to_dict(),
                      manual_battle_uses=warrior.get_skill('hell_slash').uses_this_battle)
        record = dict(manual=control, manual_result=result)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(set(reacted), set(destinations))
        self.assertEqual((leaves.position, enters.position), (destinations[leaves.unit_id], destinations[enters.unit_id]))
        self.assertEqual((leaves.current_hp, enters.current_hp, stays.current_hp, ally.current_hp),
                         (20, 20, 19.875, 19))
        self.assertEqual(result['manual_battle_uses'], 1)

        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        actor = restored.get_unit(warrior.unit_id)
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        record['standard_choice'] = chosen
        atomic_json(Path('outcome.json'), record)
        self.assertNotEqual(chosen.get('skill_code'), 'hell_slash')
        restored.perform_action(chosen)
        self.settle(restored)
        uses = actor.get_skill('hell_slash').uses_this_battle
        record['standard_battle_uses'] = uses
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(uses, 0)
