"""Exact source-row assembly for R201 古纹的兽人."""

from wujiang.tactical.heroes.ancient_orc import (
    AncientOrcFireSkill, AncientOrcGrowthSkill, AncientOrcRoarSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r201",
        skills={
            "螺旋弹": AncientOrcFireSkill,
            "膨胀": AncientOrcGrowthSkill,
            "远古怒吼": AncientOrcRoarSkill,
        },
    ))
