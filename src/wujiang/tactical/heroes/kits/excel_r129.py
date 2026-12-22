"""Exact source-row assembly for R129 Street Demon."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.street_demon import (
    StreetMotorcycle, StreetMotorcycleSkill, StreetMountedStartTrait, StreetShadowChainSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r129",
        skills={"摩托车": StreetMotorcycleSkill, "暗影锁链": StreetShadowChainSkill},
        extra_trait_factories=(StreetMountedStartTrait,),
        attributes={"entry_footprint_width": StreetMotorcycle.footprint_width,
                    "entry_footprint_height": StreetMotorcycle.footprint_height},
    ))
