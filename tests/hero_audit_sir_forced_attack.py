"""S先生 may turn a legal ordinary attack against the controlled unit's side."""

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class SirForcedAttack(GreatGodChoices):
    def standard_orders_helpful_attack(self):
        sir, striker, casualty = (create_hero(code, side) for code, side in (
            ('excel_r159', 1), ('elite_soldier', 2), ('bard', 2)))
        battle = core.Battle(width=16, height=16)
        for unit, x, y in [(sir, 1, 1), (striker, 5, 5), (casualty, 6, 5)]:
            battle.add_unit(unit, core.Position(x, y))
        for index in range(27):
            ally = create_hero('elite_soldier', 1)
            battle.add_unit(ally, core.Position(1 + index % 13, 12 + index // 13))
        battle.configure_turn_order([unit.unit_id for unit in (sir, striker, casualty)])
        battle.start_battle()
        striker.base_stats.attack = 8
        casualty.current_hp = 0.125
        striker.cannot_move = casualty.cannot_move = True
        striker.cannot_use_skills = casualty.cannot_use_skills = True
        casualty.cannot_attack = True
        for code in ('r159_guidance', 'r159_story_break'):
            skill = sir.get_skill(code)
            skill.sync_turn_scope(battle)
            skill.uses_this_turn = skill.max_uses_per_turn
        sir.normal_move_actions_used = sir.normal_move_actions_per_turn()
        sir.attacks_used = sir.attack_actions_per_turn()
        skill = sir.get_skill('r159_coincidence')
        self.assertFalse(any(action.get('type') == 'attack' and action.get('target_unit_id') == target.unit_id
                             for target, action, _ in skill.choices(battle, sir)))
        inner = dict(type='attack', unit_id=striker.unit_id, target_unit_id=casualty.unit_id)
        matching = next(action for target, action, _ in skill.choices(battle, sir)
                        if target is striker and action.get('target_unit_id') == casualty.unit_id)
        self.assertEqual(matching['type'], 'attack')
        order = dict(type='skill', unit_id=sir.unit_id, skill_code=skill.code,
                     target_unit_id=striker.unit_id, option_code=skill.option_code(matching))

        def play(board, action):
            source = board.get_unit(sir.unit_id)
            actual = board.get_unit(striker.unit_id)
            ruled, chosen = source.get_skill(skill.code).selected(board, source, action)
            self.assertIs(ruled, actual)
            self.assertEqual(chosen['type'], 'attack')
            victim_id = chosen['target_unit_id']
            self.assertEqual(victim_id, casualty.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertNotIn(victim_id, board.units)
            self.assertEqual(actual.attacks_used, 1)
            return dict(actual_target_removed=True, attack_uses=1)

        self.compare(battle, sir, '只有强制高攻敌将普通攻击其残血同伴能立刻去掉一名敌人',
                     order, play)
