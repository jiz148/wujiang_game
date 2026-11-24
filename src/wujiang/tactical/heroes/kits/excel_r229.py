"""Exact source-row assembly for R229 电子龙核心."""

from wujiang.tactical.heroes.electronic_dragon_core import ElectronicMultiformDragonSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r229", skills={"电子多变龙": ElectronicMultiformDragonSkill},
    ))
