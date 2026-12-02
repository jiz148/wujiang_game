"""R195's diagonal Gale boundary and Standard use of the allied double move."""

from pathlib import Path

from hero_audit_jera_travel import JeraTravelAudit
from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.gladiator_core import gladiator_swap_destinations
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class CloseGaleLandings(core.Trait):
    def __init__(self, evader, partner, other_enemy):
        super().__init__('真实回避后的占位反例')
        self.evader = evader.unit_id
        self.partner = partner.unit_id
        self.other_enemy = other_enemy.unit_id

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        if (declared.payload.get('skill_code') == 'gladiator_gale' and reaction.actor_id == self.evader
                and reaction.payload.get('action_code') == 'evasion'):
            keep = set(battle.unit_cells(self.owner))
            for unit_id in (self.evader, self.partner, self.other_enemy):
                keep.update(battle.unit_cells(battle.get_unit(unit_id)))
            battle.blocked_cells.update((x, y) for y in range(battle.height) for x in range(battle.width)
                                        if core.Position(x, y) not in keep)


class BestiariFinalEdges(MirrorCommonAudit):
    def diagonal_gale_keeps_its_damage_when_every_fallback_landing_closes(self):
        owner, evader, enemy, partner = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('excel_r164', 2), ('bard', 2), ('excel_r190', 1)))
        origin = core.Position(3, 3)
        board = self.make_board([(owner, 3, 3), (evader, 4, 4), (enemy, 5, 5), (partner, 10, 8)],
                                (owner, evader, enemy, partner))
        evader.current_mana = 1
        for target in (evader, enemy):
            target.max_health = target.current_hp = 4
            target.base_stats.defense, target.shields = 2, 0
        owner.traits.append(CloseGaleLandings(evader, partner, enemy).bind(owner))
        far = partner.position
        self.assertGreater(len(board.unit_cells(partner)), 1)
        skill = owner.get_skill('gladiator_gale')
        steps = {(pattern[0].x - origin.x, pattern[0].y - origin.y) for pattern in skill.patterns(board, owner)}
        self.assertEqual(steps, {(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy})
        cells = [dict(x=x, y=x) for x in range(4, 9)]
        cast = self.skill(owner, skill.code, choice_code=f'swap:{partner.unit_id}', cells=cells)
        self.assertIsNotNone(gladiator_swap_destinations(board, owner, partner))
        board.perform_action(cast)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        reply = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=4, y=3)
        self.play(board, reply)
        blocked = gladiator_swap_destinations(board, owner, partner)
        atomic_json(Path('outcome.json'), dict(cast=cast, reply=reply, hp=enemy.current_hp,
                    positions=[owner.position.to_dict(), partner.position.to_dict()], later_pair=blocked))
        self.assertIsNone(blocked)
        self.assertEqual((owner.position, partner.position, enemy.current_hp, evader.current_hp), (origin, far, 3, 4))
        self.assertEqual(skill.uses_this_turn, 1)

    def standard_uses_the_allied_extra_move_to_complete_a_real_attack(self):
        owner, donor, enemy = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('excel_r195', 1), ('bard', 2)))
        board = self.make_board([(owner, 5, 5), (donor, 2, 5), (enemy, 12, 5)], (donor, owner, enemy))
        for unit in board.all_units():
            if unit not in (owner, donor, enemy):
                unit.standable_terrain = True
        board.blocked_cells.update((x, y) for y in range(board.height) if y != 5 for x in range(board.width))
        empty_line = self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                                cells=[dict(x=2, y=y) for y in range(4, -1, -1)])
        owner.current_mana = 0
        self.play(board, empty_line)
        self.advance(board, owner)
        # The test isolates the earned movement by starting after the slot's Gale.
        gale = owner.get_skill('gladiator_gale')
        gale.sync_turn_scope(board)
        gale.uses_this_turn = 1
        enemy.current_hp, enemy.base_stats.defense, enemy.shields = 0.75, 2, 0
        self.assertEqual((owner.position, owner.normal_move_actions_per_turn(), owner.current_mana),
                         (core.Position(2, 5), 2, 1))
        self.save_board(board, owner, '30单位，友方真实换位取得第二次移动，棋道很长，单次神速也够不到。')

        def walk(actor, x):
            return dict(type='move', unit_id=actor.unit_id, x=x, y=5)

        def strike(actor):
            return dict(type='attack', unit_id=actor.unit_id, target_unit_id=enemy.unit_id)

        dry = self.restore()
        dry_actor = dry.get_unit(owner.unit_id)
        dry_actor.remove_status(dry_actor.get_status('剑斗双移'), dry)
        self.play(dry, self.skill(dry_actor, 'shensu'))
        self.play(dry, walk(dry_actor, 10))
        with self.assertRaises(core.ActionError):
            dry.perform_action(walk(dry_actor, 11))
        with self.assertRaises(core.ActionError):
            dry.perform_action(strike(dry_actor))
        self.play(board, walk(owner, 7))
        self.play(board, walk(owner, 11))
        self.play(board, strike(owner))
        self.assertNotIn(enemy.unit_id, board.units)
        standard = self.restore()
        source = standard.get_unit(owner.unit_id)
        actions = []
        for _ in range(5):
            if enemy.unit_id not in standard.units or standard.current_turn_unit() is not source:
                break
            choice, _, _ = JeraTravelAudit.standard_choice(standard, source)
            self.assertIsNotNone(choice)
            actions.append(choice)
            self.play(standard, choice)
        atomic_json(Path('outcome.json'), dict(initial_ally_gale=empty_line, standard=actions,
                    hand_moves=2, hand_defeated=True, standard_moves=source.normal_move_actions_used,
                    standard_defeated=enemy.unit_id not in standard.units))
        self.assertEqual(sum(action['type'] == 'move' for action in actions), 2)
        self.assertNotIn(enemy.unit_id, standard.units)
