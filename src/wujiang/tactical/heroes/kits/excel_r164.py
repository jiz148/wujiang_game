"""R164 source-fragment kit."""

from wujiang.tactical.heroes.black_god import (
    BlackGodCloneDrainTrait, BlackGodCloneManaTrait, BlackGodSplitSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r164",
        skill_fragments={"分身*6": BlackGodSplitSkill},
        traits={
            "每个分身每回合都可以有一次吸魔": BlackGodCloneDrainTrait,
            "每有一个分身被破坏此单位有1/6几率魔+1.5": BlackGodCloneManaTrait,
        },
    ))
