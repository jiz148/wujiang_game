"""Exact source-row assembly for R146 奇迹法师."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.miracle_mage import (
    FlyingKingMagicSkill, MiracleFocusTrait, PurificationSkill, WavelengthConversionSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r146",
        skill_fragments={
            "波长转化（一回合一次；没有伤害；破魔；选择被击中单位任意两个魔以外的能力值互换）": WavelengthConversionSkill,
            "【1净化（无视魔免；没有伤害；使被击中单位特性变为飞行）": PurificationSkill,
            "￥飞符。飞王魔术（6*6；没有伤害；所有单位特性增加飞行）": FlyingKingMagicSkill,
        },
        traits={"攻击或对此单位使用伤害技能的单位当回合不能再次攻击或对此单位使用伤害技能": MiracleFocusTrait},
    ))
