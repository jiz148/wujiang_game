"""Exact R312 Special Force Ranger Zero assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.jade import IonShieldSkill
from wujiang.tactical.heroes.special_force_energy import (
    ElectricEvasionSkill, EnergyExchangeSkill, NewEnergyCapacity, NewEnergySkill,
)
from wujiang.tactical.heroes.special_force_ranger import (
    RangerQuantumTrain, RangerThrustReaction, RangerThrustSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r312",
        skills={
            "新能源": NewEnergySkill,
            "电流回避": ElectricEvasionSkill,
            "离子盾": IonShieldSkill,
            "推力": RangerThrustSkill,
            "量子列车": RangerQuantumTrain,
            "能源交换": EnergyExchangeSkill,
        },
        traits={"此单位最多携带6个新能源计数点": NewEnergyCapacity},
        extra_skill_factories=(RangerThrustReaction,),
    ))
