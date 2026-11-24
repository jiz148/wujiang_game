"""R078 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.soul_manipulator import (
    SoulControlSkill, SoulStealthSkill, SoulStealthSuppressionTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r078",
        skill_fragments={
            "操纵【1（控制敌方一个武将3轮；被控制武将只能在此武将周围9*9范围内行动；那个单位在被此技能作用时不受到己方伤害；此技能如果被回避连锁则不费魔）": SoulControlSkill,
            "隐身": SoulStealthSkill,
        },
        traits={
            "此单位在隐身时特性无效": SoulStealthSuppressionTrait,
        },
    ))
