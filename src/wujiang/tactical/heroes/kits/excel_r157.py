"""Confirmed exact source fragments of R157 战斗民族的使者。列夫."""

from wujiang.tactical.heroes.battle_dance_lev import (
    BattleDanceSkill, JupiterSkill, LevDanceTrait, LevPreludeSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r157",
        skills={"战斗演舞曲": BattleDanceSkill, "序曲": LevPreludeSkill,
                "木星": JupiterSkill},
        traits={"此单位在“战斗演舞曲”范围内攻守速范+3，自然回复": LevDanceTrait},
    ))
