"""Exact source-row assembly for 蝶之短剑。雯雯."""

from wujiang.tactical.heroes.butterfly_short_sword import (
    ButterflyAlliedHeroImmunity, ButterflyEquipmentTrait, ButterflyEquipSkill, ButterflySwordAIPolicy,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r273",
        skills={"装备": ButterflyEquipSkill},
        traits={"在场上有其他己方武将时此单位魔免": ButterflyAlliedHeroImmunity},
        extra_trait_factories=(ButterflyEquipmentTrait,),
        ai_policy=ButterflySwordAIPolicy(),
    ))
