"""Exact R041 苍枪 source assembly."""

from wujiang.tactical.heroes.blue_spear import (
    BlueSpearAIPolicy, BlueSpearChainTrait, BlueSpearFreeSkillTrait, BlueSpearLineAttack, CurseIronSkill,
    MaxPierceSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r041",
        ai_policy=BlueSpearAIPolicy(),
        skill_fragments={
            "穿刺（最大）": MaxPierceSkill,
            "诅咒之铁（3轮可以不用魔使用一次；范5；得到一个对方武将上一次使用过的主动技能；那个技能最多使用3次；那个技能增加效果：破魔）": CurseIronSkill,
        },
        traits={
            "每个己方进攻回合可以不用魔使用一次技能": BlueSpearFreeSkillTrait,
            "攻击3格": BlueSpearLineAttack,
            "普攻带破魔的锁链效果": BlueSpearChainTrait,
        },
    ))
