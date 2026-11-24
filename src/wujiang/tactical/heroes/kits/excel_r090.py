"""Exact source-fragment assembly for R090 Nether Envoy."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.nether_envoy import (
    NetherAttackLifestealTrait, NetherGrowthTrait, NetherNeighborWardTrait,
    NetherNurtureSkill, NetherSeedDeathHealTrait, NetherSeedSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r090",
        skills={"魔种": NetherSeedSkill, "魔府培育": NetherNurtureSkill},
        traits={
            "普攻带有破魔的吸血效果": NetherAttackLifestealTrait,
            "场上每有一个此单位召唤的‘魔种’被破坏，此单位血+1/4": NetherSeedDeathHealTrait,
            "此单位在此单位召唤的‘魔种’周围不会受到技能效果影响": NetherNeighborWardTrait,
        },
        extra_trait_factories=(NetherGrowthTrait,),
    ))
