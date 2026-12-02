"""R181 six-warrior Eye against the real R028 incoming-pierce ward."""

from pathlib import Path

from hero_audit_iro_eye import IroEyeAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class IroEyeWards(IroEyeAudit):
    def eye_respects_fei_wangs_pierce_ward(self):
        actor, defender = create_hero('excel_r181', 1), create_hero('excel_r028', 2)
        board = self.make_board([(actor, 3, 4), (defender, 6, 4)], (actor, defender))
        actor.current_mana = defender.current_mana = 0
        defender.shields, defender.dodge_charges = 1, 1
        self.assertTrue(any(part.ignores_incoming_piercing for part in defender.iter_components()))
        self.save_board(board, actor, '飞王有真实不受破魔和普通盾。只移除护盾的同盘对照应该照常束缚。')
        results = {}
        for label, shields in (('shielded', 1), ('bare', 0)):
            trial = board if shields else self.restore()
            source, target = (trial.get_unit(unit.unit_id) for unit in (actor, defender))
            target.shields = shields
            command = self.eye(source, target)
            receipt = trial.build_queued_action(command)
            self.assertTrue(receipt.payload['ignore_shield'] and receipt.payload['cannot_evade'])
            before = (target.current_hp, target.position, target.dodge_charges)
            self.play(trial, command)
            status = target.get_status(self.bind)
            results[label] = dict(cast=command, starting_shields=shields, shields=target.total_shields(),
                                  hp=target.current_hp, position=target.position.to_dict(),
                                  dodge=target.dodge_charges, duration=status.duration if status else 0)
            atomic_json(Path('outcome.json'), results)
            self.assertEqual((target.current_hp, target.position, target.dodge_charges), before)
            self.assertEqual(source.get_skill(self.code).uses_this_battle, 1)
        self.assertEqual((results['shielded']['shields'], results['shielded']['duration']), (0, 0))
        self.assertEqual((results['bare']['shields'], results['bare']['duration']), (0, 3))
