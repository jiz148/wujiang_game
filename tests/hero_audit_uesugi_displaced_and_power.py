"""R215 real Flash displacement and per-passage attack timing."""
from hero_audit_uesugi_rules import UesugiRuleAudit
from wujiang.tactical.engine.core import Position, Trait
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero


class RealCasterMovement(Trait):
    def __init__(self):
        super().__init__('一闪施术者实际移动记录')
        self.moves = []

    def on_unit_moved(self, battle, context):
        if context.unit is self.owner and not context.cancelled:
            self.moves.append(dict(start=context.start.to_dict(), end=context.end.to_dict(),
                                   tags=sorted(context.tags)))


class PassageLivePower(Trait):
    def __init__(self, protector, *, boost):
        super().__init__('穿人结算当前攻见证')
        self.protector = protector
        self.boost = boost
        self.after_reaction = []
        self.hits = []

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.actor_id != self.owner.unit_id or not declared.payload.get('pass_through_damage')
                or declared.payload.get('segment_index') != 1
                or reaction.actor_id != self.protector.unit_id
                or reaction.payload.get('action_code') != 'protection'):
            return
        before = self.owner.stat('attack')
        if self.boost:
            self.owner.add_status(StatModifierStatus('穿人攻值对照＋1', attack_delta=1), source=self.owner)
        self.after_reaction.append(dict(segment=declared.payload['segment_index'],
                                        count=declared.payload['segment_count'],
                                        before=before, after=self.owner.stat('attack'),
                                        real_protector_shields=self.protector.total_shields(),
                                        real_protector_mana=self.protector.current_mana))

    def on_battle_damage(self, battle, context):
        if context.source is self.owner and 'pass_through_damage' in context.tags:
            self.hits.append(dict(target=context.target.unit_id, attack=context.attack_power,
                                  current_source_attack=self.owner.stat('attack'),
                                  actual_damage=context.actual_damage))


class ReplaceVacatedCrossing(Trait):
    def __init__(self, evader, entrant):
        super().__init__('穿过单次受体见证')
        self.evader, self.entrant = evader, entrant
        self.placement = None

    def on_chain_reaction_resolved(self, battle, declared, response):
        if (declared.actor_id == self.owner.unit_id and declared.payload.get('pass_through_damage')
                and response.actor_id == self.evader.unit_id and response.payload.get('action_code') == 'evasion'):
            ctx = battle.move_unit(self.entrant, declared.target_cells[0], via_skill=True, forced=True,
                                   triggered_by_reaction=True, max_distance=1)
            self.placement = (ctx.start, ctx.end, ctx.cancelled)


