"""Exact-source R171 kit with independent body cells and selected healing."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.oppressed_people import (
    CellularPeopleTrait, OppressedCatapultSkill, OppressedInjuryTrait,
    OppressedPeopleAIPolicy,
    OppressedRedemptionSkill, RevolutionaryArmySkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r171",
        skills={"革命军": RevolutionaryArmySkill, "投石器": OppressedCatapultSkill,
                "救赎": OppressedRedemptionSkill},
        traits={"每一格体积单独计算伤害和攻击": CellularPeopleTrait,
                "如果受到伤害，则下回合此单位受到的伤害全部+1": OppressedInjuryTrait},
        attributes={"blocks_chess_equipment": True},
        ai_policy=OppressedPeopleAIPolicy(),
    ))
