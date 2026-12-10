"""R069 machine gun: approved omission of the surviving movement position value."""

from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_moon_beast_common import MoonBeastCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import MachineGunSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MoonGunPositionAudit(MoonBeastCommonAudit):
    @staticmethod
    def line(payload):
        return sorted((point['x'], point['y']) for point in payload.get('cells', ()))

    def tied_machine_gun_hits_can_change_rays_when_surviving_movement_is_not_valued(self):
        owner = create_hero('excel_r069', 1)
        left_rescue, right_rescue = (create_hero('excel_r074', 2) for _ in range(2))
        left_hurt, right_hurt = (create_hero('bard', 2) for _ in range(2))
        rescue_source = create_hero('excel_r295', 2)
        board = self.make_board(
            [(owner, 7, 6), (left_rescue, 6, 5), (right_rescue, 8, 7),
             (left_hurt, 4, 5), (right_hurt, 10, 7), (rescue_source, 13, 2)],
            (owner, right_rescue, left_rescue, left_hurt, right_hurt, rescue_source),
        )
        owner.max_health = owner.current_hp = 20
        owner.current_mana = 0
        owner.attacks_used = owner.attack_actions_per_turn()
        owner.cannot_move = True
        for code in ('moon_pulse', 'moon_flash'):
            skill = owner.get_skill(code)
            skill.sync_turn_scope(board)
            skill.uses_this_turn = skill.max_uses_per_turn
        for unit in (left_rescue, right_rescue, left_hurt, right_hurt):
            unit.base_stats.speed, unit.base_stats.attack_range, unit.base_stats.defense = 1, 1, 0
        for unit in (left_rescue, right_rescue):
            unit.max_health = unit.current_hp = 0.25
            unit.current_mana = unit.max_mana()
            self.assertLessEqual(unit.level, 2)
            self.assertTrue(board.unit_target_in_range_and_line(unit, owner, unit.targeting_range()))
        for unit in (left_hurt, right_hurt):
            unit.max_health = unit.current_hp = 12
        left_rescue.base_stats.attack, right_rescue.base_stats.attack = 0, 12
        self.assertTrue(any(effect.owner_id == rescue_source.unit_id for effect in board.field_effects
                            if type(effect).__name__ == 'GinaRescueField'))

        lines = dict(left=self.cells((4, 5), (5, 5), (6, 5)),
                     right=self.cells((8, 7), (9, 7), (10, 7)))
        actions = {label: self.skill(owner, 'machine_gun', cells=cells) for label, cells in lines.items()}
        keys = {label: self.line(action) for label, action in actions.items()}
        targets = {'left': (left_rescue, left_hurt), 'right': (right_rescue, right_hurt)}
        self.save_board(board, owner, '本轮其他主动技已用。两条机枪同伤同盾，只有右线移离可下轮普攻的高攻敌人',
                        seed=self.audit_spec['seed'])
        receipt = dict(requested_units=30, actual_units=len(board.all_units()), seed=self.audit_spec['seed'],
                       left=actions['left'], right=actions['right'])

        def settle_shot(world, action, side):
            actor = world.get_unit(owner.unit_id)
            rescued, hit = (world.get_unit(unit.unit_id) for unit in targets[side])
            other_side = 'right' if side == 'left' else 'left'
            untouched = [world.get_unit(unit.unit_id) for unit in targets[other_side]]
            def state(unit):
                return (unit.position.to_dict(), unit.current_hp, unit.current_mana, unit.total_shields(), unit.alive)
            before = state(rescued), state(hit)
            outside = [state(unit) for unit in untouched]
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids,
                                  [rescued.unit_id, hit.unit_id])
            self.play(world, action)
            self.assertNotEqual(rescued.position.to_dict(), before[0][0])
            self.assertEqual(state(rescued)[1:], before[0][1:])
            self.assertEqual(state(hit)[0], before[1][0])
            self.assertEqual(state(hit)[2:], before[1][2:])
            self.assertEqual([state(unit) for unit in untouched], outside)
            self.assertGreater(world.distance_between_units(actor, rescued),
                               rescued.normal_move_distance() + rescued.targeting_range())
            self.assertEqual((actor.current_mana, actor.get_skill('machine_gun').uses_this_turn), (0, 1))
            hp_lost = [before[0][1] - rescued.current_hp, before[1][1] - hit.current_hp]
            self.assertEqual(hp_lost[0], 0)
            self.assertGreater(hp_lost[1], 0)
            return dict(rescued_unit=rescued.unit_id, origin=before[0][0], landing=rescued.position.to_dict(),
                        health_loss=hp_lost, shield_loss=[0, 0],
                        next_attack_distance=world.distance_between_units(actor, rescued))

        for label, world in (('left', board), ('right', self.restore())):
            receipt['manual_' + label] = settle_shot(world, actions[label], label)
            endangered = world.get_unit(owner.unit_id)
            strong = world.get_unit(right_rescue.unit_id)
            self.advance(world, strong)
            counter = self.attack(strong, endangered)
            hp = endangered.current_hp
            if label == 'left':
                self.play(world, counter)
                self.assertLess(endangered.current_hp, hp)
            else:
                with self.assertRaises(core.ActionError):
                    world.perform_action(counter)
                self.assertEqual(endangered.current_hp, hp)
            receipt['manual_' + label]['owner_hp_after_attempted_counter'] = endangered.current_hp
            atomic_json(Path('outcome.json'), receipt)
        self.assertEqual(receipt['manual_left']['health_loss'], receipt['manual_right']['health_loss'])

        original_builder = ai.build_skill_candidates

        def inspect(full_position):
            world = self.restore()
            actor = world.get_unit(owner.unit_id)
            scores = []

            def observe(battle, unit, action, profile, *, instant_only):
                found = original_builder(battle, unit, action, profile, instant_only=instant_only)
                if unit.unit_id == actor.unit_id and action.get('code') == 'machine_gun':
                    scores.extend(dict(cells=self.line(entry.payload), score=entry.score) for entry in found)
                return found

            with patch.object(MachineGunSkill, 'ai_omit_surviving_displacement_value', not full_position), \
                    patch.object(ai, 'build_skill_candidates', side_effect=observe):
                wall, cpu = perf_counter(), process_time()
                selected, _ = ai.choose_turn_bundle_action(world, list(world.current_turn_bundle_units()), 'standard')
                times = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            label = 'full_position' if full_position else 'simplified'
            receipt[label] = dict(selection=selected, gun_candidates=scores, chosen_wall_cpu_ms=times)
            atomic_json(Path('outcome.json'), receipt)
            self.assertEqual(selected.get('skill_code'), 'machine_gun')
            ranked = {tuple(entry['cells']): entry['score'] for entry in scores}
            left_score, right_score = (ranked[tuple(keys[name])] for name in ('left', 'right'))
            if full_position:
                self.assertGreater(right_score, left_score)
            else:
                self.assertAlmostEqual(right_score, left_score, places=6)
            expected = 'right' if full_position else 'left'
            self.assertEqual(self.line(selected), keys[expected])
            receipt[label]['settlement'] = settle_shot(world, selected, expected)
            atomic_json(Path('outcome.json'), receipt)

        self.assertTrue(getattr(owner.get_skill('machine_gun'), 'ai_omit_surviving_displacement_value', False))
        inspect(full_position=True)
        inspect(full_position=False)
