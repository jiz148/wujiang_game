"""R188's locally covered and clipped line under formal chain settlement."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class JelaBlastEdges(MirrorCommonAudit):
    def knockback_keeps_the_old_ray_but_rechecks_the_real_local_weather(self):
        results = {}
        for aura_x in (8, 9):
            actor, aura, defender, witness = (create_hero(code, side) for code, side in (
                ('excel_r188', 1), ('excel_r036', 1), ('excel_r163', 2), ('elite_soldier', 2)))
            board = self.make_board([(actor, 4, 5), (aura, aura_x, 8), (defender, 5, 5), (witness, 9, 5)],
                                    (actor, defender, witness, aura))
            actor.current_mana, defender.current_mana = 0, 1
            defender.max_health = defender.current_hp = 4
            witness.max_health = witness.current_hp = 4
            witness.base_stats.defense = 3
            blast = actor.get_skill('vitality_blast')
            action = self.skill(actor, blast.code, cells=[dict(x=x, y=5) for x in range(5, 10)])
            self.assertFalse(any(getattr(field, 'global_weather', False) for field in board.field_effects))
            self.assertTrue(board.unit_in_weather('天空圣域', actor))
            board.perform_action(action)
            self.assertEqual(board.pending_chain.current_unit_id(), defender.unit_id)
            self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [defender.unit_id, witness.unit_id])
            actions = board.reaction_snapshot_for(defender)['actions']
            self.assertIn('knockback', {option['action_code'] for option in actions})
            repel = dict(type='chain_react', unit_id=defender.unit_id, action_code='knockback')
            self.play(board, repel)
            self.assertEqual((actor.position, actor.current_mana, defender.current_mana,
                              blast.cooldown_remaining, blast.uses_this_battle), (core.Position(3, 5), 0, 0, 2, 1))
            stays = aura_x == 8
            self.assertEqual(board.unit_in_weather('天空圣域', actor), stays)
            self.assertEqual((defender.current_hp, defender.total_shields(), witness.current_hp),
                             (4, 0, 3.5) if stays else (4, 1, 4))
            results['still_in' if stays else 'moved_out'] = dict(action=action, response=repel, witness_hp=witness.current_hp,
                    actor_destination=actor.position.to_dict(), cooldown=blast.cooldown_remaining)
            atomic_json(Path('outcome.json'), results)

    def clipped_blast_keeps_geometric_preview_and_deduplicates_a_hidden_wide_body(self):
        actor, wide = (create_hero(code, side) for code, side in (('excel_r188', 1), ('elite_soldier', 2)))
        wide.set_footprint_offsets([(0, 0), (1, 0)])
        board = self.make_board([(actor, 13, 5), (wide, 14, 5)], (actor, wide))
        wide.max_health = wide.current_hp = 4
        wide.base_stats.defense, wide.current_mana = 3, 0
        actor.current_mana = 0
        self.play(board, self.skill(actor, 'sky_sanctuary'))
        skill = actor.get_skill('vitality_blast')
        self.assertEqual(skill.preview(board, actor)['target_unit_ids'].count(wide.unit_id), 1)
        wide.add_status(InvincibleUntilActionStatus(), source=wide)
        geometry = [dict(x=x, y=5) for x in (14, 15)]
        preview = skill.preview(board, actor)
        self.assertNotIn(wide.unit_id, preview['target_unit_ids'])
        self.assertTrue(all(cell in preview['cells'] for cell in geometry))
        cast = self.skill(actor, skill.code, cells=geometry)
        queued = board.build_queued_action(cast)
        self.assertEqual(queued.target_unit_ids, [wide.unit_id])
        self.assertEqual(board.unit_hit_count_for_cells(wide, queued.target_cells), 2)
        self.play(board, cast)
        self.assertEqual((wide.current_hp, actor.current_mana, skill.cooldown_remaining), (3, 0, 2))
        atomic_json(Path('outcome.json'), dict(cells=geometry, hidden_body_hp=wide.current_hp,
                    declared_once=queued.target_unit_ids, edge_clipped=True, hidden_id_excluded=True))

    def a_wide_caster_can_select_an_outward_ray_but_cannot_cross_its_own_body(self):
        actor, east, north = (create_hero(code, side) for code, side in (
            ('excel_r188', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        actor.set_footprint_offsets([(0, 0), (1, 0)])
        board = self.make_board([(actor, 5, 5), (east, 9, 5), (north, 6, 3)], (actor, east, north))
        east.max_health = east.current_hp = 4
        east.base_stats.defense, east.current_mana = 3, 0
        self.play(board, self.skill(actor, 'sky_sanctuary'))
        skill = actor.get_skill('vitality_blast')
        body = set(board.unit_cells(actor))
        self.assertTrue(all(not body.intersection(pattern) for pattern in skill.patterns(board, actor)))
        internal = self.skill(actor, skill.code, cells=[dict(x=x, y=5) for x in range(6, 11)])
        external = self.skill(actor, skill.code, cells=[dict(x=x, y=5) for x in range(7, 12)])
        with self.assertRaises(core.ActionError):
            board.perform_action(internal)
        self.assertEqual(skill.uses_this_battle, 0)
        self.assertEqual(board.build_queued_action(external).target_unit_ids, [east.unit_id])
        self.play(board, external)
        self.assertEqual((east.current_hp, north.current_hp, skill.uses_this_battle), (3.5, north.max_health, 1))
        atomic_json(Path('outcome.json'), dict(rejected=internal, successful=external, life_after=east.current_hp))
