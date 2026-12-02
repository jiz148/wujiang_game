"""Exact R318 Aaron Zero source assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.jade import CommonMissileSkill
from wujiang.tactical.heroes.special_force_aaron import (
    AaronAttackWaveSkill, AaronElectronicHorse, AaronEnergyWaveSkill, AaronHealingWaveSkill,
    AaronHorseSkill, AaronHorseStartTrait, AaronTwinResetTrait,
    AaronTwinWaveSkill, AaronWaveTrait,
)
from wujiang.tactical.heroes.special_force_energy import (
    EnergyExchangeSkill, NewEnergyCapacity, NewEnergySkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r318",
        skills={
            "导弹": CommonMissileSkill,
            "新能源": NewEnergySkill,
            "电子马": AaronHorseSkill,
            "治愈之波": AaronHealingWaveSkill,
            "能源之波": AaronEnergyWaveSkill,
            "进攻之波": AaronAttackWaveSkill,
            "双生波动": AaronTwinWaveSkill,
            "能源交换": EnergyExchangeSkill,
        },
        traits={
            "此单位最多携带6个新能源计数点": NewEnergyCapacity,
            "此单位周围9*9的己方单位在回合开始时本回合速+1": AaronWaveTrait,
            "周围9*9内有对方武将被破坏时大招重置": AaronTwinResetTrait,
        },
        extra_trait_factories=(AaronHorseStartTrait,),
        attributes={"entry_footprint_width": AaronElectronicHorse.footprint_width,
                    "entry_footprint_height": AaronElectronicHorse.footprint_height},
    ))
