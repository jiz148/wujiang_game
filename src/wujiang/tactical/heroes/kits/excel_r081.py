"""Exact source-row assembly for R081 骆驼犬."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.camel_dog import (
    CamelArmorSkill, CamelFatSkill, CamelGrowlSkill, CamelQuietTurnTrait,
    CamelResilienceTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r081",
        skills={"体脂强化": CamelFatSkill, "重甲": CamelArmorSkill, "低吼": CamelGrowlSkill},
        traits={"此单位受到的技能效果无效。威力减半": CamelResilienceTrait,
                "没有受到对方伤害的对方回合结束时魔+1": CamelQuietTurnTrait},
    ))
