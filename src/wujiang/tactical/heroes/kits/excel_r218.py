"""Exact source-row assembly for R218 对大气圈鸟人."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.upper_atmosphere_bird import (
    AirRingSkill, AirflowWaveSkill, BirdInspireSkill, BirdPierceDeclaration,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r218",
        skills={"穿透": BirdPierceDeclaration, "激发": BirdInspireSkill,
                "气流波": AirflowWaveSkill, "空气环": AirRingSkill},
    ))
