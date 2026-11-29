"""Exact source-fragment assembly for R298 dimension thief."""

from wujiang.tactical.heroes.dimension_thief import (
    DimensionThiefBlink, DimensionThiefCounter, DimensionThiefThreshold,
    FishTrade, GreatColdWave, SacredTrench,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r298",
        skill_fragments={
            "￥瞬移": DimensionThiefBlink,
            "￥禁术。大寒波（2*6改变天气为：没有”冰帝随从。里次元偷习者“的一方不能攻击或使用技能；3轮）": GreatColdWave,
            "￥禁术。圣沟（只能对直线6格没有单位，地形的地方使用；使用后6格变为地形并且周围使用时地形周围所有除此单位以外的单位受到3轮的不能移动，攻击，使用技能的破魔且无法被回避的效果）": SacredTrench,
            "￥禁术。鱼与交易（召唤“鱼”攻：5守无限速7范1；占4格；每回合攻击2次；4轮结束时破坏）": FishTrade,
        },
        traits={
            "此单位每次使用打找后在自身放置一个“窃习者记数点”": DimensionThiefCounter,
            "档次单位上有3个以上“窃习者记数点”后破坏": DimensionThiefThreshold,
        },
    ))
