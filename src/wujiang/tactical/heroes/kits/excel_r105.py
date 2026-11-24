"""Exact source-row assembly for R105 地震巨人."""

from wujiang.tactical.heroes.earthquake_giant import (
    QuakeDamageHealTrait, QuakeEnergyBlade, QuakeFissure, QuakeGaiaRestore,
    QuakeRagnarok, QuakeUltimateResetTrait, QuakeUnhurtEnemyTurnTrait,
)
from wujiang.tactical.heroes.asura import AsuraFourWayAttackTrait
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.thor import ThorLeapSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r105",
        skills={"飞越": ThorLeapSkill, "能量刃": QuakeEnergyBlade,
                "诸神的黄昏": QuakeRagnarok, "大地的裂变": QuakeFissure,
                "盖亚的疗愈": QuakeGaiaRestore},
        traits={"4方向攻击": AsuraFourWayAttackTrait,
                "此单位对其他单位造成伤害后血+1/4": QuakeDamageHealTrait,
                "对方每有一个等级7以上的武将被破坏，重置大招": QuakeUltimateResetTrait,
                "在没有受到对方伤害的对方回合结束时，魔力点+1": QuakeUnhurtEnemyTurnTrait},
    ))
