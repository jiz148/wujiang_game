"""R215 formal late Flash landing, independent cooldown and native passage."""
from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position, Trait
from wujiang.tactical.heroes.common import FlyingTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.yasha_ship import YashaFourLegShip
from wujiang.tools.ai_stress import atomic_json


class FlashLateEntry(Trait):
    def __init__(self, evader, entrant):
        super().__init__('一闪连锁后入格见证')
        self.evader = evader
        self.entrant = entrant
        self.move = None

    def on_chain_reaction_resolved(self, battle, declared, response):
        if (declared.actor_id != self.owner.unit_id or declared.payload.get('skill_code') != 'flash_slash'
                or response.actor_id != self.evader.unit_id or response.payload.get('action_code') != 'evasion'):
            return
        ctx = battle.move_unit(self.entrant, Position(7, 4), via_skill=True, forced=True,
                               triggered_by_reaction=True, max_distance=1)
        self.move = dict(start=ctx.start.to_dict(), end=ctx.end.to_dict(), cancelled=ctx.cancelled)


class PassageReceipts(Trait):
    def __init__(self):
        super().__init__('原路线经过受体见证')
        self.hits = []

    def on_battle_damage(self, battle, context):
        if context.source is self.owner and 'pass_through_damage' in context.tags:
            self.hits.append(dict(target=context.target.unit_id, owner=context.target.player_id,
                                  power=context.attack_power, damage=context.actual_damage,
                                  covered_cells=context.area_cell_hits, skill=context.is_skill))


class CancelUesugiPassage(Trait):
    def __init__(self):
        super().__init__('轮末位移取消见证')
        self.cancelled_attempts = 0

    def on_before_move(self, battle, context):
        if context.unit is self.owner and 'uesugi_end_dash' in context.tags:
            self.cancelled_attempts += 1
            context.cancelled = True


