"""R177's overlapping real duels and independent counterpart lifetimes."""

from pathlib import Path

from hero_audit_ziyan_duel import ZiyanDuelAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class ZiyanRareDuelAudit(ZiyanDuelAudit):
    def opponents(self, unit):
        return {status.opponent_id for status in unit.statuses if status.name == self.status}

    def declare_duel(self, board, caster, other, x, y):
        board.perform_action(self.skill(caster, self.duel, x=x, y=y))
        self.assertIn(other.unit_id, board.pending_damage_choice['options'])
        self.play(board, self.choice(caster, other.unit_id))
        self.assertEqual(caster.position, core.Position(x, y))

    def second_caster_creates_a_real_pair_that_allows_either_partner_to_fight(self):
        actor, first, second, outsider = (create_hero(code, side) for code, side in (
            ('excel_r177', 1), ('elite_soldier', 2), ('excel_r177', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 5, 5), (first, 8, 5), (second, 7, 2), (outsider, 6, 5)],
                                (actor, second, outsider, first))
        for unit in (actor, first, second, outsider):
            unit.max_health = unit.current_hp = 8
            unit.current_mana = 0
        self.play(board, self.skill(actor, 'red_lion_change'))
        self.declare_duel(board, actor, first, 7, 5)
        east = self.attack(actor, first, choice_code='right')
        self.play(board, east)
        self.advance(board, second)
        self.play(board, self.skill(second, 'red_lion_change'))
        self.assertEqual(len(board.all_units()), 30)
        self.declare_duel(board, second, actor, 7, 4)
        expected = {first.unit_id, second.unit_id}
        self.assertEqual(self.opponents(actor), expected)
        self.assertEqual(self.opponents(first), {actor.unit_id})
        self.assertEqual(self.opponents(second), {actor.unit_id})
        self.assertFalse(self.opponents(outsider))

        from_second = self.attack(second, actor, choice_code='down')
        from_first = self.attack(first, actor)
        before_second = actor.current_hp
        self.play(board, from_second)
        after_second = actor.current_hp
        self.advance(board, outsider)
        self.play(board, self.attack(outsider, actor))
        after_outsider = actor.current_hp
        self.advance(board, first)
        self.play(board, from_first)
        after_first = actor.current_hp
        record = dict(pairs=sorted(self.opponents(actor)),
                      incoming_hp=[before_second, after_second, after_outsider, after_first])
        atomic_json(Path('outcome.json'), record)
        self.assertLess(after_second, before_second)
        self.assertEqual(after_outsider, after_second)
        self.assertLess(after_first, after_outsider)

        self.advance(board, actor)
        available = set(board.basic_attack_target_ids_for_payload(actor))
        self.assertEqual(available, expected)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.attack(actor, outsider, choice_code='left'))
        self.assertEqual(actor.attacks_used, 0)
        north = self.attack(actor, second, choice_code='up')
        branchpoint = snapshots.dumps(board)
        outbound = {}
        for opponent, counterparty, action in ((first, second, east), (second, first, north)):
            alternate = snapshots.loads(branchpoint)
            recipient, witness = (alternate.get_unit(unit.unit_id) for unit in (opponent, counterparty))
            before, untouched = recipient.current_hp, witness.current_hp
            self.assertEqual(alternate.build_queued_action(action).target_unit_ids, [recipient.unit_id])
            self.play(alternate, action)
            self.assertLess(recipient.current_hp, before)
            self.assertEqual(witness.current_hp, untouched)
            outbound[opponent.unit_id] = dict(before=before, after=recipient.current_hp)

        standard = snapshots.loads(branchpoint)
        chosen, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        self.assertEqual(chosen['type'], 'attack')
        ai_targets = standard.build_queued_action(chosen).target_unit_ids
        self.assertTrue(ai_targets and set(ai_targets) <= expected)
        before_ai = {uid: standard.get_unit(uid).current_hp for uid in ai_targets}
        self.play(standard, chosen)
        for uid, health in before_ai.items():
            self.assertLess(standard.get_unit(uid).current_hp, health)

        # End A/B by a real defeat while the distinct C/A pair remains.
        first.current_hp = 0.125
        actor.current_hp = 4
        old_attack = actor.base_stats.attack
        self.play(board, east)
        self.assertNotIn(first.unit_id, board.units)
        self.assertEqual(self.opponents(actor), {second.unit_id})
        self.assertEqual(self.opponents(second), {actor.unit_id})
        self.assertEqual((actor.base_stats.attack, actor.current_mana), (old_attack + 1, 1))
        self.assertGreaterEqual(actor.current_hp, 4.5)

        # Also advance the same pre-defeat branch until the older pair lapses naturally.
        expired = snapshots.loads(branchpoint)
        source, later, early = (expired.get_unit(unit.unit_id) for unit in (actor, second, first))
        self.play(expired, east)
        self.advance(expired, later)
        self.play(expired, from_second)
        self.advance(expired, early)
        self.play(expired, from_first)
        self.advance(expired, source)
        self.play(expired, east)
        self.advance(expired, later)
        self.assertEqual(self.opponents(source), {later.unit_id})
        self.assertEqual(self.opponents(later), {source.unit_id})
        self.assertIn(early.unit_id, expired.units)
        self.assertEqual(source.base_stats.attack, old_attack)
        atomic_json(Path('outcome.json'), record | dict(outbound=outbound, standard=chosen,
                    actual_ai_targets=ai_targets, after_defeat=sorted(self.opponents(actor)),
                    after_expiry=sorted(self.opponents(source)), survivor_attack=actor.base_stats.attack))
