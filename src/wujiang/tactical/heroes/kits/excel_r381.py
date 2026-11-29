"""Exact source-fragment assembly for R381 飞镖客."""

from wujiang.tactical.heroes.dart_thrower import (
    DartGambleSkill, DartMarkedAttackTrait, DartNoChainTrait, DartRandomDamageTrait,
    DartRiftSkill, SummonDartSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r381",
        skills={"飞靶": SummonDartSkill,
                "伪装裂隙": DartRiftSkill,
                "飞镖赌局": DartGambleSkill},
        traits={
            "此单位可以从任何位置攻击被“飞靶”附身的单位": DartMarkedAttackTrait,
            "攻击被“飞靶”附身的单位时无法被连锁": DartNoChainTrait,
            "普攻伤害为1-6，先命中再决定伤害": DartRandomDamageTrait,
        },
    ))
