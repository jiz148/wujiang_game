"""Exact source-fragment assembly for R237 真六武冢。原臧."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.harazo import (
    HarazoBurstArmorSkill, HarazoGuardTrait, HarazoReturnTrait,
    HarazoWeaponMasterSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r237",
        skills={"六武冢的爆铠": HarazoBurstArmorSkill,
                "六武冢的武器大师": HarazoWeaponMasterSkill},
        traits={
            "如果周围11*11之内有名字里带有“六武冢”“紫炎”的单位受到被破坏的伤害时，此单位可代替受到伤害": HarazoGuardTrait,
            "如果场上有带有“六武冢”“紫炎”的单位存在时，此单位可以在每回合开始满状态召唤到任意六武冢的周围": HarazoReturnTrait,
        },
    ))
