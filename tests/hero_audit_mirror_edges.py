"""Mirror movement with a bent path or sharply different target mobility."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class TwoMovesAuditStatus(core.StatusEffect):
    def modify_normal_move_actions_per_turn(self, value):
        return value + 1


class PathlessMoveAuditSkill(core.Skill):
    def __init__(self):
        super().__init__('audit_pathless_move', '无路径位移对照', '直接移动到预设落点')

    def execute(self, battle, actor, payload):
        battle.move_unit(actor, core.Position(5, 4), via_skill=True, allow_anywhere=True)


class MirrorEdgesAudit(MirrorCommonAudit):
    def bent_move_follows_each_real_step(self):
        normal = [(4, 3), (4, 4)]

        def run(actions, blocker, *, pathless=False):
            mage, target = (create_hero(code, side) for code, side in
                            (('excel_r165', 1), ('elite_soldier', 2)))
            battle = core.Battle(width=12, height=10)
            battle.add_unit(mage, core.Position(3, 3))
            battle.add_unit(target, core.Position(9, 5))
            battle.blocked_cells.add(blocker)
            battle.configure_turn_order([mage.unit_id, target.unit_id])
            battle.start_battle()
            mage.add_status(TwoMovesAuditStatus('额外移动对照'))
            self.assertEqual(mage.normal_move_actions_per_turn(), 2)
            self.play(battle, self.skill(mage, 'mirror_movement', target_unit_id=target.unit_id))
            if pathless:
                mage.skills.append(PathlessMoveAuditSkill())
                self.play(battle, self.skill(mage, 'audit_pathless_move'))
            for steps in actions:
                self.play(battle, dict(type='move', unit_id=mage.unit_id, path=[dict(x=x, y=y) for x, y in steps]))
            self.assertEqual((mage.position, mage.normal_move_actions_used, target.normal_move_actions_used),
                             (core.Position(5, 4) if pathless else core.Position(4, 4), len(actions), 0))
            return target.position.to_dict()

        combined = run([normal], (10, 6))
        separate = run([[normal[0]], [normal[1]]], (10, 6))
        first_step_blocked = run([normal], (10, 5))
        pathless_clear = run([], (11, 5), pathless=True)
        pathless_blocked = run([], (10, 6), pathless=True)
        self.assertEqual(combined, separate)
        self.assertEqual(separate, dict(x=10, y=5))
        self.assertEqual(first_step_blocked, dict(x=9, y=6))
        self.assertEqual(pathless_clear, dict(x=11, y=6))
        self.assertEqual(pathless_blocked, dict(x=9, y=5))
        atomic_json(Path('outcome.json'), dict(mage_path=normal, blocker=dict(x=10, y=6),
                    target_start=dict(x=9, y=5), single_move=combined, two_straight_moves=separate,
                    first_step_blocked=first_step_blocked, pathless_clear=pathless_clear,
                    pathless_blocked=pathless_blocked))

    def movement_prefers_a_target_that_can_actually_be_pulled(self):
        actor, boxed, enemy, ally = (create_hero(code, side) for code, side in
                          (('excel_r165', 1), ('elite_soldier', 2), ('elite_soldier', 2), ('bard', 1)))
        battle = self.make_board([(actor, 4, 4), (boxed, 0, 15), (enemy, 10, 4), (ally, 12, 7)],
                                 (actor, ally, boxed, enemy))
        battle.blocked_cells.update({(0, 14), (1, 14), (1, 15)})
        for unit in battle.enemy_units(actor.player_id):
            unit.magic_immunity = unit not in (enemy, boxed)
        actor.current_mana = 0
        self.assertEqual([p for p in battle.neighbors(boxed.position)
                          if battle.can_place_unit(boxed, p, ignore=boxed, mover=boxed)], [])
        self.assertFalse(battle.unit_target_in_range_and_line(ally, enemy, ally.targeting_range()))
        self.save_board(battle, actor, '两个敌人可合法绑定，一个被固定挡格封死，另一个可拉进友军攻击线')

        def play(world, action):
            source, first, second, helper = (world.get_unit(u.unit_id) for u in (actor, boxed, enemy, ally))
            self.play(world, action)
            self.play(world, dict(type='move', unit_id=source.unit_id, x=4, y=5))
            return dict(boxed=first.position.to_dict(), available=second.position.to_dict(),
                        ally_can_attack=world.unit_target_in_range_and_line(helper, second, helper.targeting_range()))

        idle_board = self.restore()
        idle = play(idle_board, self.skill(actor, 'mirror_movement', target_unit_id=boxed.unit_id))
        control = play(battle, self.skill(actor, 'mirror_movement', target_unit_id=enemy.unit_id))
        self.assertEqual(idle, dict(boxed=dict(x=0, y=15), available=dict(x=10, y=4), ally_can_attack=False))
        self.assertEqual(control, dict(boxed=dict(x=0, y=15), available=dict(x=10, y=5), ally_can_attack=True))
        standard = self.restore()
        choice, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record = dict(boxed_control=idle, useful_control=control, standard_choice=choice)
        if choice.get('skill_code') == 'mirror_movement':
            record['standard_result'] = play(standard, choice)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((choice.get('skill_code'), choice.get('target_unit_id')), ('mirror_movement', enemy.unit_id))
        self.assertEqual(record['standard_result'], control)
