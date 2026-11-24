"""Exact source-fragment kit for R226 电子麒麟."""

from wujiang.tactical.heroes.electronic_kirin import (
    ElectronicTransferSkill, QuantumReallocationSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r226",
        skills={"导弹": r.CommonMissileSkill, "离子盾": r.IonShieldSkill,
                "电子传导": ElectronicTransferSkill,
                "量子化": QuantumReallocationSkill},
    ))
