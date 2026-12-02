"""Formal full-standard choices for R188's global weather and periodic beam."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class JelaSanctuaryAudit(MirrorCommonAudit):
    sky = 'sky_sanctuary'
    blast = 'vitality_blast'
    weather = '天空圣域'

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def ray(self, actor, cells):
        return self.skill(actor, self.blast, cells=[cell.to_dict() for cell in cells])

    def standard(self, board):
        rng = random.getstate(), board.chess_rng.getstate()
        selected, _ = ai.choose_turn_bundle_action(board, board.current_turn_bundle_units(), 'standard')
        self.assertEqual((random.getstate(), board.chess_rng.getstate()), rng)
        return selected

    def assert_sky(self, board, owner, action):
        before = owner.current_mana
        self.play(board, action)
        fields = [effect for effect in board.field_effects if getattr(effect, 'global_weather', False)
                  and board.canonical_weather_name(getattr(effect, 'weather_name', '')) == self.weather]
        self.assertEqual(len(fields), 1)
        self.assertEqual((fields[0].duration, fields[0].weather_owner_player_ids), (None, {owner.player_id}))
        self.assertEqual((owner.current_mana, owner.max_mana(), owner.get_skill(self.sky).uses_this_battle), (before, 6, 1))
        self.assertTrue(board.unit_in_weather('天空的圣域', owner))
        with self.assertRaises(core.ActionError):
            board.perform_action(action)

    def front_board(self):
        actor = create_hero('excel_r188', 1)
        first, second, outside, north = (create_hero('elite_soldier', 2) for _ in range(4))
        pieces = [(actor, 3, 5), (first, 7, 5), (second, 8, 5), (outside, 9, 5), (north, 3, 9)]
        board = self.make_board(pieces, (actor, outside, north, first, second))
        actor.current_mana, actor.cannot_move = 0, True
        for enemy in (first, second):
            enemy.current_hp, enemy.base_stats.defense = 0.75, 2
        for witness in (outside, north):
            witness.current_hp = witness.max_health = 3
            witness.base_stats.defense = 2
        east = [core.Position(x, 5) for x in range(4, 9)]
        return board, actor, (first, second, outside, north), self.ray(actor, east)

    def blast_front(self, world, actor, bodies, action):
        owner, first, second, outside, north = (world.get_unit(unit.unit_id) for unit in (actor, *bodies))
        before = owner.current_mana
        queued = world.build_queued_action(action)
        self.assertEqual({(cell['x'], cell['y']) for cell in action['cells']}, {(x, 5) for x in range(4, 9)})
        self.assertCountEqual(queued.target_unit_ids, [first.unit_id, second.unit_id])
        self.play(world, action)
        skill = owner.get_skill(self.blast)
        self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
        self.assertEqual((outside.current_hp, north.current_hp), (3, 3))
        self.assertEqual((owner.current_mana, skill.cooldown_remaining, skill.uses_this_battle), (before, 2, 1))
        return dict(action=action, destroyed=[first.unit_id, second.unit_id], outside_hp=outside.current_hp,
                    north_hp=north.current_hp, mana=owner.current_mana, cooldown=skill.cooldown_remaining)

    def standard_casts_sanctuary_to_unlock_a_real_five_cell_kill(self):
        board, actor, bodies, beam = self.front_board()
        cast = self.skill(actor, self.sky)
        self.assertFalse(board.unit_in_weather(self.weather, actor))
        self.assertFalse(board.attack_target_allowed(actor, bodies[0])[0])
        self.save_board(board, actor, '30单位，0魔，范外第4/5格两敌可被实际爆破击破。无圣域时正式声明被拒。')
        dry = self.restore()
        with self.assertRaises(core.ActionError):
            dry.perform_action(beam)
        self.assertEqual([dry.get_unit(u.unit_id).current_hp for u in bodies[:2]], [0.75, 0.75])

        self.assert_sky(board, actor, cast)
        hand = self.blast_front(board, actor, bodies, beam)
        standard = self.restore()
        owner = standard.get_unit(actor.unit_id)
        selected = self.standard(standard)
        outcome = dict(manual=hand, standard_weather=selected)
        atomic_json(Path('outcome.json'), outcome)
        self.assertEqual({key: (selected or {}).get(key) for key in cast}, cast)
        self.assert_sky(standard, owner, selected)
        next_choice = self.standard(standard)
        outcome['standard_blast'] = next_choice
        atomic_json(Path('outcome.json'), outcome)
        self.assertEqual((next_choice or {}).get('skill_code'), self.blast)
        actual = self.blast_front(standard, actor, bodies, next_choice)
        self.assertEqual((actual['destroyed'], actual['outside_hp'], actual['mana']), (hand['destroyed'], 3, 0))
        outcome['standard_result'] = actual
        atomic_json(Path('outcome.json'), outcome)

    def standard_keeps_sanctuary_when_it_would_save_the_enemy_angel(self):
        actor, rival, striker = (create_hero(code, side) for code, side in (
            ('excel_r188', 1), ('excel_r188', 2), ('excel_r138', 1)))
        board = self.make_board([(actor, 2, 1), (rival, 14, 5), (striker, 12, 5)], (actor, rival, striker))
        actor.current_mana, actor.cannot_move = 0, True
        rival.current_hp, rival.current_mana = 0.25, 0
        striker.current_mana, striker.base_stats.attack = 1.5, 8
        cast = self.skill(actor, self.sky)
        strike = self.skill(striker, 'pierce', cells=[dict(x=x, y=5) for x in (13, 14)])
        self.assertGreater(board.distance_between_units(actor, rival), 5)
        self.save_board(board, actor, '30单位，洁拉未接战。开圣域会给远处敌方天使补给并免疫已准备的盟友明确破魔的致命穿刺。')

        def real_incoming(world):
            angel, ally = (world.get_unit(unit.unit_id) for unit in (rival, striker))
            if world.current_turn_unit() is not angel:
                self.advance(world, angel)
            before = (angel.current_hp, angel.current_mana, angel.max_mana())
            self.advance(world, ally)
            queued = world.build_queued_action(strike)
            self.assertEqual((queued.target_unit_ids, queued.payload['ignore_shield'],
                              queued.payload['half_ignore_shield']), ([angel.unit_id], True, False))
            self.play(world, strike)
            result = world.units.get(angel.unit_id)
            return dict(target_before=list(before), paid=ally.current_mana,
                        hp=result.current_hp if result is not None else 0, destroyed=result is None)

        dry = real_incoming(self.restore())
        self.assertEqual(dry, dict(target_before=[0.25, 0, 5], paid=0, hp=0, destroyed=True))
        self.assert_sky(board, actor, cast)
        wet = real_incoming(board)
        self.assertEqual(wet, dict(target_before=[0.5, 1, 6], paid=0, hp=0.5, destroyed=False))
        standard = self.restore()
        owner = standard.get_unit(actor.unit_id)
        selected = self.standard(standard)
        outcome = dict(standard_choice=selected, weather=wet, no_weather=dry)
        atomic_json(Path('outcome.json'), outcome)
        self.assertIsNotNone(selected)
        self.assertNotEqual(selected.get('skill_code'), self.sky)
        self.play(standard, selected)
        self.assertFalse(standard.has_weather(self.weather))
        self.assertEqual(owner.get_skill(self.sky).uses_this_battle, 0)
        actual = real_incoming(standard)
        self.assertEqual(actual, dry)
        outcome['standard_result'] = actual
        atomic_json(Path('outcome.json'), outcome)

    def standard_blast_reaches_two_targets_and_reopens_after_two_owner_ends(self):
        board, actor, bodies, beam = self.front_board()
        self.assert_sky(board, actor, self.skill(actor, self.sky))
        cut = self.ray(actor, [core.Position(x, 5) for x in range(4, 8)])
        with self.assertRaises(core.ActionError):
            board.perform_action(cut)
        self.save_board(board, actor, '30单位，已正式开圣域。5格东线双敌，第6格不命中；不足五格的伪裁边被拒。')
        hand = self.blast_front(board, actor, bodies, beam)
        standard = self.restore()
        owner, outside, north = (standard.get_unit(unit.unit_id) for unit in (actor, bodies[2], bodies[3]))
        selected = self.standard(standard)
        outcome = dict(manual=hand, standard_choice=selected)
        atomic_json(Path('outcome.json'), outcome)
        self.assertEqual((selected or {}).get('skill_code'), self.blast)
        actual = self.blast_front(standard, actor, bodies, selected)
        skill = owner.get_skill(self.blast)
        closer = self.ray(owner, [core.Position(3, y) for y in range(6, 11)])
        with self.assertRaises(core.ActionError):
            standard.perform_action(closer)
        self.advance(standard, outside)
        self.assertEqual((skill.cooldown_remaining, north.current_hp), (1, 3))
        self.advance(standard, owner)
        self.assertEqual((skill.cooldown_remaining, owner.current_mana), (1, 1))
        with self.assertRaises(core.ActionError):
            standard.perform_action(closer)
        self.advance(standard, outside)
        self.assertEqual(skill.cooldown_remaining, 0)
        self.advance(standard, owner)
        self.assertEqual(owner.current_mana, 2)
        self.play(standard, closer)
        self.assertEqual((north.current_hp, owner.current_mana, skill.cooldown_remaining, skill.uses_this_battle),
                         (2, 2, 2, 2))
        outcome.update(standard_result=actual, recast=closer, north_hp=north.current_hp, recast_mana=owner.current_mana)
        atomic_json(Path('outcome.json'), outcome)
