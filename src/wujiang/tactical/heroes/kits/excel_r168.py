"""Exact source-row assembly for 月下的灵使."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.moon_spirit import MoonArcanaSkill, MoonSpiritAttackTrait, SilverMoonWingsSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r168",
        skills={"奥义": MoonArcanaSkill, "银月飞翼": SilverMoonWingsSkill},
        traits={"9*9内所有单位都可以攻击到": MoonSpiritAttackTrait},
    ))
