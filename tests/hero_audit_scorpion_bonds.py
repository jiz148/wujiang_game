"""R174 receives an actual temporary leap from the team Fish bond."""

from pathlib import Path
import random
from types import SimpleNamespace

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class ScorpionBondsAudit(MirrorCommonAudit):
    def fish_bond_grants_one_free_leap_at_the_real_turn_start(self):
        actor = create_hero('excel_r174', 1)
        blocker, enemy, witness = [create_hero('elite_soldier', side) for side in (1, 2, 2)]
        sponsors = [create_hero(code, 1) for code in ('excel_r040', 'excel_r070', 'excel_r320')]
        pieces = [(actor, 5, 5), (blocker, 6, 5), (enemy, 9, 5), (witness, 11, 5)]
        pieces.extend((fish, 13, 3 + 2 * index) for index, fish in enumerate(sponsors))
        board = self.make_board(pieces, (witness, actor))
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                for unit in sponsors}
        roster = [SimpleNamespace(code=unit.hero_code) for unit in sponsors]

        def bond(pieces):
            return next(entry for entry in synergy_counts(pieces, tags)
                        if (entry['category'], entry['name']) == ('race', '鱼人'))

        active = bond(roster)
        self.assertEqual((bond(roster[:2])['tier'], active['tier'], actor.race), (0, 1, '虫人'))
        field = SynergyField({1: [active]})
        board.add_field_effect(field)
        field.apply_initial(board)
        board.add_field_effect(SimpleGlobalWeatherEffect('沙尘'), source=actor)
        board.blocked_cells.update((x, y) for x in range(4, 10) for y in (4, 6))
        board.blocked_cells.add((4, 5))
        actor.current_mana, enemy.current_hp, enemy.current_mana = 0, 0.25, 0
        code = 'chess_synergy_leap'
        leap = self.skill(actor, code, x=8, y=5)
        self.assertNotIn(code, actor.skill_map())
        random.seed(2)
        self.advance(board, actor)
        self.assertNotIn(code, actor.skill_map())
        with self.assertRaises(core.ActionError):
            board.perform_action(leap)

        random.seed(1)
        self.advance(board, actor)
        self.assertIn(code, actor.skill_map())
        self.assertNotIn(code, witness.skill_map())
        with self.assertRaises(core.ActionError):
            board.perform_action(dict(type='move', unit_id=actor.unit_id, x=8, y=5))
        self.assertFalse(actor.get_skill('fly_leap').can_use(board, actor)[0])
        self.save_board(board, actor, '三个鱼人实际激活，虫人收到零魔飞跃，跨友军后取得击破机会',
                        fish_roll_seed=1, missed_roll_seed=2, sponsors=[unit.hero_code for unit in sponsors])

        def resolve(world, declared, choose_followup):
            owner, ally = (world.get_unit(unit.unit_id) for unit in (actor, blocker))
            self.assertEqual((declared.get('skill_code'), declared.get('x'), declared.get('y')), (code, 8, 5))
            self.play(world, declared)
            granted = owner.get_skill(code)
            self.assertEqual((owner.position, ally.position, owner.current_mana),
                             (core.Position(8, 5), core.Position(6, 5), 0))
            self.assertEqual((granted.uses_this_turn, owner.get_skill('fly_leap').uses_this_turn), (1, 0))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(owner, code, x=5, y=5))
            followup = choose_followup(world)
            self.assertEqual((followup.get('type'), followup.get('target_unit_id')), ('attack', enemy.unit_id))
            self.play(world, followup)
            self.assertNotIn(enemy.unit_id, world.units)
            self.advance(world, world.get_unit(witness.unit_id))
            self.assertNotIn(code, owner.skill_map())
            return dict(leap=declared, followup=followup, mana=owner.current_mana)

        def standard(world):
            return ai.choose_turn_bundle_action(world, list(world.current_turn_bundle_units()), 'standard')[0]

        attack = dict(type='attack', unit_id=actor.unit_id, target_unit_id=enemy.unit_id)
        manual = resolve(board, leap, lambda _world: attack)
        world = self.restore()
        choice = standard(world)
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=choice, hit_seed=1, miss_seed=2))
        result = resolve(world, choice, standard)
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=result, hit_seed=1, miss_seed=2))
