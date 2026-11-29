"""Exact source-row assembly for R144 恶人医师."""

from wujiang.tactical.heroes.evil_doctor import (
    MaliciousManaSkill, MedicalRitualSkill, StimulantSkill, TortureWheelSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r144",
        skills={"恶意回魔": MaliciousManaSkill, "拷问轮": TortureWheelSkill,
                "兴奋剂": StimulantSkill, "病医仪式": MedicalRitualSkill},
    ))
