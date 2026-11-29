"""Exact R091 天使则拉 source assembly."""

from wujiang.tactical.heroes.angel_zela import (
    HeavenGateRecoveryTrait, HeavenGateSkill, HeavenGateStepTrait,
    KnockGateSkill, StairwayToHeavenSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r091",
        skill_fragments={
            "天堂之门（3轮一次；范10；选择3*3的区域，声明那里是‘天堂之门’，每次使用‘天堂之门’位置重置）": HeavenGateSkill,
            "Stairway_to_Heaven（一回合一次；直线移动6格；然后对周围任意数量单位发动破魔且无法被回避的效果：那些单位瞬移到己方‘天堂之门’中任意位置）": StairwayToHeavenSkill,
            "敲门（一回合一次；对己方天堂之门区域使用；取消那个区域，并对那个区域中的对方单位造成破魔伤害）": KnockGateSkill,
        },
        traits={
            "己方回合每次行动时可以先瞬移到己方声明的‘天堂之门’中任意一个位置": HeavenGateStepTrait,
            "此单位在己方‘天堂之门’中自然回复": HeavenGateRecoveryTrait,
        },
    ))
