"""Exact R258 巨盾将军 assembly from the locked source fragments."""

from wujiang.tactical.heroes.giant_shield_general import (
    ShieldGeneralDefense, ShieldGeneralPolicy, ShieldGunSkill, ShieldHornSkill,
    ShieldPardonSkill, ShieldSwordSkill, ShieldWarhorseSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.giant_shield import GiantShieldNeighborTrait


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r258",
        ai_policy=ShieldGeneralPolicy(),
        skills={
            "持枪": ShieldGunSkill,
            "拔剑": ShieldSwordSkill,
            "召唤巨盾战马": ShieldWarhorseSkill,
            "号角": ShieldHornSkill,
            "特赦令": ShieldPardonSkill,
        },
        traits={
            "破魔，每次受到攻击有1/3几率不会受到伤害，1/3几率格档。只可保留一种武器状态": ShieldGeneralDefense,
            "周围有名字里带有“巨盾”的单位时所有伤害减免效果+1": GiantShieldNeighborTrait,
        },
    ))
