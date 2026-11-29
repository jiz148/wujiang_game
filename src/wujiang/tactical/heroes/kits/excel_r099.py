"""R099 exact source-fragment assembly."""

from wujiang.tactical.heroes.black_prince import (
    BlackArmToggleSkill, BlackPrinceManaPointTrait, BlackRitualSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r099",
        skill_fragments={
            "黑暗之臂（开关技能，一回合一次，仅可在回合开始时使用；使用时魔力点至少需要有1点；攻+1，普攻半破魔，普攻吸血，吸魔；攻击2*2；每次攻击对方单位时魔力点+1；每个回合结束时魔力点-1）": BlackArmToggleSkill,
            "￥黑仪式（攻击一周；中招之后不能回血； 使用后魔力点+2）": BlackRitualSkill,
        },
        traits={
            "每使用一次魔，魔力点+1": BlackPrinceManaPointTrait,
        },
    ))
