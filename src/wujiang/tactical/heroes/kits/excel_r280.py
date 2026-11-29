"""Exact source-row assembly for R280 千本针."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.thousand_needles import (
    NeedleAiPolicy, NeedleChangeSkill, NeedleGrowthTrait,
    NeedleShadowImmunityTrait, NeedleShadowSummonTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r280",
        skills={"改变": NeedleChangeSkill},
        traits={"此单位每次移动以后的回合结束时速+1，受到伤害后速度重置": NeedleGrowthTrait,
                "每移动一格位置，在上一格召唤一个“残影”：攻？守0.5速？范1，攻和速与此单位同步": NeedleShadowSummonTrait,
                "周围有己方“残影”时无敌": NeedleShadowImmunityTrait},
        ai_policy=NeedleAiPolicy(),
    ))
