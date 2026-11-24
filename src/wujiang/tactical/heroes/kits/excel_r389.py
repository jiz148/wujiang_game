"""R389 exact source-fragment assembly for 钢铁司令."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.steel_commander import (
    ChemicalGasSkill, SteelGunnerSkill, TrenchSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r389",
        skills={
            "钢铁枪炮手": SteelGunnerSkill,
            "壕沟": TrenchSkill,
            "化学毒气": ChemicalGasSkill,
        },
    ))
