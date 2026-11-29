"""R231 exact partial kit; other skills and auto-return remain unresolved."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.crimson_savior_r231 import (
    CrimsonAssistantWindSkill, CrimsonFreeSkillTrait, CrimsonHexagramSkill,
    CrimsonReturnTrait, DragonFireSkill, RedFingerSkill, TrueRedEyeSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r231",
        skill_fragments={
            "天降六芒阵（一回合一次；1轮；没有伤害；3*3的区域内所有对方单位攻-1守-1，己方单位攻+1守+1）": CrimsonHexagramSkill,
            "龙火（一回合一次；2*2；带有以下破魔效果：给对方放置一个“龙火计数点”）": DragonFireSkill,
            "真红魔眼（一回合一次；范10；破魔，无法被回避；给予被击中单位上“龙火计数点”的伤害）": TrueRedEyeSkill,
            "暗红一指（一回合一次；伤害身前3格；带有以下破魔效果：特性无效化，1轮）": RedFingerSkill,
            "助手之风（2轮一次；身前3*6；被击中的己方单位和此单位血+1/4，魔+1）": CrimsonAssistantWindSkill,
        },
        traits={"不费魔的技能无视魔免": CrimsonFreeSkillTrait,
                "如果己方单位少于对方单位，此单位在任意一个对方回合结束时在场上已魔为0的状态召唤在一个己方单位周围": CrimsonReturnTrait},
    ))
