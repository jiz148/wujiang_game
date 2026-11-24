"""Exact source-row kit for R299 孤花火。令慈."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.lonely_fireworks import (
    FireworkDeathTrait, FireworkResetRight, FireworkResetSkill, FireworkSummonSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r299", skills={"技能花火": lambda: FireworkSummonSkill("skill")},
        traits={"拿掉此单位上的一个“孤花火计数点”，重置大招": FireworkResetRight,
                "此单位被对方破坏后在原地召唤“技能花火”，并且给场上任意一个名字里带有“孤花火”的单位上放置一个“孤花火计数点”":
                lambda: FireworkDeathTrait("skill")},
        extra_skill_factories=(FireworkResetSkill,),
    ))
