"""Exact R039 独行者四月一日 source assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.lone_traveler_watanuki import (
    WatanukiAttackPointTrait, WatanukiDeceptiveSpaceSkill, WatanukiDoubleManaTrait,
    WatanukiHypnosisSkill, WatanukiPlunderSkill, WatanukiSmokeSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r039",
        skill_fragments={
            "催眠【1（使对方移动或攻击或放出一个技能）": WatanukiHypnosisSkill,
            "欺骗空间（使一个单位消失2轮后原地出现，在那个单位出现前得到那个单位的一个特性；魔力点-1；随时发动）": WatanukiDeceptiveSpaceSkill,
            "豪夺（3轮一次；破魔；夺走一项特性或技能；3轮；同名的技能不能夺走两次）": WatanukiPlunderSkill,
            "￥特级烟雾弹（随时使用；5*5；其中的单位不能攻击或使用带有伤害的技能；持续2轮）": WatanukiSmokeSkill,
        },
        traits={
            "此单位以外针对此单位的技能费两倍的魔": WatanukiDoubleManaTrait,
            "攻击+1魔力点": WatanukiAttackPointTrait,
        },
    ))
