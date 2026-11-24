"""Exact source-row assembly for R100 阿修罗."""

from wujiang.tactical.heroes.asura import (
    AsuraFormSkill, AsuraFourWayAttackTrait, AsuraImmovableSkill,
    AsuraManaCoinTrait, AsuraRetaliationTrait, AsuraSkillDamageImmunityTrait,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.foundation import LargePierceSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r100",
        skill_fragments={
            "穿刺（大）": LargePierceSkill,
            "修罗形态（2轮一次；持续2轮；守-1，攻+1，每次攻击后都对周围另外4个方向再次攻击）": AsuraFormSkill,
            "￥不动（随时使用；直到下个回合结束前血量不低于1/4，不能移动，使用位移技能）": AsuraImmovableSkill,
        },
        traits={
            "不受到技能伤害": AsuraSkillDamageImmunityTrait,
            "4方向攻击": AsuraFourWayAttackTrait,
            "使用魔的时候有1/2几率不费魔": AsuraManaCoinTrait,
            "每次受到伤害下回合攻击次数+1": AsuraRetaliationTrait,
        },
    ))
