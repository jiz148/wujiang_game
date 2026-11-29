"""R315 source-aligned giant-shield Zero kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.jade import IonShieldSkill, QuantumShieldSkill
from wujiang.tactical.heroes.special_force_energy import (
    EnergyExchangeSkill, NewEnergyCapacity, NewEnergySkill,
)
from wujiang.tactical.heroes.special_force_shield_zero import (
    ShieldZeroElectromagneticShock, ShieldZeroEnergyShield, ShieldZeroEnergyWave,
    ShieldZeroUltimateResetTrait,
)
from wujiang.tactical.heroes.special_force_shield_zero_charge import ShieldZeroTonCharge


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r315",
        skills={
            "新能源": NewEnergySkill,
            "离子盾": IonShieldSkill,
            "量子盾": QuantumShieldSkill,
            "能源交换": EnergyExchangeSkill,
            "能源波": ShieldZeroEnergyWave,
            "能源盾": ShieldZeroEnergyShield,
            "电磁震荡": ShieldZeroElectromagneticShock,
            "万吨冲锋": ShieldZeroTonCharge,
        },
        traits={
            "此单位最多携带6个新能源计数点": NewEnergyCapacity,
            "周围5*5有对方武将破坏时大招重置": ShieldZeroUltimateResetTrait,
        },
        attributes={"footprint_width": 2, "footprint_height": 2,
                    "entry_footprint_width": 2, "entry_footprint_height": 2},
    ))
