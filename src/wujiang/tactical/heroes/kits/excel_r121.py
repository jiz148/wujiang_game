"""Exact source-row assembly for R121 契约恶魔."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.contract_demon import (
    ContractBloodArraySkill, ContractEnemyTurnManaTrait,
    ContractEnemyTurnRecoveryTrait, ContractReleaseSkill, ContractWhirlwindSkill,
    DemonContractSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r121",
        skill_fragments={
            "旋风（穿刺大）": ContractWhirlwindSkill,
            "恶魔契约（一回合一次；只能对此单位以外己方武将使用；那个单位和此单位攻，守+1，每回合只能使用一次主动技能；再次使用则取消上次使用的效果）": DemonContractSkill,
            "契约解除（选择此单位一个特性，直到下个己方回合开始时取消那个特性，重置本回合的攻击数）": ContractReleaseSkill,
            "契约血阵【2（破魔；周围5*5；包括此单位在内血-1/4）": ContractBloodArraySkill,
        },
        traits={
            "在对方回合结束时血+对方武将数*1/4": ContractEnemyTurnRecoveryTrait,
            "对方回合结束时此单位魔+对方武将数": ContractEnemyTurnManaTrait,
        },
    ))
