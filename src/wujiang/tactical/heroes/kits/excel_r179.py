"""Exact source-row assembly for R179 六武冢。枪左."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.foundation import LargePierceSkill
from wujiang.tactical.heroes.spear_left import (
    SpearClanGuardTrait, SpearDanceSkill, SpearRushSkill,
    SpearTwoCellAttack, SpearWeatherTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r179",
        skills={"穿刺": LargePierceSkill, "六武冢的速攻": SpearRushSkill,
                "收枪舞步": SpearDanceSkill},
        traits={"攻2格": SpearTwoCellAttack,
                "在“紫炎的霞城”天气中此单位速+1，并且攻击2次 如果周围11*11之内有名字里带有“六武冢”“紫炎”的单位，攻+1，那个单位受到被破坏的伤害时，此单位可代替受到伤害": SpearClanGuardTrait},
        extra_trait_factories=(SpearWeatherTrait,),
    ))
