"""Observe R205 taunt treatment of the same real defensive reaction payload."""

from hero_audit_magic_dragon_native_edges import MagicDragonNativeEdges
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_hero


class MagicDragonDefensiveReaction(MagicDragonNativeEdges):
    def both_protection_payloads_work_under_decoy_aura(self):
        branches = []
        for form in ('explicit', 'implicit', 'skip'):
            board, mage, foe = self.protection_fixture()
            board.perform_action(dict(type='attack', unit_id=mage.unit_id, target_unit_id=foe.unit_id))
            pending = board.pending_chain
            self.assertIsNotNone(pending)
            self.assertEqual(pending.current_unit_id(), foe.unit_id)
            self.assertIn('protection', {option.action_code for option in pending.options_by_unit[foe.unit_id]})
            payload = dict(type='chain_react', unit_id=foe.unit_id, action_code='protection')
            if form == 'explicit':
                payload['target_unit_id'] = foe.unit_id
            elif form == 'skip':
                payload = {'type': 'chain_skip'}
            error = self.try_action(board, payload)
            branches.append(dict(form=form, error=error, hp=foe.current_hp, mana=foe.current_mana,
                                 shields=foe.total_shields()))
        self.outcome(branches=branches)
        self.assertEqual([(b['error'], b['hp'], b['mana'], b['shields']) for b in branches[:2]], [
            (None, 10, 0, 1), (None, 10, 0, 1),
        ])
        self.assertEqual((branches[2]['error'], branches[2]['mana'], branches[2]['shields']), (None, 1, 0))
        self.assertLess(branches[2]['hp'], 10)

    def protection_fixture(self):
        mage, foe, witness = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('excel_r203', 2), ('bard', 2)))
        board = self.fixture([(mage, Position(6, 6)), (foe, Position(7, 6)),
                              (witness, Position(11, 7))], (mage, foe, witness), reserved=1)
        self.birth(board, mage, [Position(6, 5)], seed=2)
        mage.base_stats.attack = 4
        foe.base_stats.defense, foe.current_mana = 3, 1
        foe.current_hp = foe.max_health = 10
        return board, mage, foe

    def instant_flash_can_still_damage_a_unit_that_is_not_a_plush(self):
        mage, foe, ally = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('excel_r055', 2), ('elite_soldier', 1),
        ))
        board = self.fixture([(mage, Position(6, 6)), (foe, Position(7, 6)),
                              (ally, Position(7, 8))], (mage, foe, ally), reserved=1)
        self.birth(board, mage, [Position(6, 5)], seed=2)
        self.advance(board, foe)
        self.assertFalse(board.attack_target_allowed(foe, ally)[0])
        ally.current_hp = ally.max_health = 10
        skill = foe.get_skill('kanzaki_flash')
        self.assertEqual(skill.timing, 'instant')
        command = self.skill(foe, skill.code, **ally.position.to_dict())
        queued = board.build_queued_action(command)
        self.assertEqual(queued.target_unit_ids, [ally.unit_id])
        self.play(board, command)
        self.assertLess(ally.current_hp, 10)
        self.assertEqual(skill.cooldown_remaining, 4)
        self.outcome(command=command, damaged=ally.unit_id, hp=ally.current_hp, cooldown=skill.cooldown_remaining)

