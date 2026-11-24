"""Exact source-row assembly for R184 紫炎的足轻."""

from wujiang.tactical.heroes.ashigaru import (
    AshigaruCheerSkill, AshigaruGatherSkill, AshigaruGuardTrait, AshigaruSixClonesSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r184",
        skill_fragments={
            "分身*6": AshigaruSixClonesSkill,
            "六武冢的集结（3轮一次；可以将任意数量的名字里带有”六武冢“”紫炎“的单位移动到此单位周围）": AshigaruGatherSkill,
            "六武冢的应援（3轮一次；此单位周围的名字里带有“六武冢”“紫炎”的单位攻+1，守+1；3轮 ）": AshigaruCheerSkill,
        },
        traits={
            "如果周围11*11内有名字里带有“六武冢”“紫炎”的单位受到被破坏的伤害时，此单位可代替受到伤害，或者破坏一个分身": AshigaruGuardTrait,
        },
    ))
