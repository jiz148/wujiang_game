"""R203 explicit caster and frozen Roar geometry on real resolution paths."""

from pathlib import Path

from hero_audit_hammer_dragon_native_edges import HammerDragonNativeEdges
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class HammerDragonRoarSourceEdges(HammerDragonNativeEdges):
    def roar_also_buffs_a_dragon_summoned_by_the_enemy_side(self):
        actor, mage, sealer = (create_hero(code, side) for code, side in (
            ('excel_r203', 1), ('excel_r205', 2), ('excel_r231', 1)))
        board = self.fixture([(actor, Position(6, 6)), (mage, Position(8, 4)), (sealer, Position(7, 2))],
                             (mage, sealer, actor), reserved=1)
        summon = mage.get_skill('dragon_plush')
        placement = Position(7, 4)
        self.assertIn(placement, summon.legal_cells(board, mage))
        blocked = {(cell.x, cell.y) for cell in summon.legal_cells(board, mage) if cell != placement}
        board.blocked_cells.update(blocked)
        self.cast_die_one(board, self.skill(mage, summon.code))
        board.blocked_cells.difference_update(blocked)
        child, = [unit for unit in board.units.values() if unit.is_summon and unit.summoner_id == mage.unit_id]
        self.assertEqual((child.player_id, child.position, len(board.all_units())), (2, placement, 30))
        child.current_hp = child.max_health = 10
        self.advance(board, sealer)
        self.play(board, self.skill(sealer, 'crimson_red_finger', cells=[dict(x=7, y=y) for y in (3, 4, 5)]))
        self.assertTrue(child.innate_traits_suppressed())
        self.advance(board, actor)
        base = (child.stat('defense'), child.stat('speed'))
        roar = self.skill(actor, 'hammer_dragon_roar')
        self.assertIn(child.unit_id, board.build_queued_action(roar).target_unit_ids)
        self.play(board, roar)
        after = (child.stat('defense'), child.stat('speed'))
        atomic_json(Path('outcome.json'), dict(summoner=mage.unit_id, summon=child.unit_id, side=2,
                                             original_cell=placement.to_dict(), final_cell=child.position.to_dict(), original_stats=base,
                                             final_stats=after, messages=board.logs[-20:]))
        self.assertEqual(child.position, placement)
        self.assertEqual(after, tuple(stat + 2 for stat in base))

    def roar_includes_its_caster_after_a_real_race_rewrite(self):
        actor, ancient, rewrites, witness = (create_hero(code, side) for code, side in (
            ('excel_r203', 1), ('excel_r154', 1), ('excel_r380', 2), ('bard', 2)))
        board = self.fixture([(actor, Position(6, 5)), (ancient, Position(4, 5)),
                              (rewrites, Position(7, 5)), (witness, Position(9, 7))],
                             (rewrites, actor, ancient, witness))
        self.assertEqual(actor.race, '古龙')
        self.play(board, self.skill(rewrites, 'moon_dark_side', target_unit_id=actor.unit_id,
                                    option_code='人类'))
        self.assertEqual(actor.race, '人类')
        self.advance(board, actor)
        source_before, other_before = actor.stat('defense'), ancient.stat('defense')
        cast = self.skill(actor, 'hammer_dragon_roar')
        queued = board.build_queued_action(cast)
        self.play(board, cast)
        atomic_json(Path('outcome.json'), dict(current_race=actor.race, declared=queued.target_unit_ids,
                                             self_defence=actor.stat('defense'),
                                             native_ancient_defence=ancient.stat('defense')))
        self.assertCountEqual(queued.target_unit_ids, [actor.unit_id, ancient.unit_id])
        self.assertEqual((actor.stat('defense'), ancient.stat('defense')), (source_before + 2, other_before + 2))

    def roar_keeps_its_declared_zone_when_a_real_enemy_reaction_displaces_the_caster(self):
        actor, reactor, old_edge, new_edge, late, leaver = (create_hero(code, side) for code, side in (
            ('excel_r203', 1), ('excel_r231', 2), ('excel_r204', 1),
            ('excel_r204', 1), ('excel_r204', 1), ('excel_r204', 1)))
        origin, pushed = Position(6, 6), Position(5, 6)
        board = self.fixture([(actor, origin), (reactor, Position(7, 6)), (old_edge, Position(8, 8)),
                              (new_edge, Position(3, 4)), (late, Position(9, 4)), (leaver, Position(4, 7))],
                             (actor, reactor, old_edge, new_edge, late, leaver))
        reactor.current_mana = 1
        spell = self.skill(actor, 'hammer_dragon_roar')
        board.perform_action(spell)
        pending = board.pending_chain
        self.assertIsNotNone(pending)
        self.assertEqual(pending.current_unit_id(), reactor.unit_id)
        self.assertIn('knockback', {option.action_code for option in pending.options_by_unit[reactor.unit_id]})
        self.assertCountEqual(pending.queued_action.target_unit_ids,
                              [actor.unit_id, reactor.unit_id, old_edge.unit_id, leaver.unit_id])
        self.assertEqual(len(pending.queued_action.target_cells), 25)
        landing = Position(8, 4)
        self.assertIn(landing, pending.queued_action.target_cells)
        controlled = board.move_unit(late, landing, via_skill=True, forced=True, max_distance=1)
        self.assertFalse(controlled.cancelled)
        self.assertEqual(late.position, landing)
        leaving = board.move_unit(leaver, Position(3, 7), via_skill=True, forced=True, max_distance=1)
        self.assertFalse(leaving.cancelled)
        self.assertIs(board.pending_chain, pending)
        self.play(board, dict(type='chain_react', unit_id=reactor.unit_id, action_code='knockback'))
        actual = dict(caster=actor.position.to_dict(), paid=1 - reactor.current_mana,
                      old_edge=old_edge.has_status('锤星龙吼'),
                      shifted_edge=new_edge.has_status('锤星龙吼'), late=late.has_status('锤星龙吼'),
                      leaver=leaver.has_status('锤星龙吼'))
        atomic_json(Path('outcome.json'), actual)
        self.assertEqual(actual, dict(caster=pushed.to_dict(), paid=1, old_edge=True,
                                      shifted_edge=False, late=False, leaver=False))
