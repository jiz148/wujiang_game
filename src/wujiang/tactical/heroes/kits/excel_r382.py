"""Exact source-row assembly for 诅咒猎手."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.curse_hunter import CurseHunterDebtTrait, NightmareHowlSkill, SilverBulletSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r382",
        skills={"银质子弹": SilverBulletSkill, "噩梦嚎哭": NightmareHowlSkill},
        traits={"此单位魔可以为负数": CurseHunterDebtTrait},
    ))
