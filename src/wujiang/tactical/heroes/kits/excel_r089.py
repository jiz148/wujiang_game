"""Exact source-fragment assembly for R089 古代机甲."""

from wujiang.tactical.heroes.ancient_mecha_base import AncientFortressSkill, AncientGuardExchangeTrait
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.ancient_mecha import AncientFusionSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r089",
        skill_fragments={
            "堡垒化（开关技能，一回合最多一次，仅可在回合开始时使用；守+3范+3，速变为0）": AncientFortressSkill,
            "古代融合（选择场上己方一名名字里带有“古代”的单位；此单位破坏；那个单位攻守速+1；获得此单位特性获得此单位特性和一个技能）": AncientFusionSkill,
        },
        traits={
            "普攻带有以下的破魔效果：对方守-2，此单位守+2": AncientGuardExchangeTrait,
        },
        attributes={"stat_minimums": {"speed": 0.0}},
    ))
