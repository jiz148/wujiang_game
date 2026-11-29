"""Exact R086 source fragments and white-king owned battlefield objects."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.white_king import (
    PropheticDream, WhiteKingCloseRangeDamage, WhiteKingDualDrain,
    WhiteWindBarrierSkill, WhiteWindField,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r086",
        skills={
            "白风结界": WhiteWindBarrierSkill,
            "先知梦": PropheticDream,
            "白风立场": WhiteWindField,
        },
        traits={
            "攻击吸血吸魔": WhiteKingDualDrain,
            "对于普攻技能，只受施放时范为1的普攻或技能伤害": WhiteKingCloseRangeDamage,
        },
    ))
