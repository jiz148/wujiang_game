"""Exact source-row assembly for R213 船鬼。夜叉."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.yasha_ship import (
    YashaAIPolicy, YashaFourLegShip, YashaFourLegShipSkill, YashaMountedStartTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r213", skills={"四脚巨船": YashaFourLegShipSkill},
        extra_trait_factories=(YashaMountedStartTrait,),
        ai_policy=YashaAIPolicy(),
        attributes={"entry_footprint_width": YashaFourLegShip.footprint_width,
                    "entry_footprint_height": YashaFourLegShip.footprint_height},
    ))
