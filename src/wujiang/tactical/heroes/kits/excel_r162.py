"""Exact R162 source-fragment assembly."""

from wujiang.tactical.heroes.dao_swordsman import (
    DaoNebulaSkill, DaoSwordActionLock, DaoSwordSummonSkill, SpiralStarSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r162",
        skills={"螺旋星": SpiralStarSkill, "驭剑术": DaoSwordSummonSkill},
        skill_fragments={"道术。星云（5轮一次；选择场上一个单位；5轮后对那个单位造成伤害；破魔）":
                         DaoNebulaSkill},
        extra_trait_factories=(DaoSwordActionLock,),
    ))
