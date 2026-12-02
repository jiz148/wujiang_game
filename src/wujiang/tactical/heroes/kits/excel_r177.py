"""Exact R177 kit from the latest source row and saved rulings."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.ziyan_general import (
    BannerMarch, ConspiracyShield, DarkSteed, DarkSteedSkill, EmperorAdvance, RedLionChange,
    ZiyanBloodDieTrait, ZiyanCastleTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r177",
        skills={
            "漆黑的名马": DarkSteedSkill,
            "战场的红狮": RedLionChange,
            "旗鼓堂堂": BannerMarch,
            "阴谋之盾": ConspiracyShield,
            "进击的帝王": EmperorAdvance,
        },
        traits={
            "职业为“骑士”时此单位周围11*11天气变为“紫炎的霞城”，离开区域时，区域变为原来的天气": ZiyanCastleTrait,
            "每次受到血量伤害时，那个伤害变为投骰子的点数*1/8的血量伤害": ZiyanBloodDieTrait,
        },
        attributes={"entry_footprint_width": DarkSteed.footprint_width,
                    "entry_footprint_height": DarkSteed.footprint_height},
    ))
