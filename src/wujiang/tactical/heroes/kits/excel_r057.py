"""Exact source-row assembly for R057 污浊之伞。塔尔."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.element_hunter import RendingSkill
from wujiang.tactical.heroes.tal_umbrella import (
    SilentStepSkill, TalFieldTrait, TalQuietGuardTrait, TalRedemptionSkill,
    TalRevealTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r057",
        skill_fragments={"￥撕裂": RendingSkill},
        skills={"静步": SilentStepSkill, "救赎": TalRedemptionSkill},
        traits={
            "周围21*21所有单位，包括此单位速度变为6减去原来速度的值，最小值为1": TalFieldTrait,
            "周围21*21内隐身无效": TalRevealTrait,
        },
        extra_trait_factories=(TalQuietGuardTrait,),
    ))
