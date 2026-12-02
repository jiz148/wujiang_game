"""R184 unrestricted native standard choice with all three active skills available."""

from pathlib import Path

from hero_audit_ashigaru_gather import AshigaruGatherAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class AshigaruFullAudit(AshigaruGatherAudit):
    def all_three_skills_compete_with_a_real_immediate_attack(self):
        actor, friend, archer, threat = [create_hero(code, side) for code, side in (
            ('excel_r184', 1), ('excel_r181', 1), ('excel_r180', 1), ('bard', 2))]
        board = self.allied_board(actor, [(actor, 5, 5), (friend, 5, 6), (archer, 12, 5), (threat, 7, 5)],
                                  (actor, threat, friend, archer))
        actor.current_mana = 3
        threat.current_hp, threat.current_mana = 0.125, 0
        threat.base_stats.defense = 0
        skills = ('ashigaru_six_clones', 'ashigaru_gather', 'ashigaru_cheer')
        self.assertTrue(all(actor.get_skill(code).can_use(board, actor)[0] for code in skills))
        self.assertIn(threat.unit_id, board.action_snapshot_for(actor)['attack_targets'])
        manual = dict(type='attack', unit_id=actor.unit_id, target_unit_id=threat.unit_id)
        self.save_board(board, actor, '30单位，三项主动均可使用，存在可直接普攻击破的敌人，也能集结远方弓手并应援近邻同族。')
        self.play(board, manual)
        self.assertNotIn(threat.unit_id, board.units)

        world = self.restore()
        actions = []
        for _ in range(4):
            command, _ = ai.choose_turn_bundle_action(world, world.current_turn_bundle_units(), 'standard')
            actions.append(command)
            atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=actions[0], sequence=actions))
            self.assertNotEqual(command.get('type'), 'end_turn')
            self.play(world, command)
            if threat.unit_id not in world.units:
                break
            self.assertEqual(world.current_turn_unit().unit_id, actor.unit_id)
        self.assertNotIn(threat.unit_id, world.units)
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=actions[0], sequence=actions,
                                              defeated=threat.unit_id, originally_available=list(skills)))
