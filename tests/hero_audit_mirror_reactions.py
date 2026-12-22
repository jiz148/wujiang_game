"""R165 镜面反应的正式重定目标、先后顺序和本人轮额度。"""

import gzip
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class DamageOrder(core.BattleFieldEffect):
    def __init__(self):
        super().__init__('镜反审计结算顺序')
        self.entries = []

    def on_after_damage(self, battle, ctx):
        if ctx.source is not None and ctx.actual_damage > 0:
            self.entries.append((ctx.source.unit_id, ctx.target.unit_id, ctx.actual_damage))


class FixedLoss(core.Skill):
    """Use the existing R165 fixed-loss probe with independent costs and limits."""

    def __init__(self, code, *, cooldown=0):
        super().__init__(code, '固定失血', '令目标直接失去八分之一血。', mana_cost=0.5,
                         target_mode='enemy', max_uses_per_turn=4, cooldown_turns=cooldown)

    def preview(self, battle, actor):
        targets = [unit for unit in battle.player_units(3 - actor.player_id) if unit.position is not None]
        return dict(cells=[cell.to_dict() for unit in targets for cell in battle.unit_cells(unit)],
                    target_unit_ids=[unit.unit_id for unit in targets], requires_target=True)

    def execute(self, battle, actor, payload):
        battle.get_unit(payload['target_unit_id']).current_hp -= 0.125


