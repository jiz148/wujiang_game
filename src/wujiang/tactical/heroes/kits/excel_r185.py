"""Exact R185 source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.orca_ship import (
    OrcaMK2Skill, OrcaMK2UpgradeSkill, OrcaShellSkill, OrcaWaterFishSkill,
)
from wujiang.tactical.heroes.mechanics.jade import IonShieldSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r185",
        skills={
            "海螺炮弹": OrcaShellSkill,
            "水炮鱼": OrcaWaterFishSkill,
            "水陆两栖mk2": OrcaMK2Skill,
            "离子盾": IonShieldSkill,
            "“水陆两栖mk2+”": OrcaMK2UpgradeSkill,
        },
        attributes={"footprint_width": 2, "footprint_height": 3},
    ))
