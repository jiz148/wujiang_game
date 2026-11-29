"""Exact R227 source-row assembly."""

from wujiang.tactical.heroes.electronic_ogre import ElectronicOgreTwoSkill, FlyingShieldSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r227",
        skills={"机枪": r.MachineGunSkill, "离子盾": r.IonShieldSkill,
                "飞盾": FlyingShieldSkill, "电子食人魔2": ElectronicOgreTwoSkill},
    ))