class UesugiRuleAudit(MirrorCommonAudit):
    def native_board(self, *pieces):
        source = create_hero('excel_r215', 1)
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = Battle(width=14, height=12)
        battle.fast_ai_simulation = False
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        battle.add_unit(source, Position(2, 4))
        for unit, x, y in pieces:
            battle.add_unit(unit, Position(x, y))
        battle.configure_turn_order([source.unit_id, *(unit.unit_id for unit, _, _ in pieces if not unit.is_summon)])
        battle.start_battle()
        for unit, _, _ in pieces:
            unit.max_health = unit.current_hp = 8
            unit.current_mana, unit.base_stats.defense = 0, 4
        source.current_mana = 0
        self.assertIs(battle.current_turn_unit(), source)
        return battle, source

    def flash(self, source, dx=1):
        return self.skill(source, 'flash_slash', cells=[
            source.position.offset(dx * step, 0).to_dict() for step in range(1, 6)
        ])

    @staticmethod
    def choice(source, selected):
        return dict(type='damage_choice', unit_id=source.unit_id, target_unit_id=selected)

    @staticmethod
    def evidence(**record):
        atomic_json(Path('outcome.json'), record)

    def registered_uesugi_has_the_current_workbook_stats_and_native_actions(self):
        owner = create_hero('excel_r215', 1)
        stats = owner.base_stats
        self.assertEqual((owner.name, owner.level, owner.attribute, owner.race, owner.role),
                         ('军神。上衫', 6, '风', '人类', '剑士'))
        self.assertEqual((stats.attack, stats.defense, stats.speed, stats.attack_range, stats.mana),
                         (4, 2, 4, 1, 5))
        self.assertEqual(set(owner.skill_map()), {'fly_leap', 'pierce', 'evasion', 'flash_slash'})
        self.assertEqual([trait.name for trait in owner.traits].count('轮末穿行'), 1)

    def flash_rejects_wrong_shapes_and_packaged_sixth_square_is_a_real_landing(self):
        crossed, blocker = [create_hero('bard', 2) for _ in range(2)]
        board, owner = self.native_board((crossed, 5, 4), (blocker, 8, 5))
        flash = owner.get_skill('flash_slash')
        valid = self.flash(owner)
        invalid = {
            'four': {**valid, 'cells': valid['cells'][:-1]},
            'bent': {**valid, 'cells': [*valid['cells'][:-1], dict(x=7, y=5)]},
            'out_of_board': self.flash(owner, dx=-1),
        }
        preview = board.skill_action_entry(owner, flash)['preview']
        self.assertIn(valid['cells'], preview['selection']['patterns'])
        self.assertIn(dict(x=8, y=4), preview['secondary_cells'])
        for action in invalid.values():
            with self.assertRaises(ActionError):
                board.perform_action(action)
        collision = board.move_unit(blocker, Position(8, 4), via_skill=True, forced=True, max_distance=1)
        self.assertFalse(collision.cancelled)
        with self.assertRaises(ActionError):
            board.perform_action(valid)
        self.assertEqual((owner.position, owner.current_mana, flash.cooldown_remaining, crossed.current_hp),
                         (Position(2, 4), 0, 0, 8))
        board.move_unit(blocker, Position(8, 5), via_skill=True, forced=True, max_distance=1)
        self.play(board, valid)
        self.assertEqual((owner.position, owner.current_mana, flash.cooldown_remaining, crossed.current_hp),
                         (Position(8, 4), 0, 3, 7.5))
        self.assertEqual(blocker.current_hp, 8)
        self.evidence(rejected=list(invalid), occupied_sixth_rejected=True, actual_damage_cells=valid['cells'],
                      actual_landing=owner.position.to_dict())

    def observe_standable_terrain_vs_hard_block_and_actual_end_dash_cancellation(self):
        results = {}
        for mode in ('flash', 'ground_terrain', 'flying_terrain', 'clear_ground',
                     'flying_hard_block', 'late_cancel', 'occupied_end'):
            crossed, reserve = create_hero('bard', 2), create_hero('bard', 2)
            reserve_x, reserve_y = (8, 4) if mode == 'occupied_end' else (12, 8)
            battle, owner = self.native_board((crossed, 5, 4), (reserve, reserve_x, reserve_y))
            has_terrain = mode in ('flash', 'ground_terrain', 'flying_terrain')
            if has_terrain:
                battle.special_terrain_cells.add((4, 4))
                ordinary = dict(type='move', unit_id=owner.unit_id, x=4, y=4,
                                path=[dict(x=x, y=4) for x in (3, 4)])
                with self.assertRaises(ActionError):
                    battle.perform_action(ordinary)
            self.assertEqual(owner.position, Position(2, 4))
            if mode in ('flying_terrain', 'flying_hard_block'):
                owner.traits.append(FlyingTrait().bind(owner))
            self.assertEqual(owner.has_flying, mode in ('flying_terrain', 'flying_hard_block'))
            offered = []
            if mode == 'flash':
                self.play(battle, self.flash(owner))
            else:
                if mode == 'flying_hard_block':
                    battle.blocked_cells.add((4, 4))
                witness = CancelUesugiPassage().bind(owner)
                if mode == 'late_cancel':
                    owner.traits.append(witness)
                battle.perform_action({'type': 'end_turn'})
                prompt = battle.pending_damage_choice
                self.assertEqual(prompt['kind'], 'end_dash')
                offered = prompt['options']
                selection = '8,4' if '8,4' in offered else 'decline'
                self.play(battle, self.choice(owner, selection))
                self.assertIsNot(battle.current_turn_unit(), owner)
                self.assertIsNone(battle.pending_chain)
                self.assertEqual(witness.cancelled_attempts, int(mode == 'late_cancel'))
            results[mode] = dict(position=owner.position.to_dict(), crossed_hp=crossed.current_hp,
                                 offered_east='8,4' in offered, flying=owner.has_flying,
                                 normal_move_rejected=has_terrain, ordinary_moves=owner.normal_move_actions_used)
        self.evidence(standable_terrain=dict(x=4, y=4), outcomes=results)
        for mode, row in results.items():
            with self.subTest(mode=mode):
                success = mode in ('flash', 'flying_terrain', 'clear_ground')
                self.assertEqual(row['offered_east'], mode in ('flying_terrain', 'clear_ground', 'late_cancel'))
                self.assertEqual(row['position'], dict(x=8 if success else 2, y=4))
                self.assertEqual(row['crossed_hp'], 7.5 if mode == 'flash' else 7.75 if success else 8)
                self.assertEqual(row['ordinary_moves'], 0)

    def flash_true_evasion_can_block_sixth_without_retargeting_a_late_entrant(self):
        rows = []
        for blocks_landing in (False, True):
            evader = create_hero('excel_r168', 2)
            stayer, entrant = [create_hero('bard', 2) for _ in range(2)]
            battle, source = self.native_board((evader, 7, 4), (stayer, 5, 4), (entrant, 6, 5))
            evader.current_mana, entrant.current_mana, stayer.shields = 0.5, 1, 1
            witness = FlashLateEntry(evader, entrant).bind(source)
            source.traits.append(witness)
            command = self.flash(source)
            battle.perform_action(command)
            window = battle.pending_chain
            self.assertIsNotNone(window)
            queued = window.queued_action
            original_area = [Position(x, 4) for x in range(3, 8)]
            self.assertEqual(queued.target_cells, original_area)
            self.assertCountEqual(queued.target_unit_ids, [stayer.unit_id, evader.unit_id])
            self.assertNotIn(entrant.unit_id, window.options_by_unit)
            self.assertEqual(window.current_unit_id(), evader.unit_id)
            self.assertIn('evasion', {option.action_code for option in window.options_by_unit[evader.unit_id]})
            self.assertEqual(source.position, Position(2, 4))
            landing = Position(8, 4)
            evasion = landing if blocks_landing else Position(7, 5)
            self.play(battle, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion',
                                   **evasion.to_dict()))
            row = dict(landing_blocked=blocks_landing, initial_area=[cell.to_dict() for cell in original_area],
                       resolved_area=[cell.to_dict() for cell in queued.target_cells], first_targets=queued.target_unit_ids,
                       caster_cell=source.position.to_dict(), evader_cell=evader.position.to_dict(),
                       late_entry=witness.move, result_hp=[stayer.current_hp, evader.current_hp, entrant.current_hp],
                       remaining_shield=stayer.total_shields(), cooldown=source.get_skill('flash_slash').cooldown_remaining,
                       caster_mana=source.current_mana)
            rows.append(row)
            self.evidence(branches=rows, controlled_intervention='真实回避后，见证器用正式强制位移让另一敌军进入原第5格。')
            self.assertEqual(queued.target_cells, original_area)
            self.assertEqual(evader.position, evasion)
            self.assertEqual(evader.current_mana, 0)
            self.assertEqual(source.position, Position(2, 4) if blocks_landing else landing)
            self.assertEqual(witness.move, dict(start={'x': 6, 'y': 5}, end={'x': 7, 'y': 4}, cancelled=False))
            self.assertEqual(entrant.position, Position(7, 4))
            self.assertEqual((stayer.current_hp, stayer.total_shields()), (7.5, 0))
            self.assertEqual((evader.current_hp, entrant.current_hp, entrant.current_mana), (8, 8, 1))
            self.assertEqual((row['cooldown'], row['caster_mana'], source.normal_move_actions_used), (3, 0, 0))

    def flash_cooldown_decreases_at_each_own_end_and_reopens_on_fourth_turn(self):
        enemy, ally, reserve = (create_hero('bard', side) for side in (2, 1, 2))
        battle, source = self.native_board((enemy, 5, 4), (ally, 11, 9), (reserve, 12, 8))
        skill = source.get_skill('flash_slash')
        self.assertEqual(skill.cooldown_remaining, 0)
        self.play(battle, self.flash(source))
        self.assertEqual((source.position, source.current_mana, skill.cooldown_remaining), (Position(8, 4), 0, 3))
        history = []
        for expected in (2, 1, 0):
            battle.perform_action({'type': 'end_turn'})
            prompt = battle.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual(prompt['kind'], 'end_dash')
            self.play(battle, self.choice(source, 'decline'))
            self.assertEqual(skill.cooldown_remaining, expected)
            for other in (enemy, ally, reserve):
                self.assertIs(battle.current_turn_unit(), other)
                self.assertEqual(skill.cooldown_remaining, expected)
                self.play(battle, {'type': 'end_turn'})
                self.assertEqual(skill.cooldown_remaining, expected)
            self.assertIs(battle.current_turn_unit(), source)
            reverse = self.flash(source, dx=-1)
            history.append(dict(turn=battle.turn_number, left=skill.cooldown_remaining,
                                currently_legal=skill.can_use(battle, source, reverse)[0]))
            if expected:
                with self.assertRaises(ActionError):
                    battle.perform_action(reverse)
        self.assertEqual(history, [dict(turn=row['turn'], left=remaining, currently_legal=remaining == 0)
                                   for row, remaining in zip(history, (2, 1, 0))])
        before_hp = enemy.current_hp
        self.play(battle, self.flash(source, dx=-1))
        self.assertEqual((source.position, source.current_mana, skill.cooldown_remaining), (Position(2, 4), 0, 3))
        self.assertEqual(before_hp - enemy.current_hp, 0.5)
        self.evidence(initial_cooldown=3, true_owner_ends=history, recast_damage=before_hp - enemy.current_hp,
                      after_recast_cooldown=skill.cooldown_remaining)

    def end_dash_passes_a_two_cell_body_once_and_keeps_each_original_target_segment(self):
        body = YashaFourLegShip(2)
        shielded, friendly = create_hero('bard', 2), create_hero('bard', 1)
        battle, source = self.native_board((body, 3, 4), (shielded, 5, 4), (friendly, 6, 4))
        shielded.current_mana = 1
        witness = PassageReceipts().bind(source)
        source.traits.append(witness)
        path = [Position(x, 4) for x in range(3, 9)]
        self.assertEqual([cell for cell in path if cell in battle.unit_cells(body)], [Position(3, 4), Position(4, 4)])
        battle.perform_action({'type': 'end_turn'})
        prompt = battle.pending_damage_choice
        self.assertEqual(prompt['kind'], 'end_dash')
        self.assertIn('8,4', prompt['options'])
        self.assertNotIn('7,4', prompt['options'])
        battle.perform_action(self.choice(source, '8,4'))
        window = battle.pending_chain
        self.assertIsNotNone(window)
        queued = window.queued_action
        at_open = dict(landed=source.position.to_dict(), segment=queued.payload['segment_index'],
                       total_segments=queued.payload['segment_count'], targets=queued.target_unit_ids,
                       old_cell=[cell.to_dict() for cell in queued.target_cells], hp_before_protection=shielded.current_hp)
        self.evidence(at_open=at_open, actual_hits=witness.hits)
        self.assertEqual((source.position, source.current_mana, source.normal_move_actions_used, source.attacks_used),
                         (Position(8, 4), 0, 0, 0))
        self.assertEqual((queued.payload['segment_index'], queued.payload['segment_count']), (2, 3))
        self.assertEqual((queued.target_unit_ids, queued.target_cells), ([shielded.unit_id], [Position(5, 4)]))
        self.assertEqual(window.current_unit_id(), shielded.unit_id)
        self.assertIn('protection', {entry.action_code for entry in window.options_by_unit[shielded.unit_id]})
        self.play(battle, dict(type='chain_react', unit_id=shielded.unit_id, action_code='protection',
                               target_unit_id=shielded.unit_id))
        self.evidence(at_open=at_open, actual_hits=witness.hits,
                      hp_after=[body.current_hp, shielded.current_hp, friendly.current_hp],
                      actual_protection_cost=1 - shielded.current_mana,
                      complete_bundle=battle.current_turn_unit() is not source)
        self.assertEqual((body.current_hp, shielded.current_hp, friendly.current_hp), (7.75, 8, 7.75))
        self.assertEqual(shielded.current_mana, 0)
        self.assertEqual([(hit['target'], hit['owner'], hit['power'], hit['damage'], hit['skill']) for hit in witness.hits],
                         [(body.unit_id, 2, 3, 0.25, False), (friendly.unit_id, 1, 3, 0.25, False)])
        self.assertIsNot(battle.current_turn_unit(), source)
