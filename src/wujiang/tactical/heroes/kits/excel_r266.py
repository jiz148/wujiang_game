"""Exact source-row assembly for 墓园诗人."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.cemetery_poet import (
    CemeteryArcherSkill, CemeteryChantSkill, CemeteryPoetShelter,
    CemeterySongSkill, CemeterySwordsmanSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r266",
        skills={
            "吟唱": CemeteryChantSkill,
            "白骨弓箭手": CemeteryArcherSkill,
            "白骨剑士": CemeterySwordsmanSkill,
            "灭亡歌": CemeterySongSkill,
        },
        traits={
            "在周围有此单位的召唤物时此单位物免": CemeteryPoetShelter,
        },
    ))
