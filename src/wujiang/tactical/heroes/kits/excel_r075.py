"""Exact source-fragment assembly for R075 虫师。仁."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.insect_master import (
    InsectDamageCoin, SummonBitterBug, SummonCicada, SummonMistBug, SummonStrangeBug,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r075",
        skills={"巨蝉": SummonCicada, "苦虫": SummonBitterBug,
                "怪虫": SummonStrangeBug, "幻虫": SummonMistBug},
        traits={"此单位的召唤物每次受到伤害都有1/2几率不计算": InsectDamageCoin},
        attributes={"stat_minimums": {"attack": 0.0}},
    ))
