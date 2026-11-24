"""Exact source-row assembly for R170 天地的光藓."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.foundation import BasicAttackPierceTrait
from wujiang.tactical.heroes.tree_moss import (
    SuperHardenSkill, TreeMossDefenseTrait, TreeMossTurnLimitTrait, WorldTreeSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r170",
        skills={"世界树": WorldTreeSkill, "超变硬": SuperHardenSkill},
        traits={
            "普攻破魔": BasicAttackPierceTrait,
            "攻击或技能此单位的守-1，到1": TreeMossDefenseTrait,
            "此单位一回合只能被攻击或技能一次": TreeMossTurnLimitTrait,
        },
    ))
