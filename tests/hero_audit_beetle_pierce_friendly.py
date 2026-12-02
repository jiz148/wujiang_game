"""R172 ordinary and Sword-bond Pierce share real friendly-fire settlement."""

from pathlib import Path
from types import SimpleNamespace

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class BeetlePierceFriendlyAudit(MirrorCommonAudit):
    def same_board_native_and_bond_pierce_hit_friendly_and_enemy(self):
        native, free = 'pierce', 'chess_synergy_pierce'
        actor, sponsor_a, sponsor_b = (create_hero(code, 1) for code in ('excel_r172', 'excel_r041', 'excel_r047'))
        friend, enemy, outside = (create_hero('elite_soldier', side) for side in (1, 2, 2))
        board = self.make_board([(actor, 5, 5), (friend, 6, 5), (enemy, 7, 5), (outside, 8, 5),
                                 (sponsor_a, 0, 0), (sponsor_b, 15, 0)], (actor, enemy))
        swordsmen = (actor, sponsor_a, sponsor_b)
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'race', 'attribute')}
                for unit in swordsmen}
        picks = [SimpleNamespace(code=unit.hero_code) for unit in swordsmen]
        bond = next(row for row in synergy_counts(picks, tags) if (row['category'], row['name']) == ('role', '剑士'))
        self.assertEqual(bond['tier'], 1)
        self.assertNotIn(free, actor.skill_map())
        field = SynergyField({actor.player_id: [bond]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(free, actor.skill_map())
        self.assertIsNot(actor.get_skill(native), actor.get_skill(free))
        actor.current_mana = 1.5
        for unit in (friend, enemy):
            unit.base_stats.defense = 3
            unit.current_hp = unit.max_health = 4
        expected_damage = board.damage_rule.calculate_damage(actor.stat('attack'), friend.stat('defense'))
        self.assertGreater(expected_damage, 0)
        self.assertEqual(friend.stat('defense'), enemy.stat('defense'))
        self.save_board(board, actor, '本人和两名剑士实开羁绊。同一两格穿刺包含一名友军、一名敌军，下一格敌人区外。')

        cells = [dict(x=x, y=5) for x in (6, 7)]
        result = {}
        for code, remaining, usage in ((native, 0, (1, 0)), (free, 1.5, (0, 1))):
            world = self.restore()
            source, ally, foe, witness = (world.get_unit(unit.unit_id) for unit in (actor, friend, enemy, outside))
            action = self.skill(source, code, cells=cells)
            queued = world.build_queued_action(action)
            self.assertCountEqual([cell.to_dict() for cell in queued.target_cells], cells)
            self.assertCountEqual(queued.target_unit_ids, [ally.unit_id, foe.unit_id])
            self.assertEqual(source.current_mana, 1.5)
            outside_hp = witness.current_hp
            self.play(world, action)
            hp = ally.current_hp, foe.current_hp, witness.current_hp
            counts = source.get_skill(native).uses_this_turn, source.get_skill(free).uses_this_turn
            result[code] = dict(action=action, targets=queued.target_unit_ids, hp=hp, mana=source.current_mana,
                                uses=counts)
            atomic_json(Path('outcome.json'), dict(expected_damage=expected_damage, results=result))
            self.assertEqual(hp, (4 - expected_damage, 4 - expected_damage, outside_hp))
            self.assertEqual((source.current_mana, counts), (remaining, usage))
        self.assertEqual(result[native]['hp'], result[free]['hp'])
