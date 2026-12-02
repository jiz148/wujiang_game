"""R193 native Sword Soul damage-free area effects and actual expiry."""
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SoulEvasionEntrant(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('魂技连锁晚进入见证')
        self.evader_id, self.entrant_id = evader.unit_id, entrant.unit_id

    def on_unit_moved(self, battle, context):
        reaction = battle.resolving_action
        if (context.unit.unit_id == self.evader_id and 'evasion' in context.tags and reaction is not None
                and reaction.payload.get('source_payload', {}).get('skill_code') == 'gladiator_soul'):
            battle.move_unit(battle.get_unit(self.entrant_id), core.Position(5, 4),
                             via_skill=True, forced=True, triggered_by_reaction=True,
                             straight_only=True, exact_distance=1)


class SektoruSoulAudit(MirrorCommonAudit):
    code = 'gladiator_soul'

    @staticmethod
    def stats(unit):
        return (unit.stat('attack'), unit.max_mana(), unit.current_mana,
                sum(status.name == '剑斗之魂' for status in unit.statuses))

    def soul_applies_cap_only_to_both_sides_between_hostile_defenses(self):
        owner = create_hero('excel_r193', 1)
        ally, enemy, shielded, immune, far = (create_hero('elite_soldier', side) for side in (1, 2, 2, 2, 2))
        board = self.make_board([(owner, 4, 5), (ally, 5, 5), (enemy, 4, 4), (shielded, 3, 5),
                                 (immune, 5, 4), (far, 6, 5)], (owner, ally, enemy))
        owner.current_mana = 0
        for unit in (ally, enemy, shielded, immune, far):
            unit.base_stats.mana, unit.current_mana = 4, 1
        shielded.shields = 1
        immune.magic_immunity = True
        roster = (owner, ally, enemy, shielded, immune, far)
        before = [self.stats(unit) for unit in roster]
        soul = owner.get_skill(self.code)
        action = self.skill(owner, self.code)
        queued = board.build_queued_action(action)
        self.assertCountEqual(queued.target_unit_ids, [unit.unit_id for unit in (ally, enemy, shielded, immune)])
        self.assertEqual((soul.mana_cost, soul.max_uses_per_battle, soul.cooldown_turns), (0, 1, 0))
        self.play(board, action)
        after = [self.stats(unit) for unit in roster]
        atomic_json(Path('outcome.json'), dict(before=before, after=after, shield=shielded.total_shields(),
                    uses=soul.uses_this_battle, action=action))
        self.assertEqual((after[0], after[3:], shielded.total_shields(), soul.uses_this_battle),
                         (before[0], before[3:], 0, 1))
        self.assertEqual(after[1:3], [(atk + 1, cap + 1, mana, 1) for atk, cap, mana, _ in before[1:3]])
        with self.assertRaises(core.ActionError):
            board.perform_action(action)
        self.assertEqual((owner.current_mana, soul.uses_this_battle), (0, 1))

    def buff_stays_on_a_target_for_three_of_its_own_turn_ends(self):
        owner, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('elite_soldier', 1), ('bard', 2)))
        board = self.make_board([(owner, 4, 5), (ally, 5, 5), (enemy, 12, 7)], (owner, ally, enemy))
        ally.base_stats.mana, ally.current_mana = 4, 1
        base = self.stats(ally)
        cast = self.skill(owner, self.code)
        self.play(board, cast)
        self.play(board, dict(type='move', unit_id=owner.unit_id, x=2, y=5))
        self.assertEqual(owner.position, core.Position(2, 5))
        self.assertGreater(owner.position.distance_to(ally.position), 1)
        self.assertEqual(self.stats(ally)[:2], (base[0] + 1, 5))
        self.assertIsNotNone(ally.get_status('剑斗之魂'))
        ally.gain_mana(10)
        after = []
        for _ in range(3):
            self.advance(board, ally)
            self.advance(board, enemy)
            after.append(self.stats(ally))
        self.assertEqual(after, [(base[0] + 1, 5, 5, 1), (base[0] + 1, 5, 5, 1), (base[0], 4, 4, 0)])
        self.advance(board, owner)
        with self.assertRaises(core.ActionError):
            board.perform_action(cast)
        self.assertEqual(owner.get_skill(self.code).uses_this_battle, 1)
        atomic_json(Path('outcome.json'), dict(owner_pos=owner.position.to_dict(), recipient_ends=after))

    def the_old_soul_area_does_not_buff_a_late_entrant(self):
        owner, evader, entrant = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('excel_r164', 2), ('elite_soldier', 2)))
        board = self.make_board([(owner, 4, 5), (evader, 5, 5), (entrant, 6, 4)], (owner, evader, entrant))
        evader.current_mana = 0.5
        entrant.current_mana = 0
        evader.traits.append(SoulEvasionEntrant(evader, entrant).bind(evader))
        before = (self.stats(evader), self.stats(entrant))
        action = self.skill(owner, self.code)
        board.perform_action(action)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        self.assertEqual(board.pending_chain.queued_action.target_unit_ids, [evader.unit_id])
        self.assertIn('evasion', {o['action_code'] for o in board.reaction_snapshot_for(evader)['actions']})
        self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=6, y=5))
        self.assertEqual((evader.position, entrant.position), (core.Position(6, 5), core.Position(5, 4)))
        after = (self.stats(evader), self.stats(entrant))
        atomic_json(Path('outcome.json'), dict(before=before, after=after,
                    evader=evader.position.to_dict(), entrant=entrant.position.to_dict()))
        self.assertEqual(after, (before[0][:2] + (0, 0), before[1]))
