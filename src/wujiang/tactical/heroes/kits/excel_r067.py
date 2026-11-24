"""Exact source-row assembly for R067 Stone Monkey."""

from wujiang.tactical.heroes.common import AttackCountTrait
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.stone_monkey import (
    StoneMonkeyAttackClone, StoneMonkeyEightClones, StoneMonkeyFormSkill,
    StoneMonkeyWeatherTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r067",
        skills={"石化": StoneMonkeyFormSkill, "分身*8": StoneMonkeyEightClones},
        traits={
            "攻击2次": lambda: AttackCountTrait(2),
            "每次攻击后在周围9*9内召唤一个分身": StoneMonkeyAttackClone,
            "此单位可以应用任何天气的有利效果": StoneMonkeyWeatherTrait,
        },
    ))
