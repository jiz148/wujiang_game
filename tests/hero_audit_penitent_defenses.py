"""Distinguish native Moon and Shackle defenses through actual declarations."""
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class PenitentDefensesAudit(MirrorCommonAudit):
    def moon_and_shackle_obey_their_distinct_defenses(self):
        outcomes = {}
        checks = (
            ("moon_dark_side", "magic_immunity", 1, 0, "人类", 1, False),
            ("moon_dark_side", "charged_dodge", 1, 1, "人类", 0, False),
            ("penitent_shackle", "magic_immunity", 1, 0, "人类", 1, False),
            ("penitent_shackle", "normal_shield", 1, 0, "人类", 0, False),
            ("penitent_shackle", "successful_floor", 0, 0, "人类", 0, True),
        )
        for code, defense, shields, dodge, race, remaining, should_grant in checks:
            actor, target, mecha = (create_hero(code, side) for code, side in
                                   (("excel_r380", 1), ("bard", 2), ("excel_r222", 1)))
            battle = self.make_board([(actor, 5, 5), (target, 8, 5), (mecha, 11, 3)], (actor, target, mecha))
            target.magic_immunity = defense == "magic_immunity"
            target.shields, target.dodge_charges = shields, dodge
            target.base_stats.speed = 2
            hp, mana = target.current_hp, actor.current_mana
            payload = self.skill(actor, code, target_unit_id=target.unit_id)
            if code == "moon_dark_side":
                payload["option_code"] = "机甲"
            self.play(battle, payload)
            actual = dict(race=target.race, shields=target.total_shields(), dodge=target.dodge_charges,
                          speed=target.stat("speed"), granted="thorn_curse" in target.skill_map(), hp=target.current_hp,
                          mana=actor.current_mana, action=payload)
            outcomes[f"{code}:{defense}"] = actual
            atomic_json(Path("outcome.json"), outcomes)
            self.assertEqual((actual["race"], actual["hp"], actual["mana"]), (race, hp, mana))
            self.assertEqual((actual["shields"], actual["dodge"]), (remaining, 0))
            self.assertEqual((actual["granted"], actual["speed"]), (should_grant, 1 if should_grant else 2))
            self.assertEqual(actor.get_skill(code).uses_this_battle, 1)
