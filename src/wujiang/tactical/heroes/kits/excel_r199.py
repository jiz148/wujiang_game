"""Exact source-fragment kit for R199 高傲食人魔."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.proud_ogre import (
    OgreCallSkill, OgreEyeSkill, OgreHormoneSkill, OgreOnslaughtSkill,
    OgreTripwireSkill, ProudOgreVictoryTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r199",
        skills={
            "激素": OgreHormoneSkill,
            "食人魔的魔眼": OgreEyeSkill,
            "绊马索": OgreTripwireSkill,
            "猛攻": OgreOnslaughtSkill,
            "召集": OgreCallSkill,
        },
        traits={
            "每破坏一个单位大招重置，守+1，血，魔重置": ProudOgreVictoryTrait,
        },
    ))