class MirrorReactionAudit(GreatGodChoices):
    @staticmethod
    def reaction(actor, **selection):
        return dict(type='chain_react', unit_id=actor.unit_id, action_code='mirror_reaction',
                    copied_payload=selection)

    @staticmethod
    def option_codes(battle, actor):
        if battle.pending_chain is None:
            return set()
        return {option['action_code'] for option in battle.reaction_snapshot_for(actor)['actions']}

    def retargets_and_resolves_first(self):
        silver = create_hero('excel_r165', 1)
        caster = create_hero('excel_r165', 2)
        recipient = create_hero('excel_r165', 2)
        battle = self.make_board([(silver, 5, 5), (caster, 8, 5), (recipient, 5, 8)],
                                 (caster, silver, recipient))
        code = 'remote_dragon_breath'
        silver.current_mana, caster.current_mana, recipient.current_mana = 4, 2, 3
        for unit in (silver, caster, recipient):
            unit.max_health = unit.current_hp = 5
            unit.shields = 0
        caster.magic_immunity = True
        caster.base_stats.attack, silver.base_stats.attack = 2, 5
        incoming = [core.Position(x, y).to_dict() for x in (4, 5) for y in (4, 5)]
        outgoing = [core.Position(x, y).to_dict() for x in (4, 5) for y in (8, 9)]
        original = dict(type='skill', unit_id=caster.unit_id, skill_code=code, cells=incoming)
        battle.perform_action(original)
        self.assertEqual(battle.pending_chain.current_unit_id(), silver.unit_id)
        self.assertEqual(battle.pending_chain.queued_action.target_unit_ids, [silver.unit_id])
        self.assertIn('mirror_reaction', self.option_codes(battle, silver))
        self.assertEqual((silver.current_mana, caster.current_mana), (4, 0))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.reaction(silver, cells=[outgoing[0]]))
        self.assertEqual((silver.current_mana, silver.get_skill('mirror_reaction').uses_this_battle), (4, 0))
        observer = DamageOrder()
        battle.add_field_effect(observer)
        control = self.reaction(silver, cells=outgoing)
        wrapper = silver.get_skill('mirror_reaction')
        _, _, copied = wrapper.declared_copy(battle, silver, battle.pending_chain.queued_action, control)
        self.assertEqual((copied.actor_id, copied.speed, copied.payload['skill_code']), (silver.unit_id, 2, code))
        self.assertEqual(copied.target_unit_ids, [recipient.unit_id])
        self.assertFalse(recipient.get_skill('light_wall').can_react_to(battle, recipient, copied)[0])
        self.assertEqual((silver.current_hp, caster.current_hp, recipient.current_hp), (5, 5, 5))
        battle.perform_action(control)
        while battle.pending_chain is not None and battle.pending_chain.queued_action.actor_id == caster.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNone(battle.pending_chain)
        self.assertEqual((silver.current_mana, caster.current_mana, recipient.current_mana), (2, 0, 3))
        self.settle(battle)
        self.assertEqual(observer.entries, [(silver.unit_id, recipient.unit_id, 1),
                                            (caster.unit_id, silver.unit_id, 0.25)])
        uses = (silver.get_skill('mirror_reaction').uses_this_battle, silver.get_skill(code).uses_this_battle,
                caster.get_skill(code).uses_this_battle, recipient.get_skill(code).uses_this_battle)
        self.assertEqual(uses, (1, 1, 1, 0))
        self.assertEqual((silver.current_hp, caster.current_hp, recipient.current_hp), (4.75, 5, 4))
        atomic_json(Path('outcome.json'), dict(original=original, manual=control, damage_order=observer.entries,
                    new_target=recipient.unit_id, copy_speed=copied.speed, mana=[silver.current_mana, caster.current_mana, recipient.current_mana],
                    health=[silver.current_hp, caster.current_hp, recipient.current_hp], uses=uses))

    def standard_prefers_mirror_to_break_lethal_incoming(self):
        silver, caster = create_hero('excel_r165', 1), create_hero('excel_r158', 2)
        escorts = [create_hero('elite_soldier', 2) for _ in range(3)]
        pieces = [(silver, 5, 5), (caster, 8, 5), *((unit, x, 5) for x, unit in enumerate(escorts, 9))]
        battle = self.make_board(pieces, (caster, silver))
        code = 'hell_slash'
        doomed = {unit.unit_id for unit in (caster, *escorts)}
        silver.current_mana, silver.current_hp, silver.shields = 1, 0.25, 0
        caster.base_stats.attack, silver.base_stats.attack = 5, 5
        for unit in (caster, *escorts):
            unit.current_hp, unit.shields, unit.base_stats.defense, unit.current_mana = 0.5, 0, 3, 0
        incoming = [core.Position(x, 5).to_dict() for x in range(7, -1, -1)]
        outgoing = [core.Position(x, 5).to_dict() for x in range(6, 16)]
        original = dict(type='skill', unit_id=caster.unit_id, skill_code=code, cells=incoming)
        battle.perform_action(original)
        self.assertEqual(battle.pending_chain.current_unit_id(), silver.unit_id)
        self.assertEqual(battle.pending_chain.queued_action.target_unit_ids, [silver.unit_id])
        self.assertTrue({'light_wall', 'mirror_reaction'} <= self.option_codes(battle, silver))
        self.save_board(battle, silver, '敌方致命地狱之斩，银座能用光墙自保或镜反实际击破同线四敌',
                        caster=caster.unit_id, recipients=sorted(doomed))
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertNotIn(silver.unit_id, skipped.units)

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            reactor = board.get_unit(silver.unit_id)
            self.assertIsNotNone(reactor)
            self.assertEqual((reactor.current_hp, reactor.current_mana), (0.25, 1))
            self.assertTrue(doomed.isdisjoint(board.units))
            mirror = reactor.get_skill('mirror_reaction')
            copied = mirror.borrowed[code]
            self.assertEqual((mirror.uses_this_battle, copied.uses_this_battle), (1, 1))
            return dict(survived=reactor.unit_id, hp=reactor.current_hp, mana=reactor.current_mana,
                        casualties=sorted(doomed), copied_uses=copied.uses_this_battle)

        control = self.reaction(silver, cells=outgoing)
        record = dict(original=original, skipped_destroyed=True, manual=control, manual_result=play(battle, control))
        restored = CatChoiceAudit.restore(raw)
        reactor = restored.get_unit(silver.unit_id)
        options = restored.reaction_snapshot_for(reactor)['actions']
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_chain_reaction(restored, reactor, options, 'standard')
        timing = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        record['standard_choice'] = choice
        atomic_json(Path('outcome.json'), record)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(restored.all_units()),
                    verified_components=['mirror_reaction'], seed=self.audit_spec['seed'], choice=choice,
                    selection='致命地狱之斩连锁，标准AI自由选择光墙、镜反或跳过',
                    samples_wall_cpu_ms=[timing], candidates=len(options),
                    candidate_count_scope='offered_reaction_options'))
        self.assertIsNotNone(choice)
        self.assertEqual(choice.get('action_code'), 'mirror_reaction')
        record['standard_result'] = play(restored, choice)
        self.assertEqual(record['standard_result'], record['manual_result'])
        atomic_json(Path('outcome.json'), record)

    def owner_cycle_and_copied_counters(self):
        silver = create_hero('excel_r165', 1)
        first, second = (create_hero('bard', 2) for _ in range(2))
        battle = self.make_board([(silver, 5, 5), (first, 6, 5), (second, 5, 6)], (first, second, silver))
        repeat, delayed = 'mirror_repeat_loss_probe', 'mirror_cooldown_loss_probe'
        for unit in (silver, first, second):
            unit.max_health = unit.current_hp = 5
            unit.base_stats.mana = unit.current_mana = 5
        for source in (first, second):
            source.skills.extend((FixedLoss(repeat).bind(source), FixedLoss(delayed, cooldown=2).bind(source)))
        wrapper = silver.get_skill('mirror_reaction')
        records = []

        def cast(source, code, *, reflects):
            mana_before = (silver.current_mana, source.current_mana)
            hp_before = (silver.current_hp, source.current_hp)
            battle.perform_action(dict(type='skill', unit_id=source.unit_id, skill_code=code,
                                       target_unit_id=silver.unit_id))
            self.assertEqual('mirror_reaction' in self.option_codes(battle, silver), reflects)
            if reflects:
                self.assertEqual(battle.pending_chain.current_unit_id(), silver.unit_id)
                battle.perform_action(self.reaction(silver, target_unit_id=source.unit_id))
            self.settle(battle)
            self.assertEqual((silver.current_mana, source.current_mana),
                             (mana_before[0] - (0.5 if reflects else 0), mana_before[1] - 0.5))
            self.assertEqual((silver.current_hp, source.current_hp),
                             (hp_before[0] - 0.125, hp_before[1] - (0.125 if reflects else 0)))
            records.append(dict(source=source.unit_id, code=code, reflected=reflects, turn=battle.turn_number,
                                owner_cycle_uses=wrapper.uses_since_owner_turn))

        cast(first, delayed, reflects=True)
        copied = wrapper.borrowed[delayed]
        self.assertIsNot(copied, first.get_skill(delayed))
        self.assertEqual((copied.uses_this_battle, copied.cooldown_remaining), (1, 2))
        cast(first, repeat, reflects=True)
        self.advance(battle, second)
        self.assertEqual((first.get_skill(delayed).cooldown_remaining, copied.cooldown_remaining), (1, 2))
        cast(second, delayed, reflects=False)
        self.assertEqual(wrapper.uses_since_owner_turn, 2)
        cast(second, repeat, reflects=True)
        cast(second, repeat, reflects=False)
        self.assertEqual((wrapper.uses_since_owner_turn, wrapper.uses_this_battle,
                          wrapper.borrowed[repeat].uses_this_turn, wrapper.borrowed[repeat].uses_this_battle),
                         (3, 3, 1, 2))
        self.assertEqual((first.get_skill(repeat).uses_this_battle, second.get_skill(repeat).uses_this_battle), (1, 2))

        self.advance(battle, silver)
        self.assertEqual((wrapper.uses_since_owner_turn, copied.cooldown_remaining), (0, 2))
        self.advance(battle, first)
        self.assertEqual(copied.cooldown_remaining, 1)
        cast(first, repeat, reflects=True)
        self.advance(battle, silver)
        self.advance(battle, first)
        self.assertEqual(copied.cooldown_remaining, 0)
        cast(first, delayed, reflects=True)
        self.assertEqual((wrapper.uses_this_battle, copied.uses_this_battle, copied.cooldown_remaining), (5, 2, 2))
        atomic_json(Path('outcome.json'), dict(events=records, final_wrapper_uses=wrapper.uses_this_battle,
                    mirrored_delayed_uses=copied.uses_this_battle, mirrored_delayed_cooldown=copied.cooldown_remaining))
