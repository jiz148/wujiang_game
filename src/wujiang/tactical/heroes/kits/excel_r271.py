"""Exact source-row assembly for 指挥骑士."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.commander_knight import (
    CommanderAuraTrait, MeleeWarfareSkill, RoyalHorseSkill, RoyalHorseStartTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r271",
        skills={"皇家马": RoyalHorseSkill, "白兵战": MeleeWarfareSkill},
        traits={"此单位周围的己方单位每个己方回合开始时可以花费一个魔血+1/4": CommanderAuraTrait},
        extra_trait_factories=(RoyalHorseStartTrait,),
        attributes={"entry_footprint_width": 1, "entry_footprint_height": 2},
    ))
