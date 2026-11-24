"""Exact source-row assembly for R106 时间行者."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.time_walker import (
    TimeJumpSkill, TimeRewindSkill, TimeWalkerDamageLockTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r106",
        skill_fragments={
            "时间跳跃（一回合3次；选择一个位置，掷硬币，两次都为正的情况下移动到那个位置）": TimeJumpSkill,
            "￥时间回硕（仅可以对己方单位使用，那个单位回到位置，血，魔回到回合这个己方回合开始时的情况）": TimeRewindSkill,
        },
        traits={"被此单位伤害的单位有1/2几率下回合不能行动": TimeWalkerDamageLockTrait},
    ))
