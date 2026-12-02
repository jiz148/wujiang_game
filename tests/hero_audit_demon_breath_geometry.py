"""R187 native Dragon Breath edge geometry, stealth, and rider scope."""

from pathlib import Path

from hero_audit_demon_leader_common import DemonLeaderCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class DemonBreathGeometryAudit(DemonLeaderCommonAudit):
    def breath_clips_at_edge_and_hides_enemy_identity(self):
        actor, open_target, hidden, interior = (create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 1, 5), (open_target, 0, 5), (hidden, 0, 6), (interior, 2, 5)],
                                (actor, open_target, hidden, interior))
        actor.current_mana, open_target.current_hp, hidden.current_hp, interior.current_hp = 4, 1, 2, 2
        open_target.base_stats.defense, hidden.base_stats.defense, interior.base_stats.defense = 2, 3, 3
        hidden.add_status(InvincibleUntilActionStatus(), source=hidden)
        self.assertTrue(hidden.is_stealthed())
        breath = actor.get_skill('dragon_breath')
        clipped = [core.Position(0, y).to_dict() for y in (5, 6)]
        preview = breath.preview(board, actor)
        self.assertIn(open_target.unit_id, preview['target_unit_ids'])
        self.assertNotIn(hidden.unit_id, preview['target_unit_ids'])
        self.assertTrue(all(cell in preview['cells'] for cell in clipped))
        full = [dict(x=x, y=y) for x in (2, 3) for y in (5, 6)]
        distant = [dict(x=x, y=y) for x in (10, 11) for y in (5, 6)]
        for invalid in (distant, full[:-1]):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(actor, breath.code, cells=invalid))
        self.assertEqual(actor.current_mana, 4)
        complete = self.skill(actor, breath.code, cells=full)
        self.assertEqual(board.build_queued_action(complete).target_unit_ids, [interior.unit_id])
        self.play(board, complete)
        self.assertEqual((actor.current_mana, interior.current_hp), (2, 1.5))
        actual = self.skill(actor, breath.code, cells=clipped)
        declared = board.build_queued_action(actual)
        self.assertCountEqual(declared.target_cells, [core.Position(0, 5), core.Position(0, 6)])
        self.assertCountEqual(declared.target_unit_ids, [open_target.unit_id, hidden.unit_id])
        self.play(board, actual)
        self.assertNotIn(open_target.unit_id, board.units)
        self.assertEqual((actor.current_mana, hidden.current_hp, hidden.is_stealthed()), (0, 1.5, True))
        atomic_json(Path('outcome.json'), dict(full=complete, clipped=actual, hidden_id_not_in_preview=True,
                    killed=open_target.unit_id, concealed_life=hidden.current_hp, illegal_declarations=[distant, full[:-1]]))

    def a_real_dragon_breath_excludes_the_casting_riders_mount(self):
        actor, carrier, enemy = (create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('bard', 1), ('elite_soldier', 2)))
        carrier.is_mount = True
        carrier.set_footprint_offsets([(0, 0), (1, 0)])
        board = self.make_board([(actor, 4, 5), (carrier, 5, 5), (enemy, 6, 6)], (actor, enemy, carrier))
        actor.position = core.Position(5, 5)
        board.set_mounted_state(actor, carrier)
        self.assertIs(board.effect_recipient(actor), carrier)
        actor.current_mana, enemy.current_hp, enemy.base_stats.defense = 2, 1, 2
        carrier_hp = carrier.current_hp
        cells = [dict(x=6, y=y) for y in (5, 6)]
        self.assertIn(core.Position(6, 5), board.unit_cells(carrier))
        skill = actor.get_skill('dragon_breath')
        area = next(p for p in skill.patterns(board, actor) if {core.Position(6, 5), enemy.position} <= set(p))
        cast = self.skill(actor, skill.code, cells=[cell.to_dict() for cell in area])
        self.assertTrue(cells[0] in cast['cells'] and cells[1] in cast['cells'])
        queued = board.build_queued_action(cast)
        self.assertEqual(queued.target_unit_ids, [enemy.unit_id])
        self.play(board, cast)
        self.assertEqual((actor.current_mana, carrier.current_hp, board.mounted_unit_for(actor)), (0, carrier_hp, carrier))
        self.assertNotIn(enemy.unit_id, board.units)
        atomic_json(Path('outcome.json'), dict(action=cast, declared_targets=queued.target_unit_ids,
                    carrier=carrier.unit_id, mounted_hp=carrier.current_hp, carrier_tile_excluded=True))

    def standard_saves_dragon_breath_facing_only_magic_immunity(self):
        actor, target = (create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (target, 6, 5)], (actor, target))
        actor.current_mana = 3
        self.play(board, self.skill(actor, 'pandemonium'))
        self.play(board, self.skill(actor, 'harden'))
        actor.cannot_move = actor.cannot_attack = True
        target.magic_immunity, target.current_mana = True, 0
        self.assertEqual((actor.current_mana, target.current_hp), (2, target.max_health))
        cast = self.breath_cast(board, actor, target)
        self.save_board(board, actor, '同盘天气与变硬均已施放。原地唯一可及受体魔免，首领仍有2魔可用龙息。')
        self.play(board, cast)
        self.assertEqual((actor.current_mana, target.current_hp), (0, target.max_health))
        signed = self.restore()
        owner = signed.get_unit(actor.unit_id)
        chosen = self.standard(signed)
        atomic_json(Path('outcome.json'), dict(manual=cast, standard_choice=chosen, untouched_hp=target.current_hp))
        self.assertIsNotNone(chosen)
        self.assertNotEqual(chosen.get('skill_code'), 'dragon_breath')
        self.play(signed, chosen)
        self.assertEqual((owner.current_mana, signed.get_unit(target.unit_id).current_hp), (2, target.max_health))
        manual_haste = self.restore()
        runner = manual_haste.get_unit(actor.unit_id)
        self.play(manual_haste, self.skill(runner, 'shensu'))
        self.assertEqual((runner.current_mana, runner.has_status('神速'), runner.cannot_move), (1, True, True))
        with self.assertRaises(core.ActionError):
            manual_haste.perform_action(self.move(runner, core.Position(4, 5)))
        self.play(manual_haste, dict(type='end_turn'))
        self.assertFalse(runner.has_status('神速'))
