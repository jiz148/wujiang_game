"""Exact source-row assembly for R181 六武冢。伊郎."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.iro import (
    IroAIPolicy, IroClanGuardTrait, IroEyeSkill, IroFullPierceTrait, IroHalfPierceTrait,
    IroPurpleWeatherTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r181",
        skill_fragments={
            "六武冢之眼（3轮一次；范12；破魔；无法被回避；被击中单位无法移动和位移技能；3轮）": IroEyeSkill,
        },
        traits={
            "此单位攻击守比此单位攻低的单位时，破魔": IroFullPierceTrait,
            "此单位攻击攻比此单位攻低的单位时，半破魔": IroHalfPierceTrait,
            "在“紫炎的霞城”中此单位速+2，并且魔免": IroPurpleWeatherTrait,
            "如果周围11*11之内有名字里带有“六武冢”“紫炎”的单位，范+1，那个单位受到被破坏的伤害时，此单位可代替受到伤害": IroClanGuardTrait,
        },
        ai_policy=IroAIPolicy(),
    ))
