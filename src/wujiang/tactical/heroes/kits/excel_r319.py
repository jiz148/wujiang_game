"""Exact R319 Special Force Robin Zero assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.jade import IonShieldSkill, QuantumShieldSkill
from wujiang.tactical.heroes.special_force_energy import EnergyExchangeSkill, NewEnergyCapacity, NewEnergySkill
from wujiang.tactical.heroes.special_force_robin import (
    RobinCursedArmorSkill, RobinEnergyArmorSkill, RobinEnergyAttackTrait,
    RobinSunlightResetTrait, RobinSunlightSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r319",
        skills={
            "新能源": NewEnergySkill,
            "能源护甲": RobinEnergyArmorSkill,
            "诅咒护甲": RobinCursedArmorSkill,
            "炎阳普照": RobinSunlightSkill,
            "离子盾": IonShieldSkill,
            "量子盾": QuantumShieldSkill,
            "能源交换": EnergyExchangeSkill,
        },
        traits={
            "此单位最多携带6个新能源计数点": NewEnergyCapacity,
            "此单位每回合开始时本回合攻击次数+新能源计数点的数量": RobinEnergyAttackTrait,
            "周围9*9内有对方武将被破坏时大招重置": RobinSunlightResetTrait,
        },
    ))
