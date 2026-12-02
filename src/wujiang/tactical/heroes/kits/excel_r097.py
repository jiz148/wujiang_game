"""R097 exact source-row kit; EA, treasure and throne remain unresolved."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.hero_king_r097 import (
    AriaArmorSkill, HeroKingSwordChant, HeroKingXDash, HeroKingXSlash,
)
from wujiang.tactical.heroes.hero_king_treasure_throne import (
    HeroKingThroneSkill, HeroKingTreasureSkill,
)
from wujiang.tactical.heroes.hero_king_ea import HeroKingEASkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r097",
        skill_fragments={
            "无尽之宝（身前1-7格；费1-7魔；破魔）": HeroKingTreasureSkill,
            "￥王之座（攻4守5速7范1；可乘骑；占2格；飞行）": HeroKingThroneSkill,
            "￥EA（选择6*6的范围；下个进攻回合开始时此范围消失；没有伤害）": HeroKingEASkill,
            "￥剑之咏叹调（范变为1；职业变为“剑士”；破坏“王之座”并取消“王之座”技能；之后每次攻击血+1/4，并给此单为放置一个魔力点）": HeroKingSwordChant,
            "咏叹之铠（魔力点-1；仅可在职业为“剑士”时使用；直到下个回合结束前所有伤害-3，到0；不可叠加）": AriaArmorSkill,
            "X神速（仅可在职业为“剑士”时使用；魔力点-1，瞬移到对方一个单位周围）": HeroKingXDash,
            "X斩击（3轮一次；仅可在职业为“剑士”时使用；此回合变为攻2次，弧形攻击；此回合如果攻击被对方技能连锁，则下一次普攻破魔）": HeroKingXSlash,
        },
    ))
