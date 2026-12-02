"""R191 formal two-ally swap and friendly-fire decision controls."""

import gzip
from pathlib import Path
import random

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


CLAW = 'gladiator_claw'
FRONT = core.Position(5, 5)
EAST = (core.Position(6, 5), core.Position(7, 5))


class GladiatorClawDecisionAudit(GreatGodChoices):
    def claw_board(self, *, trade_is_bad=False):
        self_seed = self.audit_spec['seed']
        random.seed(self_seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(self_seed)
        actor = create_hero('excel_r191', 1)
        ranged = create_hero('bard', 1)
        short = create_hero('bard', 1)
        foe = create_hero('bard', 2)
        ranged.base_stats.attack_range = 1 if trade_is_bad else 2
        ranged.base_stats.attack = 6
        short.base_stats.attack_range = 1
        foe.base_stats.defense = 4 if trade_is_bad else 2
        foe.cannot_attack = True
        foe.cannot_normal_move = True
        battle.add_unit(actor, FRONT)
        battle.add_unit(ranged, core.Position(2, 8))
        battle.add_unit(short, EAST[0] if trade_is_bad else core.Position(2, 2))
        battle.add_unit(foe, EAST[1])
        for i in range(26):
            filler = create_hero('elite_soldier', 2)
            filler.base_stats.attack_range = 1
            filler.current_mana = 0
            filler.cannot_attack = True
            filler.cannot_normal_move = True
            battle.add_unit(filler, core.Position(1 + i % 13, 12 + i // 13))
        battle.configure_turn_order([unit.unit_id for unit in (actor, ranged, short, foe)])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), actor)
        for unit in battle.all_units():
            unit.current_mana = 0
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        foe.max_health = foe.current_hp = 1.5
        foe.shields = 0 if trade_is_bad else 1
        short.current_hp = 0.25 if trade_is_bad else short.current_hp
        return battle, actor, ranged, short, foe

    def claw_action(self, actor, partner, cells=EAST):
        return dict(type='skill', skill_code=CLAW, unit_id=actor.unit_id,
                    choice_code=f'swap:{partner.unit_id}', cells=[cell.to_dict() for cell in cells])

    def restore_signed(self):
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    def standard(self, battle, actor):
        reports = []
        with prediction_observer(reports.append):
            chosen, _ = ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
        rows = [candidate for report in reports for trace in report['candidates'] if trace['actor'] == actor.unit_id
                for candidate in trace['actions'] + trace['moves']]
        return chosen, rows

    def settle_claw(self, battle, action, actor, partner, targets):
        other_pos = partner.position
        queued = battle.build_queued_action(action)
        self.assertEqual(set(queued.target_unit_ids), {unit.unit_id for unit in targets})
        self.assertEqual(queued.payload['gladiator_ally_id'], partner.unit_id)
        self.assertEqual(queued.payload['gladiator_cells'], [cell.to_dict() for cell in EAST])
        self.assertTrue(queued.payload['ignore_shield'])
        battle.perform_action(action)
        self.settle(battle)
        self.assertEqual(actor.current_mana, 0)
        self.assertEqual(actor.get_skill(CLAW).uses_this_turn, 1)
        self.assertEqual((actor.position, partner.position), (other_pos, FRONT))
        self.assertFalse(actor.has_status('剑斗协同增益'))
        next_cells = actor.get_skill(CLAW).patterns(battle, actor)[0]
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.claw_action(actor, partner, next_cells))
        return dict(action=action, target_ids=list(queued.target_unit_ids), actor_landing=actor.position.to_dict(),
                    partner_landing=partner.position.to_dict(), mana=actor.current_mana)

    def standard_claw_swaps_the_ally_who_can_finish(self):
        battle, actor, ranged, short, foe = self.claw_board()
        self.assertFalse(battle.unit_target_in_range_and_line(ranged, foe, ranged.targeting_range()))
        self.assertFalse(battle.unit_target_in_range_and_line(short, foe, short.targeting_range()))
        self.save_board(battle, actor, '有盾敌将位于力爪第2格，只有换入范2友军才能原地接力击破',
                        swap_targets=[ranged.unit_id, short.unit_id], enemy=foe.unit_id)

        def play(board, action):
            a, good, bad, target = (board.units[u.unit_id] for u in (actor, ranged, short, foe))
            partner = board.units[action['choice_code'].removeprefix('swap:')]
            result = self.settle_claw(board, action, a, partner, (target,))
            target_hp = target.current_hp
            self.assertEqual((target_hp, target.total_shields()), (0.5, 0))
            result.update(target_hp_after_claw=target_hp, target_shields=target.total_shields())
            self.advance(board, partner)
            follow = dict(type='attack', unit_id=partner.unit_id, target_unit_id=target.unit_id)
            if partner is good:
                board.perform_action(follow)
                self.settle(board)
                self.assertTrue(not target.alive and target in board.destroyed_units)
            else:
                self.assertIs(partner, bad)
                with self.assertRaises(core.ActionError):
                    board.perform_action(follow)
                self.assertEqual(target.current_hp, target_hp)
            return result | dict(followup=follow, enemy_defeated=not target.alive)

        good_manual = play(battle, self.claw_action(actor, ranged))
        bad_manual = play(self.restore_signed(), self.claw_action(actor, short))
        restored = self.restore_signed()
        chosen, scores = self.standard(restored, actor)
        receipt = dict(preferred=good_manual, alternative=bad_manual, standard_choice=chosen, candidates=scores)
        atomic_json(Path('outcome.json'), receipt)
        self.assertEqual(chosen.get('skill_code'), CLAW)
        self.assertEqual(chosen.get('cells'), [cell.to_dict() for cell in EAST])
        receipt['standard_result'] = play(restored, chosen)
        atomic_json(Path('outcome.json'), receipt)
        self.assertEqual(chosen.get('choice_code'), f'swap:{ranged.unit_id}')
        self.assertEqual(receipt['standard_result'], good_manual)

    def standard_holds_claw_that_kills_ally_for_nonlethal_damage(self):
        battle, actor, ranged, short, foe = self.claw_board(trade_is_bad=True)
        self.save_board(battle, actor, '唯一能伤敌的力爪直线也会击破己方濒危队友，换位无法接力',
                        ally_at_risk=short.unit_id, enemy=foe.unit_id)
        control = self.settle_claw(battle, self.claw_action(actor, ranged), actor, ranged, (short, foe))
        self.assertTrue(not short.alive and short in battle.destroyed_units)
        self.assertEqual(foe.current_hp, 1)
        self.assertFalse(battle.unit_target_in_range_and_line(ranged, foe, ranged.targeting_range()))
        control.update(destroyed_ally=short.unit_id, target_hp=foe.current_hp)

        restored = self.restore_signed()
        active, ally, target = (restored.units[u.unit_id] for u in (actor, short, foe))
        chosen, scores = self.standard(restored, active)
        receipt = dict(manual=control, standard_choice=chosen, candidates=scores)
        atomic_json(Path('outcome.json'), receipt)
        self.assertEqual(chosen['type'], 'end_turn')
        restored.perform_action(chosen)
        self.settle(restored)
        receipt['standard_result'] = dict(ally_hp=ally.current_hp, enemy_hp=target.current_hp,
                                          claw_casts=active.get_skill(CLAW).uses_this_battle)
        atomic_json(Path('outcome.json'), receipt)
        self.assertEqual((ally.alive, ally.current_hp, target.current_hp), (True, 0.25, 1.5))
        self.assertEqual(active.get_skill(CLAW).uses_this_battle, 0)

