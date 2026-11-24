"""Exact R313 Special Force True Red Zero assembly."""

from wujiang.tactical.heroes.common import MachineGunSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.jade import CommonMissileSkill
from wujiang.tactical.heroes.special_force_energy import (
    ElectricEvasionSkill, EnergyExchangeSkill, NewEnergyCapacity, NewEnergySkill,
)
from wujiang.tactical.heroes.special_force_true_red import (
    ElectricSprintSkill, SpecialDrawBladeReward, SpecialDrawBladeSkill, SpecialShurikenSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r313",
        skills={
            "机枪": MachineGunSkill,
            "导弹": CommonMissileSkill,
            "新能源": NewEnergySkill,
            "新手里剑": SpecialShurikenSkill,
            "拔刀斩": SpecialDrawBladeSkill,
            "电流冲刺": ElectricSprintSkill,
            "电流回避": ElectricEvasionSkill,
            "能源交换": EnergyExchangeSkill,
        },
        traits={"此单位最多携带6个新能源计数点": NewEnergyCapacity},
        extra_trait_factories=(SpecialDrawBladeReward,),
    ))
