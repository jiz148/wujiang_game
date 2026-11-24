"""Exact source-row assembly for R314 特警。深渊零式."""

from wujiang.tactical.heroes.common import MachineGunSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.special_force_abyss import (
    AbyssPhaseShiftSkill, AbyssPursuitTrait, AbyssTrojanSkill,
)
from wujiang.tactical.heroes.special_force_energy import (
    ElectricEvasionSkill, EnergyExchangeSkill, NewEnergyCapacity, NewEnergySkill,
)
from wujiang.tactical.heroes.special_force_true_red import ElectricSprintSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r314",
        skill_fragments={"机枪；电流冲刺（神速；2轮一次）": MachineGunSkill},
        skills={
            "新能源": NewEnergySkill,
            "相位转移": AbyssPhaseShiftSkill,
            "电流回避": ElectricEvasionSkill,
            "特洛伊": AbyssTrojanSkill,
            "能源交换": EnergyExchangeSkill,
        },
        traits={
            "攻击带有以下破魔效果：对方速-1，此单位速+1，到1，直到那个单位不在此单位周围7*7以内或是此单位攻击那个单位以外的单位为止（重置能力值或是驱散效果依然有效）": AbyssPursuitTrait,
            "此单位最多携带6个新能源计数点": NewEnergyCapacity,
        },
        extra_skill_factories=(ElectricSprintSkill,),
    ))
