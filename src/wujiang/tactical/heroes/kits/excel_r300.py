"""Exact source-row kit for R300 孤花火。零存."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.lonely_fireworks import (
    FireworkDeathTrait, FireworkResetRight, FireworkResetSkill, FireworkSummonSkill, OneAttackTargetPerTurn,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r300", skills={"攻击花火": lambda: FireworkSummonSkill("attack")},
        traits={"拿掉此单位上的一个“孤花火计数点”，重置大招": FireworkResetRight,
                "一回合只会被作为攻击对象一次": OneAttackTargetPerTurn,
                "此单位被对方破坏后在原地召唤“攻击花火”，并且给场上任意一个名字里带有“孤花火”的单位上放置一个“孤花火计数点”":
                lambda: FireworkDeathTrait("attack")},
        extra_skill_factories=(FireworkResetSkill,),
    ))
