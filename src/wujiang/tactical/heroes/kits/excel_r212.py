"""Exact source-row kit for R212 战国最强。本多忠胜."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.sengoku_honda import (
    HondaLimitReleaseSkill, SengokuChargeSkill, SengokuRoarSkill, StrongDrillSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r212",
        skills={"强钻": StrongDrillSkill, "离子盾": r.IonShieldSkill,
                "战国突进": SengokuChargeSkill, "战国咆哮": SengokuRoarSkill,
                "限制解除": HondaLimitReleaseSkill},
    ))