class UesugiDisplacedAndPower(UesugiRuleAudit):
    def actual_end_dash_evasion_leaves_single_crossing_empty_of_its_original_target(self):
        evader = create_hero('excel_r164', 2)
        entrant, later = [create_hero('bard', 2) for _ in range(2)]
        board, owner = self.native_board((evader, 4, 4), (entrant, 4, 5), (later, 6, 4))
        evader.current_mana, entrant.current_mana = 0.5, 1
        witness = ReplaceVacatedCrossing(evader, entrant).bind(owner)
        owner.traits.append(witness)
        board.perform_action(dict(type='end_turn'))
        board.perform_action(self.choice(owner, '8,4'))
        current = board.pending_chain
        self.assertEqual((current.current_unit_id(), current.queued_action.target_cells),
                         (evader.unit_id, [Position(4, 4)]))
        self.assertNotIn(entrant.unit_id, current.options_by_unit)
        self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=4, y=3))
        self.assertEqual(witness.placement, (Position(4, 5), Position(4, 4), False))
        self.assertEqual((evader.current_hp, evader.current_mana, entrant.current_hp, later.current_hp),
                         (8, 0, 8, 7.75))
        self.assertNotEqual(board.current_turn_unit(), owner)
        self.evidence(actual_landing=owner.position.to_dict(), evader_landing=evader.position.to_dict(),
                      new_occupant=entrant.position.to_dict(), hp=[evader.current_hp, entrant.current_hp, later.current_hp],
                      controlled_intervention='回避完成后通过正式位移让另一敌方进入唯一原经过格。')

    def flash_enemy_knockback_keeps_real_shift_and_original_hits_but_cancels_its_own_move(self):
        results = {}
        for branch in ('skip', 'knockback'):
            reactor = create_hero('excel_r231', 2)
            shielded, immune = [create_hero('bard', 2) for _ in range(2)]
            battle, source = self.native_board((reactor, 3, 4), (shielded, 5, 4), (immune, 7, 4))
            reactor.current_mana = 1
            shielded.shields = immune.shields = 1
            immune.magic_immunity = True
            witness = RealCasterMovement().bind(source)
            source.traits.append(witness)
            expected_area = [Position(x, 4) for x in range(3, 8)]
            battle.perform_action(self.flash(source))
            window = battle.pending_chain
            self.assertIsNotNone(window)
            self.assertEqual(window.current_unit_id(), reactor.unit_id)
            self.assertIn('knockback', {option.action_code for option in window.options_by_unit[reactor.unit_id]})
            queued = window.queued_action
            self.assertEqual(queued.target_cells, expected_area)
            self.assertCountEqual(queued.target_unit_ids, [reactor.unit_id, shielded.unit_id, immune.unit_id])
            if branch == 'knockback':
                self.play(battle, dict(type='chain_react', unit_id=reactor.unit_id, action_code='knockback'))
            else:
                self.settle(battle)
            row = dict(old_cells=[cell.to_dict() for cell in queued.target_cells],
                       actual_source=source.position.to_dict(), actual_source_moves=witness.moves,
                       hp=[shielded.current_hp, immune.current_hp],
                       shields=[shielded.total_shields(), immune.total_shields()],
                       reactor_remaining_mana=reactor.current_mana,
                       cooldown=source.get_skill('flash_slash').cooldown_remaining)
            results[branch] = row
            self.evidence(branches=results)
            destination = Position(1, 4) if branch == 'knockback' else Position(8, 4)
            self.assertEqual(source.position, destination)
            self.assertEqual(len(witness.moves), 1)
            self.assertEqual((witness.moves[0]['start'], witness.moves[0]['end']),
                             (Position(2, 4).to_dict(), destination.to_dict()))
            self.assertEqual(queued.target_cells, expected_area)
            self.assertEqual(row['hp'], [7.5, 8])
            self.assertEqual(row['shields'], [0, 1])
            self.assertEqual((reactor.current_mana, row['cooldown'], source.current_mana,
                              source.normal_move_actions_used),
                             (0 if branch == 'knockback' else 1, 3, 0, 0))
            if branch == 'knockback':
                self.assertNotIn('flash_slash', witness.moves[0]['tags'])

    def second_end_dash_hit_uses_attack_changed_after_real_first_segment_protection(self):
        results = {}
        for boost in (False, True):
            protector, second = [create_hero('bard', 2) for _ in range(2)]
            battle, source = self.native_board((protector, 4, 4), (second, 6, 4))
            protector.current_mana = 1
            witness = PassageLivePower(protector, boost=boost).bind(source)
            source.traits.append(witness)
            battle.perform_action({'type': 'end_turn'})
            self.assertEqual(battle.pending_damage_choice['kind'], 'end_dash')
            battle.perform_action(self.choice(source, '8,4'))
            first = battle.pending_chain
            self.assertIsNotNone(first)
            action = first.queued_action
            self.assertEqual((source.position, first.current_unit_id()), (Position(8, 4), protector.unit_id))
            self.assertEqual((action.payload['segment_index'], action.payload['segment_count']), (1, 2))
            self.assertEqual((action.target_unit_ids, action.target_cells), ([protector.unit_id], [Position(4, 4)]))
            self.assertIn('protection', {option.action_code for option in first.options_by_unit[protector.unit_id]})
            self.play(battle, dict(type='chain_react', unit_id=protector.unit_id, action_code='protection',
                                   target_unit_id=protector.unit_id))
            row = dict(change_applied_during_chain=boost, position=source.position.to_dict(),
                       before_second_damage=witness.after_reaction, true_damage_receipts=witness.hits,
                       first_hp=protector.current_hp, second_hp=second.current_hp)
            results['changed' if boost else 'unmodified'] = row
            self.evidence(branches=results,
                          fixture_intervention='只在第一段真实保护已付费给盾后，通过正式状态把上衫当前攻加1。')
            self.assertEqual(witness.after_reaction, [dict(segment=1, count=2, before=4, after=4 + int(boost),
                                                          real_protector_shields=2, real_protector_mana=0)])
            self.assertEqual((protector.current_hp, protector.current_mana), (8, 0))
            expected_damage = 0.5 if boost else 0.25
            self.assertEqual(witness.hits, [dict(target=second.unit_id, attack=3 + int(boost),
                                                current_source_attack=4 + int(boost), actual_damage=expected_damage)])
            self.assertEqual(second.current_hp, 8 - expected_damage)
