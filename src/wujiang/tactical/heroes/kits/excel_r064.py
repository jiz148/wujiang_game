"""Exact source fragment assembly for R064 光与暗之龙."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.light_dark_dragon import ChaosOrderSkill, DivineLightSkill, LightDarkCycleTrait


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r064",
        skills={"神光": DivineLightSkill, "混沌秩序": ChaosOrderSkill},
        traits={"此单位交替变为光属性和暗属性": LightDarkCycleTrait},
    ))
