"""R160 精神斧的标准 AI、半破魔和弧形结算。"""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class DeadSoulAxeAudit(GreatGodChoices):
    @staticmethod
    def axe(actor, direction):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='spirit_axe', option_code=direction)

    def apply(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def advance_without_rewind(self, battle, actor):
        self.apply(battle, {'type': 'end_turn'})
        for _ in range(len(battle.turn_order_unit_ids) + 1):
            prompt = battle.pending_damage_choice
            if prompt is not None:
                self.assertEqual((prompt['unit_id'], prompt['choice_context']['skill_code']),
                                 (actor.unit_id, 'hungry_soul_rewind'))
                self.apply(battle, dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='decline'))
            if battle.current_turn_unit() is actor:
                return
            self.apply(battle, {'type': 'end_turn'})
        self.fail('未回到残响。死灭的本人回合')

    def axe_standard_prefers_full_arc(self):
        soul = create_hero('excel_r160', 1)
        first, shielded, decoy = (create_hero('elite_soldier', 2) for _ in range(3))
        ally = create_hero('elite_soldier', 1)
        battle = self.make_board([(soul, 4, 5), (first, 6, 4), (shielded, 6, 5),
                                 (ally, 5, 4), (decoy, 5, 6)], (soul, shielded))
        for body in (first, shielded, decoy, ally):
            body.max_health = body.current_hp = 20
            body.base_stats.defense = 3
            body.current_mana = 0
        first.current_hp = ally.current_hp = 1
        shielded.shields = 1
        decoy.base_stats.defense = 10
        soul.current_mana = 0
        self.apply(battle, dict(type='skill', unit_id=soul.unit_id, skill_code='machine_gun',
                                cells=[core.Position(3, y).to_dict() for y in (4, 5, 6)]))
        self.apply(battle, dict(type='move', unit_id=soul.unit_id, x=5, y=5))
        self.apply(battle, dict(type='attack', unit_id=soul.unit_id, target_unit_id=decoy.unit_id))
        self.assertEqual(soul.attacks_used, 1)
        self.assertEqual(soul.get_skill('machine_gun').uses_this_turn, 1)
        spell = soul.get_skill('spirit_axe')
        directions = {item['code'] for item in spell.preview(battle, soul)['selection']['options']}
        self.assertTrue({'right', 'up_right', 'down_right', 'down'} <= directions)
        self.assertIn(ally.position, spell.cells(battle, soul, 'up_right'))
        self.assertNotIn(ally.position, spell.cells(battle, soul, 'right'))
        for direction in ('right', 'up_right'):
            recipients = battle.build_queued_action(self.axe(soul, direction)).target_unit_ids
            self.assertEqual({uid for uid in recipients if battle.get_unit(uid).player_id != soul.player_id},
                             {first.unit_id, shielded.unit_id})
        before_decoy = decoy.current_hp
        control = self.axe(soul, 'right')

        def play(board, action):
            actor, guard = board.get_unit(soul.unit_id), board.get_unit(shielded.unit_id)
            skill = actor.get_skill('spirit_axe')
            queued = board.build_queued_action(action)
            self.assertEqual(set(queued.target_cells), {core.Position(6, y) for y in (4, 5, 6)})
            self.assertEqual(set(queued.target_unit_ids), {first.unit_id, guard.unit_id})
            self.assertTrue(queued.payload['half_ignore_shield'])
            self.apply(board, action)
            self.assertNotIn(first.unit_id, board.units)
            self.assertEqual((guard.current_hp, guard.total_shields()), (19.5, 0))
            self.assertEqual(board.get_unit(decoy.unit_id).current_hp, before_decoy)
            self.assertEqual(board.get_unit(ally.unit_id).current_hp, 1)
            self.assertEqual((actor.position, actor.attacks_used, actor.current_mana), (core.Position(5, 5), 1, 0))
            self.assertEqual((skill.uses_this_turn, skill.uses_this_battle), (1, 1))
            with self.assertRaisesRegex(core.ActionError, '本回合使用次数已满'):
                board.perform_action(control)
            self.advance_without_rewind(board, actor)
            self.assertEqual((skill.uses_this_turn, actor.attacks_used), (0, 0))
            self.apply(board, self.axe(actor, 'right'))
            self.assertEqual((guard.current_hp, skill.uses_this_turn, skill.uses_this_battle), (18.5, 1, 2))
            return dict(direction=action['option_code'], arc=[cell.to_dict() for cell in queued.target_cells],
                        defeated=[first.unit_id], shielded_hp_after=19.5, ally_hp=1,
                        unshielded_hp_after_next_turn=guard.current_hp, shield_layers=0,
                        decoy_hp=before_decoy, caster_mana=actor.current_mana, own_uses=[1, 1])

        self.compare(battle, soul, '右与右上弧可击破同一人并越盾伤第二人；只有右弧不波及残血友军',
                     control, play)

    def axe_freezes_declared_recipients(self):
        soul = create_hero('excel_r160', 1)
        leaves, enters = (create_hero('excel_r156', 2) for _ in range(2))
        stays = create_hero('elite_soldier', 2)
        battle = core.Battle(width=12, height=12)
        for unit, x, y in [(soul, 5, 5), (leaves, 6, 4), (enters, 7, 6), (stays, 6, 5)]:
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit in (soul, leaves, enters, stays)])
        battle.start_battle()
        for enemy in (leaves, enters, stays):
            enemy.max_health = enemy.current_hp = 20
            enemy.base_stats.defense = 3
        order = self.axe(soul, 'right')
        battle.perform_action(order)
        first_window = battle.pending_chain
        self.assertIsNotNone(first_window)
        declared = set(first_window.queued_action.target_unit_ids)
        self.assertEqual(declared, {leaves.unit_id, stays.unit_id})
        destinations = {leaves.unit_id: core.Position(7, 4), enters.unit_id: core.Position(6, 6)}
        reacted = []
        while battle.pending_chain is not None:
            unit_id = battle.pending_chain.current_unit_id()
            if unit_id in destinations and unit_id not in reacted:
                battle.perform_action(dict(type='chain_react', unit_id=unit_id,
                                           action_code='hisoka_reactive_move', **destinations[unit_id].to_dict()))
                reacted.append(unit_id)
            else:
                battle.perform_action({'type': 'chain_skip'})
        self.settle(battle)
        record = dict(action=order, declared=sorted(declared), reacted=reacted, exit_hp=leaves.current_hp,
                      entrant_hp=enters.current_hp, staying_hp=stays.current_hp,
                      exit_position=leaves.position.to_dict(), entrant_position=enters.position.to_dict(),
                      axe_uses=soul.get_skill('spirit_axe').uses_this_turn)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(set(reacted), set(destinations))
        self.assertEqual((leaves.position, enters.position), (destinations[leaves.unit_id], destinations[enters.unit_id]))
        self.assertEqual((leaves.current_hp, stays.current_hp), (20, 19))
        self.assertEqual(record['axe_uses'], 1)
        self.assertEqual(enters.current_hp, 20)

    def axe_edge_friendly_and_magic_boundary(self):
        soul = create_hero('excel_r160', 1)
        ally = create_hero('elite_soldier', 1)
        immune, shielded, outside = (create_hero('elite_soldier', 2) for _ in range(3))
        battle = core.Battle(width=12, height=12)
        for unit, x, y in [(soul, 0, 0), (ally, 0, 1), (shielded, 1, 0), (immune, 1, 1), (outside, 2, 0)]:
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit in (soul, shielded, immune, outside, ally)])
        battle.start_battle()
        for unit in (ally, shielded, immune, outside):
            unit.max_health = unit.current_hp = 20
            unit.base_stats.defense = 4
        immune.magic_immunity = True
        immune.shields = shielded.shields = 1
        skill = soul.get_skill('spirit_axe')
        control = self.axe(soul, 'down_right')
        queued = battle.build_queued_action(control)
        self.assertEqual(set(queued.target_cells), {core.Position(1, 0), core.Position(1, 1), core.Position(0, 1)})
        self.assertEqual(skill.cells(battle, soul, 'right'), [core.Position(1, 0), core.Position(1, 1)])
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.axe(soul, 'left'))
        self.assertEqual(skill.uses_this_turn, 0)
        self.apply(battle, control)
        record = dict(action=control, declared=queued.target_unit_ids, ally_hp=ally.current_hp, outside_hp=outside.current_hp,
                      shielded_hp=shielded.current_hp, shielded_layers=shielded.total_shields(),
                      immune_hp=immune.current_hp, immune_layers=immune.total_shields(), uses=skill.uses_this_turn)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((shielded.current_hp, shielded.total_shields()), (19.75, 0))
        self.assertEqual((immune.current_hp, immune.total_shields()), (20, 1))
        self.assertEqual(outside.current_hp, 20)
        self.assertEqual(skill.uses_this_turn, 1)
        self.assertIn(ally.unit_id, queued.target_unit_ids)
        self.assertEqual(ally.current_hp, 19.5)
