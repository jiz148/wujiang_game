"""Exact source-fragment assembly for R079 式."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.soul_wraith import AttackManaDrainTrait
from wujiang.tactical.heroes.mechanics.zero_pass_through import ZeroDashSkill
from wujiang.tactical.heroes.shiki import (
    ShikiDeathEyeSkill, ShikiHeartEyeMove, ShikiHeartEyeSeal,
    ShikiTrueSightTrait, ShikiUltimateResetTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r079",
        skill_fragments={
            "冲刺": ZeroDashSkill,
            "￥心眼（破魔；没有伤害；不可被回避；无视魔免；将一个单位移动一格，或者在此回合结束前令那个单位无法使用技能，也无法被添加护盾）": ShikiHeartEyeMove,
            "视死之眼（2轮一次；无视魔免；范5；被击中单位受到破魔的效果，之后2轮不能移动，普攻，和主动技能）": ShikiDeathEyeSkill,
        },
        traits={
            "反隐": ShikiTrueSightTrait,
            "攻击吸魔": AttackManaDrainTrait,
            "在破坏一个对方单位后的第2个己方回合开始时重置大招": ShikiUltimateResetTrait,
        },
        extra_skill_factories=(ShikiHeartEyeSeal,),
    ))
