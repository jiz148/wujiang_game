"""Exact R316 Special Force Elite Zero source assembly."""

from wujiang.tactical.heroes.common import MachineGunSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.special_force_elite import (
    ElectromagneticDustSkill, EliteEnergyEchoTrait, EnergyQuantizationSkill, MagneticMoveSkill,
)
from wujiang.tactical.heroes.special_force_energy import (
    ElectricEvasionSkill, EnergyExchangeSkill, NewEnergyCapacity, NewEnergySkill,
)
from wujiang.tactical.heroes.special_force_true_red import ElectricSprintSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r316",
        skill_fragments={
            "机枪；电流冲刺（神速；2轮一次）": MachineGunSkill,
        },
        skills={
            "新能源": NewEnergySkill,
            "磁力移动": MagneticMoveSkill,
            "电磁尘埃": ElectromagneticDustSkill,
            "新能源量子化": EnergyQuantizationSkill,
            "电流回避": ElectricEvasionSkill,
            "能源交换": EnergyExchangeSkill,
        },
        traits={
            "此单位最多携带6个新能源计数点": NewEnergyCapacity,
            "攻击或使用“电磁尘埃”时对周围15*15内的携带“新能源计数点”的对方单位也攻击或使用": EliteEnergyEchoTrait,
        },
        extra_skill_factories=(ElectricSprintSkill,),
    ))
