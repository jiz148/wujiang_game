"""Exact source-row assembly for R128 劈斩司令."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.slashing_commander import (
    CommanderAIPolicy, CommanderArmorTrait, CommanderAttackRecoveryTrait,
    CommanderCounterSweepTrait, CommanderHighDefenseTrait, CommanderLongBlockTrait,
    CommanderLossGrowthTrait, CommanderShedArmorSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r128",
        skill_fragments={
            "脱甲（守-1；移动3格）": CommanderShedArmorSkill,
        },
        traits={
            "此单位反击时的效果为对周围所有对方单位造成此单位攻击力的伤害": CommanderCounterSweepTrait,
            "格挡的守+1效果持续到下回合结束前": CommanderLongBlockTrait,
            "攻击守比次单位高的单位时，追加攻击一次": CommanderHighDefenseTrait,
            "每次攻击都有1/3几率魔+1，血+1/4": CommanderAttackRecoveryTrait,
            "每有一个己方武将被对方破坏，此单位攻+1": CommanderLossGrowthTrait,
        },
        extra_trait_factories=(CommanderArmorTrait,),
        ai_policy=CommanderAIPolicy(),
    ))
