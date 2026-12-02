"""R159 Guidance, the spell-only trait, and a retained thirty-unit board."""

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class SirGuidanceAudit(GreatGodChoices):
    guide_code = 'r159_guidance'

    @classmethod
    def guide(cls, actor, target, x, y):
        return dict(type='skill', unit_id=actor.unit_id, skill_code=cls.guide_code,
                    target_unit_id=target.unit_id, x=x, y=y)

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def guide_limits_and_spell_only(self):
        sir, ally, distant, guard = (create_hero(code, side) for code, side in (
            ('excel_r159', 1), ('bard', 1), ('excel_r158', 2), ('excel_r158', 2)))
        battle = self.make_board([(sir, 2, 2), (ally, 6, 6), (distant, 11, 5), (guard, 4, 2)],
                                 (sir, distant, ally, guard))
        distant.magic_immunity = True
        distant.shields, distant.current_mana = 1, 2
        guard.current_mana = 2
        shield = distant.get_skill('protection')
        self.assertGreater(battle.distance_between_units(sir, distant), sir.targeting_range())
        skill = sir.get_skill(self.guide_code)
        hp = distant.current_hp
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.guide(sir, distant, 5, 5))
        self.assertEqual(skill.uses_this_turn, 0)
        battle.perform_action(self.guide(sir, distant, 6, 5))
        self.assertIsNone(battle.pending_chain)
        self.assertEqual((distant.position, distant.total_shields(), distant.current_hp,
                          distant.current_mana, shield.uses_this_turn), (core.Position(6, 5), 0, hp, 2, 0))
        self.assertEqual((sir.current_mana, skill.uses_this_turn), (0, 1))
        self.play(battle, self.guide(sir, ally, 6, 2))
        self.assertEqual(ally.position, core.Position(6, 2))
        self.play(battle, self.guide(sir, sir, 3, 2))
        self.assertEqual((sir.position, sir.current_mana, skill.uses_this_turn), (core.Position(3, 2), 0, 3))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.guide(sir, ally, 7, 2))
        self.assertEqual((ally.position, skill.uses_this_turn), (core.Position(6, 2), 3))

        battle.perform_action(dict(type='attack', unit_id=sir.unit_id, target_unit_id=guard.unit_id))
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), guard.unit_id)
        self.assertIn('protection', {option['action_code'] for option in battle.reaction_snapshot_for(guard)['actions']})
        self.play(battle, dict(type='chain_react', unit_id=guard.unit_id, action_code='protection',
                               target_unit_id=guard.unit_id))
        self.assertEqual(guard.current_mana, 1)
        self.advance(battle, sir)
        self.play(battle, self.guide(sir, ally, 7, 2))
        self.assertEqual((ally.position, skill.uses_this_turn), (core.Position(7, 2), 1))

    def hidden_landing_rechecked(self):
        sir, target, hidden = (create_hero(code, side) for code, side in (
            ('excel_r159', 1), ('bard', 2), ('dark_human', 2)))
        battle = self.make_board([(sir, 3, 3), (target, 5, 3), (hidden, 7, 3)],
                                 (hidden, sir, target))
        self.play(battle, dict(type='skill', unit_id=hidden.unit_id, skill_code='stealth'))
        self.play(battle, {'type': 'end_turn'})
        self.assertTrue(hidden.is_stealthed())
        skill = sir.get_skill(self.guide_code)
        selection = skill.preview(battle, sir)
        self.assertNotIn(hidden.unit_id, selection['target_unit_ids'])
        choice = next(item for item in selection['selection']['candidates'] if item['id'] == target.unit_id)
        self.assertIn(dict(x=7, y=3), choice['cells'])
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.guide(sir, hidden, 8, 3))
        self.play(battle, self.guide(sir, target, 7, 3))
        self.assertEqual((target.position, hidden.position, skill.uses_this_turn),
                         (core.Position(5, 3), core.Position(7, 3), 1))
        self.play(battle, self.guide(sir, target, 8, 3))
        self.assertEqual((target.position, skill.uses_this_turn), (core.Position(8, 3), 2))

    def pressure_opportunity(self):
        sir, threat = create_hero('excel_r159', 1), create_hero('excel_r158', 2)
        battle = self.make_board([(sir, 4, 4), (threat, 5, 4)], (sir, threat))
        open_cells = {cell for unit in battle.all_units() for cell in battle.unit_cells(unit)}
        open_cells.update(core.Position(x, y) for x, y in [(3, 4), (4, 5), (6, 4), (10, 4), (10, 5)])
        battle.blocked_cells = {(x, y) for y in range(battle.height) for x in range(battle.width)
                                if core.Position(x, y) not in open_cells}
        self.assertEqual(len(battle.all_units()), 30)
        self.assertIs(battle.current_turn_unit(), sir)
        self.assertEqual(set(sir.skill_map()), {'r159_coincidence', 'r159_substitute',
                                               self.guide_code, 'r159_story_break'})
        self.assertIsNone(battle.pending_chain)
        self.assertTrue(sir.get_skill(self.guide_code).can_use(battle, sir, self.guide(sir, threat, 10, 4))[0])
        self.save_board(battle, sir, '30单位地形局，前线有合法指引落点，三项主动均可参与标准AI完整选招')

    def guidance_keeps_threat_away(self):
        sir, threat = create_hero('excel_r159', 1), create_hero('excel_r158', 2)
        battle = self.make_board([(sir, 4, 4), (threat, 5, 4)], (sir, threat))
        open_cells = {cell for unit in battle.all_units() for cell in battle.unit_cells(unit)}
        open_cells.update(core.Position(x, y) for x, y in [(3, 4), (4, 5), (6, 4), (10, 4), (10, 5)])
        battle.blocked_cells = {(x, y) for y in range(battle.height) for x in range(battle.width)
                                if core.Position(x, y) not in open_cells}
        threat.magic_immunity = True
        threat.shields = 1
        expected_hp = threat.current_hp
        for name in ('r159_coincidence', 'r159_story_break'):
            other = sir.get_skill(name)
            other.sync_turn_scope(battle)
            other.uses_this_turn = 1
        sir.attacks_used = sir.attack_actions_per_turn()
        sir.normal_move_actions_used = sir.normal_move_actions_per_turn()
        move = self.guide(sir, threat, 10, 4)

        def play(board, action):
            source, victim = board.get_unit(sir.unit_id), board.get_unit(threat.unit_id)
            self.assertEqual(action['target_unit_id'], victim.unit_id)
            board.perform_action(action)
            self.assertIsNone(board.pending_chain)
            self.assertEqual((victim.current_hp, victim.total_shields(), source.current_mana), (expected_hp, 0, 0))
            self.assertEqual(board.distance_between_units(source, victim), 6)
            self.assertEqual(source.get_skill(self.guide_code).uses_this_turn, 1)
            return dict(target=victim.unit_id, distance=6, shields=0, hp=expected_hp)

        self.compare(battle, sir, '30单位地形局，保有指引机会。手动与完整标准AI均将有盾魔免敌将送出当前接战带',
                     move, play)
