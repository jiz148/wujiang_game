"""Exact R317 Special Force Crocodile Zero source assembly."""

from wujiang.tactical.heroes.common import MachineGunSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.jade import CommonMissileSkill, IonShieldSkill
from wujiang.tactical.heroes.special_force_crocodile import (
    CrocodileHookSkill, CrocodilePiercingLifestealTrait, CrocodileVectorRiseSkill,
)
from wujiang.tactical.heroes.special_force_energy import (
    EnergyExchangeSkill, NewEnergyCapacity, NewEnergySkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r317",
        skills={
            "机枪": MachineGunSkill,
            "导弹": CommonMissileSkill,
            "新能源": NewEnergySkill,
            "电磁弯钩": CrocodileHookSkill,
            "矢量提升": CrocodileVectorRiseSkill,
            "离子盾": IonShieldSkill,
            "能源交换": EnergyExchangeSkill,
        },
        traits={
            "此单位最多携带8个新能源计数点": lambda: NewEnergyCapacity(8),
            "攻击带有吸血的破魔效果": CrocodilePiercingLifestealTrait,
        },
    ))
