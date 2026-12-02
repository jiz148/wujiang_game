"""Formal R163 scenes for the registered common skills and the full turn input."""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FamalCommonAudit(GreatGodChoices):
    def ready_board(self, actor, locations, order):
        battle = self.make_board(locations, order)
        self.assertIsNotNone(battle.pending_damage_choice)
        battle.perform_action(dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='4,4,4'))
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertIsNone(battle.pending_damage_choice)
        return battle

    @staticmethod
    def skill(actor, code, **payload):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=code, **payload)

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def full_turn_opportunity(self):
        actor, ally, enemy = (create_hero(code, side) for code, side in
                            (('excel_r163', 1), ('elite_soldier', 1), ('bard', 2)))
        ally.current_mana = 0
        battle = self.ready_board(actor, [(actor, 5, 5), (ally, 5, 3), (enemy, 6, 5)], (actor, enemy, ally))
        self.assertEqual((len(battle.all_units()), actor.current_mana, actor.has_flying), (30, 5, True))
        self.assertEqual(set(actor.skill_map()), {
            'large_mana_drain', 'add_mana', 'famal_antler', 'dragon_breath',
            'knockback', 'shensu', 'famal_giant_form',
        })
        permitted = {code for code, skill in actor.skill_map().items() if skill.can_use(battle, actor)[0]}
        self.assertEqual(permitted, set(actor.skill_map()) - {'knockback'})
        self.save_board(battle, actor, '法玛尔已正式分配4攻4守4范，六主动可用，有相邻敌军和缺魔友军')

    def drain_at_expanded_range_and_add_mana(self):
        actor, ally, far, too_far = (create_hero(code, side) for code, side in
                                   (('excel_r163', 1), ('elite_soldier', 1), ('bard', 2), ('bard', 2)))
        battle = self.ready_board(actor, [(actor, 4, 5), (ally, 4, 2), (far, 9, 5), (too_far, 10, 5)],
                                   (actor, far, ally, too_far))
        ally.current_mana, far.current_mana, too_far.current_mana = 1, 1.5, 2
        cast_far = self.skill(actor, 'large_mana_drain', target_unit_id=far.unit_id)
        cast_too_far = self.skill(actor, 'large_mana_drain', target_unit_id=too_far.unit_id)
        self.assertTrue(actor.allow_unbounded_mana)
        self.assertEqual((actor.targeting_range(), actor.current_mana), (4, 5))
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast_too_far)
        self.assertEqual((actor.current_mana, too_far.current_mana), (5, 2))
        hp = far.current_hp
        self.play(battle, cast_far)
        self.assertEqual((actor.current_mana, actor.max_mana(), far.current_mana, far.current_hp), (6, 6, 0.5, hp))
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast_far)
        self.assertEqual((far.current_mana, actor.get_skill('large_mana_drain').uses_this_turn), (0.5, 1))
        support = self.skill(actor, 'add_mana', target_unit_id=ally.unit_id)
        self.play(battle, support)
        self.assertEqual((actor.current_mana, ally.current_mana), (5, 2))
        self.advance(battle, actor)
        far_mana = far.current_mana
        far.shields = 1
        self.play(battle, cast_far)
        self.assertEqual((actor.current_mana, far.current_mana, far.total_shields(), far.current_hp), (5, far_mana, 0, hp))
        atomic_json(Path('outcome.json'), dict(drain=cast_far, rejected=cast_too_far, support=support,
                    upper_seen=6, actor_after=actor.current_mana, ally_after=ally.current_mana,
                    target_after=far.current_mana, shield_after=far.total_shields()))

    def dragon_breath_prefers_two_adjacent_targets(self):
        actor, first, second, far = (create_hero(code, side) for code, side in
                                    (('excel_r163', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('elite_soldier', 2)))
        battle = self.ready_board(actor, [(actor, 5, 5), (first, 6, 5), (second, 6, 6), (far, 9, 6)],
                                  (actor, first, second, far))
        for target in (first, second):
            target.current_hp = 0.25
        far_hp = far.current_hp
        # Put the stronger zero-mana area skill on cooldown on an empty west
        # square and leave two mana for the near Breath.
        empty = [dict(x=x, y=y) for x in (2, 3) for y in (4, 5)]
        self.play(battle, self.skill(actor, 'famal_antler', cells=empty))
        actor.current_mana = 2
        breath = actor.get_skill('dragon_breath')
        chosen = next(cells for cells in breath.patterns(battle, actor)
                      if first.position in cells and second.position in cells)
        control = self.skill(actor, breath.code, cells=[cell.to_dict() for cell in chosen])

        def settle(board, action):
            source = board.get_unit(actor.unit_id)
            mana = source.current_mana
            self.apply_breath(board, action, first.unit_id, second.unit_id)
            self.assertEqual((source.current_mana, board.get_unit(far.unit_id).current_hp), (mana - 2, far_hp))
            return dict(mana=source.current_mana, defeated=[first.unit_id, second.unit_id], outside_hp=far_hp)

        self.compare(battle, actor, '相邻两残血及远处未受影响目标，鹿角已使用，龙息可同次双杀', control, settle)

    def apply_breath(self, board, action, first, second):
        declared = board.build_queued_action(action)
        self.assertCountEqual(declared.target_unit_ids, (first, second))
        self.play(board, action)
        self.assertTrue(all(target not in board.units for target in (first, second)))
