"""Exact source-row assembly for 水魔导师."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.water_mage import (
    AzureGemSkill, WaterHomeSkill, WaterMageSeaRecovery, WaterMageWaveSkill,
    WaterWallSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r272",
        skills={
            "水墙": WaterWallSkill,
            "水魔法": WaterHomeSkill,
            "水波炮": WaterMageWaveSkill,
            "碧蓝宝石": AzureGemSkill,
        },
        traits={"在“大海”中自然回复": WaterMageSeaRecovery},
    ))
