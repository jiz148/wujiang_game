"""Manual and unrestricted standard AI resource use for R163."""

from hero_audit_famal_common import FamalCommonAudit
from wujiang.tactical.heroes.registry import create_hero


class FamalResourceAIAudit(FamalCommonAudit):
    def add_mana_benefits_unbounded_ally(self):
        actor, ally = (create_hero('excel_r163', 1) for _ in range(2))
        enemy = create_hero('bard', 2)
        battle = self.ready_board(actor, [(actor, 3, 5), (ally, 6, 5), (enemy, 11, 5)], (actor, enemy, ally))
        self.prepare_resource_turn(battle, actor, initial_mana=1)
        self.assertEqual((ally.current_mana, ally.max_mana()), (5, 5))
        control = self.skill(actor, 'add_mana', target_unit_id=ally.unit_id)

        def play(board, action):
            source, target = board.get_unit(actor.unit_id), board.get_unit(ally.unit_id)
            self.assertEqual(action.get('target_unit_id'), target.unit_id)
            self.play(board, action)
            self.assertEqual((source.current_mana, target.current_mana, target.max_mana()), (0, 6, 6))
            return dict(source_mana=source.current_mana, ally_mana=target.current_mana, ally_limit=target.max_mana())

        self.compare(battle, actor, '施术者已经移动，只有无上限友军可从加魔得益，其当前魔已等于面板魔值', control, play)

    def larger_drain_denies_mana_before_an_enemy_turn(self):
        actor, enemy = create_hero('excel_r163', 1), create_hero('bard', 2)
        battle = self.ready_board(actor, [(actor, 3, 5), (enemy, 9, 5)], (actor, enemy))
        self.prepare_resource_turn(battle, actor, initial_mana=0)
        enemy.current_mana = 1.5
        self.assertEqual((actor.targeting_range(), battle.distance_between_units(actor, enemy)), (4, 5))
        control = self.skill(actor, 'large_mana_drain', target_unit_id=enemy.unit_id)

        def play(board, action):
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            self.assertEqual(action.get('target_unit_id'), target.unit_id)
            self.play(board, action)
            self.assertEqual((source.current_mana, target.current_mana), (1, 0.5))
            return dict(source_mana=source.current_mana, enemy_mana=target.current_mana)

        self.compare(battle, actor, '五格外有唯一可吸魔敌人，已有移动且鹿角在冷却', control, play)

    def prepare_resource_turn(self, battle, actor, *, initial_mana):
        cells = [dict(x=x,y=y) for x in (0, 1) for y in (4, 5)]
        self.play(battle, self.skill(actor, 'famal_antler', cells=cells))
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=4, y=5))
        actor.current_mana = initial_mana
