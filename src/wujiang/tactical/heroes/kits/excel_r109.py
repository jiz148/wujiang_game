"""Exact R109 source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.holy_mage import CleverTrickSkill, DivineGraceSkill, MageRecoverySkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r109",
        skills={"回复": MageRecoverySkill,
                "神圣恩惠": DivineGraceSkill,
                "灵巧把戏": CleverTrickSkill},
    ))
