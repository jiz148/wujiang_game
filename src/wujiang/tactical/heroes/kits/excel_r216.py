"""Exact source-row assembly for R216 青冰白玉龙."""

from wujiang.tactical.heroes.frost_dragon import (
    FrostDragonAIPolicy, FrostDragonWeatherTrait, FrostGaleSkill, FrostRemoteDragonLeech,
    FrostWeatherSkill, IceThornSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r216",
        skill_fragments={
            "远程龙吸": FrostRemoteDragonLeech,
            "冰霜狂风【1.5（每回合可以不费魔使用一次；身前4*4，破魔；没有伤害；被击中后速-1守-1；3轮；可叠加）": FrostGaleSkill,
            "寒冰之刺（3轮一次；身前6格；被击中的单位魔变为0）": IceThornSkill,
            "寒霜（将天气变为“寒霜”）": FrostWeatherSkill,
        },
        traits={
            "此单位在寒霜中速+1，并且有1/3的几率令伤害无效化": FrostDragonWeatherTrait,
        },
        ai_policy=FrostDragonAIPolicy(),
        attributes={"footprint_width": 2, "footprint_height": 2,
                    "entry_footprint_width": 2, "entry_footprint_height": 2},
    ))
