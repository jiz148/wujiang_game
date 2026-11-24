"""Exact R270 source-row assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.flame_moth import ButterflyDanceSkill, MothHeatTrait, VolcanoGiftSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r270",
        skills={"蝶之舞": ButterflyDanceSkill, "火山的礼物": VolcanoGiftSkill},
        traits={"此单位周围7*7的敌方单位在每个回合结束时受到4的伤害": MothHeatTrait},
        attributes={"attribute": "炎"},
    ))
