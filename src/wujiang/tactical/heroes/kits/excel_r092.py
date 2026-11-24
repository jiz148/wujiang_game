"""Exact source-row assembly for R092 毒王."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.poison_king import (
    PoisonKingVenomEnd, PoisonReturnSkill, SummonLeechesSkill, ToxicLiquidSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r092",
        skills={"召唤水蛭*5": SummonLeechesSkill,
                "毒性液体": ToxicLiquidSkill, "剧毒回归": PoisonReturnSkill},
        traits={"每个回合结束时，那个回合的所有进攻单位受到身上“剧毒计数点”数量的1的伤害": PoisonKingVenomEnd},
    ))
