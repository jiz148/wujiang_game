"""Exact source-row assembly for R183 六武冢。二藏."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.nizo import NizoBurstSkill, NizoClanGuardTrait, NizoJusticeSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r183",
        skill_fragments={
            "六武冢的爆发（3轮一次；直到下个对方回合结束时攻守速+1）": NizoBurstSkill,
            "六武冢的正义执行（3轮一次；本回合内攻击次数+2，并且每当攻击被回避以后，本回合移动次数+1，到1）": NizoJusticeSkill,
        },
        traits={
            "此单位在”紫炎的霞城“天气中自然回血，“六武冢的爆发”和“六武冢的正义执行”变成一回合一次，如果周围11*11之内有名字里带有“六武冢”“紫炎”的单位，守+1，那个单位受到被破坏的伤害时，此单位可代替受到伤害": NizoClanGuardTrait,
        },
    ))
