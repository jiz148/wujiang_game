"""Exact source-row assembly for R129 Street Demon."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.street_demon import StreetMotorcycleSkill, StreetShadowChainSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r129",
        skills={"摩托车": StreetMotorcycleSkill, "暗影锁链": StreetShadowChainSkill},
    ))
