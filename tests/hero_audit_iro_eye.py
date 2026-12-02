"""R181 six-warrior Eye through the normal action and reaction entry points."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import PassiveEvasionSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class IroEyeAudit(MirrorCommonAudit):
    code = 'iro_eye'
    bind = '六武冢之眼束缚'

    def eye(self, actor, target):
        return self.skill(actor, self.code, target_unit_id=target.unit_id)

    def eye_range_requires_a_straight_line_but_ignores_interposition(self):
        actor, aligned, off_line, outside, ally = (create_hero(code, side) for code, side in (
            ('excel_r181', 1), ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 1)))
        board = self.make_board([(actor, 1, 2), (aligned, 13, 2), (off_line, 8, 3),
                                 (outside, 14, 2), (ally, 5, 2)], (actor, aligned))
        board.blocked_cells.add((6, 2))
        actor.current_mana = 0
        self.assertEqual((board.distance_between_units(actor, aligned),
                          board.distance_between_units(actor, outside)), (12, 13))
        self.assertFalse(board.unit_target_in_range_and_line(actor, off_line, 12))
        self.save_board(board, actor, '范12边界直线中间有友军和地形；另有同范非直线、直线越界和友军对照。')

        action = next(x for x in board.action_snapshot_for(actor)['actions'] if x['code'] == self.code)
        offered = action['preview']['target_unit_ids']
        self.assertIn(aligned.unit_id, offered)
        for invalid in (outside, ally):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.eye(actor, invalid))
        self.assertEqual(actor.get_skill(self.code).uses_this_battle, 0)
        command = self.eye(actor, aligned)
        self.assertEqual(board.build_queued_action(command).target_unit_ids, [aligned.unit_id])
        hp = aligned.current_hp
        self.play(board, command)
        self.assertEqual((aligned.current_hp, aligned.get_status(self.bind).duration, actor.current_mana), (hp, 3, 0))

        other = self.restore()
        source, target = (other.get_unit(unit.unit_id) for unit in (actor, off_line))
        try:
            self.play(other, self.eye(source, target))
        except core.ActionError as error:
            rejected = str(error)
        else:
            rejected = None
        atomic_json(Path('outcome.json'), dict(preview=offered, aligned=command, aligned_duration=3,
                    off_axis=self.eye(source, target), off_axis_rejection=rejected,
                    off_axis_bound=target.has_status(self.bind), uses=source.get_skill(self.code).uses_this_battle))
        self.assertNotIn(off_line.unit_id, offered)
        self.assertIsNotNone(rejected)
        self.assertEqual((target.has_status(self.bind), source.get_skill(self.code).uses_this_battle), (False, 0))

    def pierce_breaks_one_shield_without_evasion_and_respects_magic_immunity(self):
        actor, target = create_hero('excel_r181', 1), create_hero('excel_r174', 2)
        target.skills.append(PassiveEvasionSkill().bind(target))
        board = self.make_board([(actor, 2, 4), (target, 5, 4)], (actor, target))
        actor.current_mana = 0
        target.current_mana, target.shields, target.dodge_charges = 3, 2, 1
        self.save_board(board, actor, '两普通盾、一闪避点和合法保护窗口，破魔束缚应打碎一盾且不消耗闪避。')
        observed = {}
        for mode in ('skip', 'protection', 'immune'):
            world = board if mode == 'skip' else self.restore()
            source, victim = (world.get_unit(unit.unit_id) for unit in (actor, target))
            if mode == 'immune':
                victim.magic_immunity = True
            before_hp = victim.current_hp
            command = self.eye(source, victim)
            receipt = world.build_queued_action(command)
            self.assertTrue(receipt.payload['cannot_evade'] and receipt.payload['ignore_shield'])
            world.perform_action(command)
            options = [item['action_code'] for item in world.reaction_snapshot_for(victim)['actions']]
            if mode != 'immune':
                self.assertEqual(world.pending_chain.current_unit_id(), victim.unit_id)
                self.assertIn('protection', options)
                self.assertNotIn('evasion', options)
                with self.assertRaises(core.ActionError):
                    world.perform_action(dict(type='chain_react', unit_id=victim.unit_id,
                                              action_code='evasion', x=5, y=5))
            if mode == 'protection':
                world.perform_action(dict(type='chain_react', unit_id=victim.unit_id, action_code='protection'))
            self.settle(world)
            observed[mode] = dict(command=command, offered=options, hp_before=before_hp, hp_after=victim.current_hp,
                                  mana=victim.current_mana, shields=victim.total_shields(), dodges=victim.dodge_charges,
                                  bound=victim.has_status(self.bind), position=victim.position.to_dict(),
                                  spent=source.get_skill(self.code).uses_this_battle)
            self.assertEqual((victim.current_hp, victim.position, victim.dodge_charges, source.current_mana),
                             (before_hp, core.Position(5, 4), 1, 0))
            atomic_json(Path('outcome.json'), observed)
        self.assertEqual((observed['immune']['bound'], observed['immune']['shields'], observed['immune']['spent']),
                         (False, 2, 1))
        self.assertEqual((observed['protection']['bound'], observed['protection']['mana']), (True, 2))
        self.assertEqual((observed['skip']['bound'], observed['skip']['shields'], observed['protection']['shields']),
                         (True, 1, 3))
