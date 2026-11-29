"""Exact-source R103 kit with battle-local learned damage skills."""

from wujiang.tactical.heroes.demon_r103 import (
    CrudeManaConversionSkill, DemonDamageLearningTrait, DemonMountEligibilityTrait,
    FrenzyComboSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r103",
        skills={"狂暴连击": FrenzyComboSkill,
                "拙劣魔力转化": CrudeManaConversionSkill},
        traits={"可被己方占一格的法师武将乘骑，那个武将使用技能也可做为此单位使用":
                DemonMountEligibilityTrait,
                "可以使用对此单位造成伤害的技能": DemonDamageLearningTrait},
    ))
