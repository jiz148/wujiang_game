"""R186 formal voluntary and posthumous Smile with native choices and chains."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class EntersAfterOpossumEvasion(core.Trait):
    def __init__(self, evader, entrant):
        super().__init__('负鼠爆炸新进区对照')
        self.evader_id, self.entrant_id = evader.unit_id, entrant.unit_id

    def on_unit_moved(self, battle, context):
        reaction = battle.resolving_action
        if (context.unit.unit_id == self.evader_id and 'evasion' in context.tags and reaction is not None
                and reaction.payload.get('source_payload', {}).get('effect_code') == 'opossum_smile_effect'):
            entrant = battle.get_unit(self.entrant_id)
            battle.move_unit(entrant, core.Position(8, 6), via_skill=True, forced=True, triggered_by_reaction=True,
                             straight_only=True, exact_distance=1)


class OpossumSmileAudit(MirrorCommonAudit):
    code = 'opossum_smile'

    def finish_choices(self, world, owner, selections, *, automatic=False, evader_id=None):
        actions, seen = [], set()
        for _ in range(96):
            prompt = world.pending_damage_choice
            if prompt is not None:
                step = prompt.get('choice_context', {}).get('opossum_smile_step')
                self.assertIn(step, selections)
                self.assertEqual(prompt['unit_id'], owner.unit_id)
                choice = (ai.choose_damage_choice_action(world) if automatic else
                          dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=selections[step]))
                actions.append(dict(step=step, choice=choice.get('target_unit_id'), options=prompt['options']))
                world.perform_action(choice)
                continue
            window = world.pending_chain
            if window is None:
                return actions
            queued = window.queued_action
            marker = (queued.action_type, queued.actor_id, queued.payload.get('effect_code'))
            if marker not in seen:
                seen.add(marker)
                actions.append(dict(chain=queued.action_type, actor=queued.actor_id,
                                    effect=queued.payload.get('effect_code'), targets=list(queued.target_unit_ids),
                                    cells=[cell.to_dict() for cell in queued.target_cells],
                                    dead=owner.unit_id not in world.units or not owner.alive))
            if (evader_id is not None and queued.payload.get('effect_code') == 'opossum_smile_effect'
                    and window.current_unit_id() == evader_id):
                options = world.reaction_snapshot_for(world.get_unit(evader_id))['actions']
                self.assertIn('evasion', [option['action_code'] for option in options])
                reaction = dict(type='chain_react', unit_id=evader_id, action_code='evasion', x=9, y=5)
                actions.append(dict(reaction=reaction))
                world.perform_action(reaction)
            else:
                world.perform_action(dict(type='chain_skip'))
        self.fail('负鼠选择与连锁未在96次输入内结束')

    def voluntary_board(self, *, protected=False):
        actor, ally, one, two, outside = (create_hero(code, side) for code, side in (
            ('excel_r186', 1), ('elite_soldier' if protected else 'excel_r272', 1),
            ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        world = self.make_board([(actor, 1, 1), (ally, 8, 4), (one, 3, 2), (two, 4, 4),
                                 (outside, 5, 4)], (actor, one, two, ally, outside))
        actor.cannot_move = actor.cannot_attack = True
        actor.current_mana, actor.current_hp = 0, 0.25
        if protected:
            for reserve in world.player_units(actor.player_id):
                if reserve is not actor:
                    reserve.skills.clear()
                    reserve.base_stats.attack = 1
        else:
            ally.base_stats.attack = 8
        for unit in (one, two):
            unit.current_hp = 1 if protected else 0.25
            unit.base_stats.defense = 1
            unit.current_mana = 0
            unit.magic_immunity = protected
        one.has_block_counter = True
        return world, actor, ally, one, two, outside

    def standard_voluntarily_explodes_and_hands_off_in_a_winning_opportunity(self):
        world, actor, ally, one, two, outside = self.voluntary_board()
        self.save_board(world, actor, '30单位，棋角裁剪后的范围仍含两名残血敌人；射程外保留一个对照，远方水魔导师可接位。')
        controls = dict(explode='use', handoff=ally.unit_id)
        evidence = {}
        for automatic in (False, True):
            board = self.restore() if automatic else world
            owner = board.get_unit(actor.unit_id)
            action = (ai.choose_turn_bundle_action(board, board.current_turn_bundle_units(), 'standard')[0]
                      if automatic else self.skill(owner, self.code))
            record = dict(action=action)
            evidence['standard' if automatic else 'manual'] = record
            atomic_json(Path('outcome.json'), evidence)
            self.assertEqual((action.get('skill_code'), action.get('unit_id')), (self.code, owner.unit_id))
            board.perform_action(action)
            observed = self.finish_choices(board, owner, controls, automatic=automatic)
            record['sequence'] = observed
            atomic_json(Path('outcome.json'), evidence)
            self.assertEqual([row['step'] for row in observed if 'step' in row], ['explode', 'handoff'])
            self.assertEqual([row['choice'] for row in observed if 'choice' in row], ['use', ally.unit_id])
            blast, = [row for row in observed if row.get('effect') == 'opossum_smile_effect']
            self.assertTrue(blast['dead'])
            self.assertCountEqual(blast['targets'], [one.unit_id, two.unit_id])
            self.assertEqual({(cell['x'], cell['y']) for cell in blast['cells']},
                             {(x, y) for x in range(5) for y in range(5)})
            self.assertTrue(all(unit.unit_id not in board.units for unit in (actor, one, two)))
            receiver = board.get_unit(ally.unit_id)
            self.assertEqual((receiver.position, owner.current_mana, owner.get_skill(self.code).uses_this_battle),
                             (core.Position(1, 1), 0, 1))
            self.assertIsNotNone(receiver.get_status('负鼠接力'))
            self.assertEqual(board.get_unit(outside.unit_id).current_hp, outside.current_hp)

    def standard_keeps_its_life_when_a_real_explosion_cannot_hurt_the_enemies(self):
        world, actor, ally, one, two, _ = self.voluntary_board(protected=True)
        self.save_board(world, actor, '同一棋角两敌均魔免，接位友兵没有付魔技能；零魔负鼠无有效普通行动。')
        world.perform_action(self.skill(actor, self.code))
        manual = self.finish_choices(world, actor, dict(explode='use', handoff=ally.unit_id))
        self.assertNotIn(actor.unit_id, world.units)
        self.assertEqual((one.current_hp, two.current_hp), (1, 1))
        test = self.restore()
        owner = test.get_unit(actor.unit_id)
        chosen, _ = ai.choose_turn_bundle_action(test, test.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(manual_sequence=manual, manual_enemy_hp=[one.current_hp, two.current_hp],
                    manual_actor_destroyed=True, standard_choice=chosen))
        self.assertEqual(chosen.get('type'), 'end_turn')
        self.play(test, chosen)
        self.assertEqual((owner.alive, owner.current_hp, owner.get_skill(self.code).uses_this_battle), (True, 0.25, 0))

    def lethal_spell_offers_choices_then_real_blast_uses_only_original_recipients(self):
        actor, attacker, evader, entrant, open_enemy, shielded, immune, friend, ally = (
            create_hero(code, side) for code, side in (
                ('excel_r186', 1), ('excel_r102', 2), ('excel_r168', 2), ('elite_soldier', 2),
                ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2),
                ('elite_soldier', 1), ('bard', 1)))
        world = self.make_board([(actor, 5, 5), (attacker, 5, 3), (evader, 8, 5), (entrant, 9, 6),
                                 (open_enemy, 2, 2), (shielded, 3, 6), (immune, 4, 7),
                                 (friend, 7, 7), (ally, 10, 5)], (attacker, actor, evader, ally))
        evader.traits.append(EntersAfterOpossumEvasion(evader, entrant).bind(evader))
        attacker.current_mana, actor.current_hp, evader.current_mana = 1.5, 0.25, 0.5
        attacker.base_stats.attack = 8
        for unit in (entrant, open_enemy, shielded, immune, friend):
            unit.base_stats.defense = 3
            unit.current_hp = unit.max_health = 4
        shielded.shields = 1
        immune.magic_immunity = True
        cast = self.skill(attacker, 'pierce', cells=[dict(x=5, y=y) for y in (4, 5)])
        self.assertCountEqual(world.build_queued_action(cast).target_unit_ids, [actor.unit_id])
        self.save_board(world, actor, '敌方穿刺实际击破负鼠。原声明有回避者、盾、魔免和敌友伤害受体；另有连锁后来者。')
        evidence = {}
        for mode, selection in (('decline_activate', dict(activate='decline')),
                                ('decline_explode', dict(activate='use', explode='decline', handoff=ally.unit_id)),
                                ('explode', dict(activate='use', explode='use', handoff=ally.unit_id))):
            board = self.restore()
            owner = board.get_unit(actor.unit_id)
            others = [board.get_unit(unit.unit_id) for unit in (evader, entrant, open_enemy, shielded, immune, friend, ally)]
            runner, incoming, open_unit, guard, ward, friendly, replacement = others
            board.perform_action(cast)
            sequence = self.finish_choices(board, owner, selection, evader_id=evader.unit_id)
            lit = dict(sequence=sequence, hp=[unit.current_hp for unit in others],
                       positions=[unit.position.to_dict() for unit in others], guard_shields=guard.total_shields(),
                       skill_uses=owner.get_skill(self.code).uses_this_battle)
            evidence[mode] = lit
            atomic_json(Path('outcome.json'), evidence)
            self.assertNotIn(owner.unit_id, board.units)
            self.assertEqual(sequence[next(i for i, row in enumerate(sequence) if 'step' in row)]['step'], 'activate')
            if mode == 'decline_activate':
                self.assertEqual([row['step'] for row in sequence if 'step' in row], ['activate'])
                self.assertEqual((owner.get_skill(self.code).uses_this_battle, replacement.position), (0, core.Position(10, 5)))
                self.assertIsNone(replacement.get_status('负鼠接力'))
                continue
            self.assertEqual(owner.get_skill(self.code).uses_this_battle, 1)
            self.assertEqual(replacement.position, core.Position(5, 5))
            self.assertIsNotNone(replacement.get_status('负鼠接力'))
            blasts = [row for row in sequence if row.get('effect') == 'opossum_smile_effect']
            if mode == 'decline_explode':
                self.assertTrue(all(not row['cells'] for row in blasts))
                self.assertEqual((open_unit.current_hp, friendly.current_hp, guard.total_shields()), (4, 4, 1))
                continue
            blast, = blasts
            self.assertTrue(blast['dead'])
            self.assertEqual({(cell['x'], cell['y']) for cell in blast['cells']},
                             {(x, y) for x in range(2, 9) for y in range(2, 9)})
            self.assertTrue({runner.unit_id, open_unit.unit_id, guard.unit_id, ward.unit_id, friendly.unit_id} <= set(blast['targets']))
            self.assertNotIn(incoming.unit_id, blast['targets'])
            self.assertEqual((runner.position, runner.current_mana, runner.current_hp), (core.Position(9, 5), 0, evader.current_hp))
            self.assertEqual((guard.current_hp, guard.total_shields(), ward.current_hp), (4, 0, 4))
            damage = board.damage_rule.calculate_damage(5, 3)
            self.assertEqual((open_unit.current_hp, friendly.current_hp), (4 - damage, 4 - damage))
            self.assertEqual((incoming.position, incoming.current_hp), (core.Position(8, 6), 4))

    def explosion_counts_each_body_once_with_bonus_for_a_second_occupied_cell(self):
        actor, ally, single, wide, outside = (create_hero(code, side) for code, side in (
            ('excel_r186', 1), ('bard', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        wide.set_footprint_offsets(((0, 0), (0, 1)))
        wide.has_block_counter = True
        world = self.make_board([(actor, 1, 1), (ally, 8, 4), (single, 1, 3), (wide, 3, 1),
                                 (outside, 5, 4)], (actor, wide, outside, ally))
        for recipient in (single, wide):
            recipient.current_mana = 0
            recipient.current_hp = recipient.max_health = 4
            recipient.base_stats.defense = 5
        world.perform_action(self.skill(actor, self.code))
        sequence = self.finish_choices(world, actor, dict(explode='use', handoff=ally.unit_id))
        blast, = [row for row in sequence if row.get('effect') == 'opossum_smile_effect']
        cells = [core.Position(raw['x'], raw['y']) for raw in blast['cells']]
        damage = (4 - single.current_hp, 4 - wide.current_hp)
        expected = (world.damage_rule.calculate_damage(5, 5), world.damage_rule.calculate_damage(6, 5))
        atomic_json(Path('outcome.json'), dict(sequence=sequence, expected=expected, actual=damage,
                    single=single.unit_id, multi=wide.unit_id, outside_hp=outside.current_hp))
        self.assertCountEqual(blast['targets'], [single.unit_id, wide.unit_id])
        self.assertEqual((world.unit_hit_count_for_cells(single, cells), world.unit_hit_count_for_cells(wide, cells)), (1, 2))
        self.assertGreater(expected[1], expected[0])
        self.assertEqual(damage, expected)
