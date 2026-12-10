"""R205 official AI opportunity while the public die's second placement is pending."""

import random

from hero_audit_magic_dragon_choices import MagicDragonChoices, Position
from wujiang.tactical.heroes.magic_dragon import DragonPlushAura
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai


class MagicDragonPlacementWindow(MagicDragonChoices):
    def standard_places_second_child_from_the_public_die_window(self):
        owner = create_hero('excel_r205', 1)
        friend = create_hero('bard', 1)
        enemy = create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (friend, 6, 5), (enemy, 9, 5)], (owner, enemy, friend))
        owner.current_mana = 0
        random.seed(1)  # Two on the actual public d6.
        board.perform_action(self.skill(owner, 'dragon_plush'))
        first = dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id='6,6')
        board.perform_action(first)
        prompt = board.pending_damage_choice
        self.assertEqual((prompt['kind'], prompt['choice_context']['earlier_plush_cells']),
                         ('required_placement', [dict(x=6, y=6)]))
        self.assertIn('6,4', prompt['options'])
        self.assertNotIn('6,6', prompt['options'])
        self.save_board(board, owner, '公开掷2后已提交第一次落格，记录同一真实第二落格窗口的正式标准选招。')

        def finish(world, command):
            before = len(world.units)
            self.assertEqual((command['type'], command['unit_id'], command['target_unit_id']),
                             ('damage_choice', owner.unit_id, '6,4'))
            world.perform_action(command)
            self.settle(world)
            foe = world.get_unit(enemy.unit_id)
            auras = [effect for effect in world.field_effects if isinstance(effect, DragonPlushAura)]
            cells = sorted((effect.plush(world).position for effect in auras), key=lambda cell: cell.y)
            self.assertEqual((len(world.units) - before, cells), (2, [Position(6, 4), Position(6, 6)]))
            self.assertTrue(all(effect.covers(world, foe) for effect in auras))
            self.assertIsNone(world.pending_damage_choice)
            return [cell.to_dict() for cell in cells]

        hand = first | {'target_unit_id': '6,4'}
        expected = finish(board, hand)
        trial = self.restore()
        selected = ai.choose_damage_choice_action(trial)
        actual = finish(trial, selected)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, standard=selected, options=prompt['options'], summoned_cells=actual)
