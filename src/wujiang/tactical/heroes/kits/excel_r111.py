"""Exact source-row assembly for R111 Red Dragon."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.red_dragon import (
    HotWindSkill, RedDragonAreaAttack, RedDragonBlastSkill, RedDragonMountedStartTrait,
    RedDragonSummon, RedDragonSummonSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r111",
        skills={"红龙": RedDragonSummonSkill, "爆破": RedDragonBlastSkill,
                "热风": HotWindSkill},
        traits={"攻击2*2": RedDragonAreaAttack},
        extra_trait_factories=(RedDragonMountedStartTrait,),
        attributes={"entry_footprint_width": RedDragonSummon.footprint_width,
                    "entry_footprint_height": RedDragonSummon.footprint_height},
    ))
