"""R159 exact source-row kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mr_s_r159 import MrSSpellTrait
from wujiang.tactical.heroes.mr_s_completion import (
    MrSCoincidenceSkill, MrSGuidanceSkill, MrSStoryBreakSkill, MrSSubstituteSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r159",
        skill_fragments={
            "偶然事件（一回合一次；宣言一个对方单位的行动和方向，之后那个单位按照做出行动）": MrSCoincidenceSkill,
            "替身（受到致命伤害时随时发动；周围11*11内1个己方单位代替破坏，之后此单位变为满状态）": MrSSubstituteSkill,
            "指引（范全场；一回合3次；破魔；将击中单位瞬到周围11*11内任意位置）": MrSGuidanceSkill,
            "Break（一回合一次；宣告一个下列指令，1轮内双方不能使用那个指令：攻击，技能，特定技能，移动）": MrSStoryBreakSkill,
        },
        traits={"所有技能无视魔免，无法被连锁": MrSSpellTrait},
    ))
