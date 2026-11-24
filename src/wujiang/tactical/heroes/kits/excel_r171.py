"""Partial exact-source R171 kit; unpublished pending per-cell life and attack rulings."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.oppressed_people import OppressedCatapultSkill, RevolutionaryArmySkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r171",
        skills={"革命军": RevolutionaryArmySkill, "投石器": OppressedCatapultSkill},
    ))
