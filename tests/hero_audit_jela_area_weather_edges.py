"""R188 field-stat immunity and original ray recipients during a live response."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.foundation import GuardianFinaleStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MovesLateEntrantAfterEscape(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('回避期间后入区的对照')
        self.evader_id, self.entrant_id = evader.unit_id, entrant.unit_id

    def on_unit_moved(self, battle, context):
        action = battle.resolving_action
        if (context.unit.unit_id == self.evader_id and 'evasion' in context.tags and action is not None
                and action.payload.get('source_payload', {}).get('skill_code') == 'vitality_blast'):
            entrant = battle.get_unit(self.entrant_id)
            battle.move_unit(entrant, core.Position(8, 5), via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, exact_distance=1)


class JelaAreaWeatherEdges(MirrorCommonAudit):
    def blast_excludes_a_real_late_entrant_after_its_original_victim_evades(self):
        actor, evader, entrant, original = (create_hero(code, side) for code, side in (
            ('excel_r188', 1), ('excel_r164', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 4, 5), (evader, 6, 5), (entrant, 8, 6), (original, 9, 5)],
                                (actor, evader, original, entrant))
        evader.traits.append(MovesLateEntrantAfterEscape(evader, entrant).bind(evader))
        actor.current_mana, evader.current_mana, entrant.current_mana, original.current_mana = 0, 0.5, 0, 0
        for unit in (evader, entrant, original):
            unit.max_health = unit.current_hp = 4
            unit.base_stats.defense = 3
        self.play(board, self.skill(actor, 'sky_sanctuary'))
        cast = self.skill(actor, 'vitality_blast', cells=[dict(x=x, y=5) for x in range(5, 10)])
        board.perform_action(cast)
        chain = board.pending_chain
        self.assertEqual(chain.current_unit_id(), evader.unit_id)
        self.assertCountEqual(chain.queued_action.target_unit_ids, [evader.unit_id, original.unit_id])
        self.assertIn('evasion', {item['action_code'] for item in board.reaction_snapshot_for(evader)['actions']})
        evade = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=6, y=4)
        self.play(board, evade)
        self.assertEqual((evader.position, evader.current_mana, entrant.position),
                         (core.Position(6, 4), 0, core.Position(8, 5)))
        self.assertEqual((evader.current_hp, original.current_hp, entrant.current_hp), (4, 3.5, 4))
        atomic_json(Path('outcome.json'), dict(action=cast, reaction=evade,
                    former_target_hp=evader.current_hp, original_target_hp=original.current_hp,
                    late_entrant_hp=entrant.current_hp, entered=entrant.position.to_dict()))

    def sanctuary_does_not_raise_a_direct_effect_immune_angels_mana_cap(self):
        actor, immune, ordinary = (create_hero('excel_r188', side) for side in (1, 2, 2))
        board = self.make_board([(actor, 4, 5), (immune, 7, 5), (ordinary, 10, 5)], (actor, immune, ordinary))
        immune.add_status(GuardianFinaleStatus(), source=immune)
        ordinary.magic_immunity = True
        immune.max_health = ordinary.max_health = 2
        immune.current_hp = ordinary.current_hp = 1
        immune.current_mana = ordinary.current_mana = 0
        self.assertTrue(immune.direct_effects_blocked())
        self.assertEqual((immune.max_mana(), ordinary.max_mana()), (5, 5))
        self.play(board, self.skill(actor, 'sky_sanctuary'))
        self.assertTrue(board.unit_in_weather('天空圣域', immune))
        self.assertEqual((immune.max_mana(), immune.current_mana, ordinary.max_mana(), ordinary.current_mana), (5, 0, 6, 0))
        self.advance(board, immune)
        self.assertEqual((immune.current_hp, immune.current_mana, immune.max_mana()), (1, 0, 5))
        atomic_json(Path('outcome.json'), dict(direct_immunity_cap=immune.max_mana(),
                    ordinary_magic_immunity_cap=ordinary.max_mana(), direct_immune_mana=immune.current_mana))
