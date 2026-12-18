"""Exact R200 source-row kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.proud_knight import (
    HeavenConquestSkill, HolyWarhorseSkill, ProudKnightAIPolicy, ProudKnightVictory,
    SteelHorse, SteelHorseSkill, SteelHorseStart,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r200",
        skills={"钢铁马": SteelHorseSkill, "神圣战骑": HolyWarhorseSkill,
                "天征": HeavenConquestSkill},
        traits={"每破坏一个单位大招重置，守+1，血，魔重置": ProudKnightVictory},
        extra_trait_factories=(SteelHorseStart,),
        ai_policy=ProudKnightAIPolicy(),
        attributes={"entry_footprint_width": SteelHorse.footprint_width,
                    "entry_footprint_height": SteelHorse.footprint_height},
    ))
